"""Tests of RunJobService: what running one job does, from what it reads to what it writes."""

import re
from dataclasses import replace

import pandas as pd
import pytest
from doubles import MemoryFiles, MemoryJobs, MemoryTransformations

from application.factories.lister_factory import ListerFactory
from application.factories.parser_factory import ParserFactory
from application.factories.reader_factory import ReaderFactory
from application.factories.serializer_factory import SerializerFactory
from application.factories.writer_factory import WriterFactory
from application.services.run_job_service import ItemsFailedError, NotFoundError, RunJobService
from domain import Destination, Job, Location, Origin, Transformation
from infrastructure.adapters.parsers.csv_parser import CsvParser
from infrastructure.adapters.serializers.csv_serializer import CsvSerializer


def job(origin: dict, destination: dict, **options) -> Job:
    return Job("shop", "sales", Origin(Location("memory", origin), "csv"),
               Destination(Location("memory", destination), "csv"), **options)


def service(job: Job, files: MemoryFiles, lists: bool = True, **transformations) -> RunJobService:
    return RunJobService(
        jobs=MemoryJobs(job),
        transformations=MemoryTransformations("shop", **transformations),
        listers=ListerFactory({"memory": files.lister} if lists else {}),
        readers=ReaderFactory({"memory": files.reader}),
        parsers=ParserFactory({"csv": CsvParser}),
        serializers=SerializerFactory({"csv": CsvSerializer}),
        writers=WriterFactory({"memory": files.writer}),
    )


def test_reads_transforms_and_writes():
    """
    Checks: the bytes read go through the `before` transforms, are parsed, go through the `after` ones in
    order with their options, and are written.

    If it fails: every job would deliver its data untransformed, or transformed in the wrong order.
    """
    files = MemoryFiles({"in.csv": b"a;b\n1;2\n"})
    sales = job(
        {"path": "in.csv"}, {"path": "out.csv"},
        before=(Transformation("text.commas"),),
        after=(Transformation("table.add", {"amount": 10}), Transformation("table.double")),
    )

    service(
        sales, files,
        text__commas=lambda content: content.replace(b";", b","),
        table__add=lambda data, amount: data + amount,
        table__double=lambda data: data * 2,
    ).execute("shop", "sales")

    assert files.files["out.csv"] == b"a,b\n22,24\n"


def test_a_disabled_job_runs_if_asked_for():
    """
    Checks: a job with enabled False, asked for by its extraction and its name, runs as any other.

    If it fails: a job turned off so its extraction skips it couldn't be run by hand either.
    """
    files = MemoryFiles({"in.csv": b"x\n1\n"})

    service(job({"path": "in.csv"}, {"path": "out.csv"}, enabled=False), files).execute("shop", "sales")

    assert files.files["out.csv"] == b"x\n1\n"


@pytest.mark.parametrize("extraction, name", [("shop", "saels"), ("shpo", "sales")], ids=["job", "extraction"])
def test_a_job_that_does_not_exist_fails(extraction, name):
    """
    Checks: running a job that isn't in that extraction, or one of an extraction that doesn't exist (the test
    id says which is wrong), fails with a NotFoundError.

    If it fails: a mistyped name would end as if the job had run.
    """
    with pytest.raises(NotFoundError):
        service(job({"path": "in.csv"}, {"path": "out.csv"}), MemoryFiles()).execute(extraction, name)


def test_a_transform_that_does_not_exist_fails_before_reading():
    """
    Checks: a job that names a transform that doesn't exist fails with a NotFoundError, and reads nothing.

    If it fails: the job would call its origin (an API with limits, say) to end failing anyway.
    """
    files = MemoryFiles({"in.csv": b"a\n1\n"})
    sales = job({"path": "in.csv"}, {"path": "out.csv"}, after=(Transformation("table.missing"),))

    with pytest.raises(NotFoundError):
        service(sales, files).execute("shop", "sales")

    assert files.reads == []


def test_every_pending_file_is_written_and_moved_to_done():
    """
    Checks: with a pattern, each pending file is written with its own name ({name}) and moved to done/.

    If it fails: files would be left unread, overwrite each other's output, or be read again on every run.
    """
    files = MemoryFiles({"in/a.csv": b"x\n1\n", "in/b.csv": b"x\n2\n"})

    service(job({"pattern": "in/*.csv"}, {"path": "out/{name}.csv"}), files).execute("shop", "sales")

    assert files.files.pop("out/a.csv") == b"x\n1\n"
    assert files.files.pop("out/b.csv") == b"x\n2\n"
    assert [re.sub(r"_\d{14}", "", path) for path in sorted(files.files)] == ["in/done/a.csv", "in/done/b.csv"]


def test_a_file_that_fails_stays_pending_and_the_rest_are_processed():
    """
    Checks: with three files, one of them unreadable, the other two are written and moved to done/, the
    wrong one stays where it was, and the job fails with an ItemsFailedError that names only it.

    If it fails: one wrong file would stop the others, or would be archived without having been delivered.
    """
    files = MemoryFiles({"in/a.csv": b"x\n1\n", "in/b.csv": b"", "in/c.csv": b"x\n3\n"})

    with pytest.raises(ItemsFailedError, match="b.csv") as error:
        service(job({"pattern": "in/*.csv"}, {"path": "out/{name}.csv"}), files).execute("shop", "sales")

    assert "a.csv" not in str(error.value).splitlines()[0]
    assert [path for path in files.files if path.startswith("in/") and "done" not in path] == ["in/b.csv"]
    assert {"out/a.csv", "out/c.csv"} <= files.files.keys()


def test_a_file_whose_output_is_not_written_stays_pending():
    """
    Checks: when writing the output of the only file fails, its own error is raised and the file stays
    pending.

    If it fails: a file would be archived although its destination never got it, and its data be lost.
    """
    files = MemoryFiles({"in/a.csv": b"x\n1\n"}, broken=("out.csv",))

    with pytest.raises(OSError, match="cannot write"):
        service(job({"pattern": "in/*.csv"}, {"path": "out.csv"}), files).execute("shop", "sales")

    assert list(files.files) == ["in/a.csv"]


def test_nothing_pending_is_not_an_error():
    """
    Checks: a job whose pattern matches no file ends without error and writes nothing.

    If it fails: every day without new files would send a failure e-mail.
    """
    files = MemoryFiles()

    service(job({"pattern": "in/*.csv"}, {"path": "out.csv"}), files).execute("shop", "sales")

    assert files.files == {}


def test_the_options_of_the_destination_are_filled_in():
    """
    Checks: {name} and {timestamp} are replaced in every text of the destination's options, also inside
    lists and dicts, and what isn't text is left as it is.

    If it fails: files would be written literally as "{name}.csv", each over the previous one.
    """
    files = MemoryFiles({"in/a.csv": b"x\n1\n"})
    labels = {"from": ["{name}", 3]}

    sales = job({"pattern": "in/*.csv"}, {"path": "{name}_{timestamp}.csv", "labels": labels})
    service(sales, files).execute("shop", "sales")

    assert any(re.fullmatch(r"a_\d{14}\.csv", path) for path in files.files)
    assert files.labels == {"from": ["a", 3]}


def test_name_needs_an_origin_with_files():
    """
    Checks: {name} in the destination of a job whose origin doesn't list files (http, garmin...) fails
    with a ValueError.

    If it fails: the output would be written with "{name}" or "None" as its name.
    """
    files = MemoryFiles({"in.csv": b"x\n1\n"})

    with pytest.raises(ValueError):
        service(job({"path": "in.csv"}, {"path": "{name}.csv"}), files, lists=False).execute("shop", "sales")


def test_an_empty_table_is_still_written():
    """
    Checks: a job whose data has columns but no rows writes the header.

    If it fails: a day without data would fail, or leave the previous output in place as if it were new.
    """
    files = MemoryFiles({"in.csv": b"x\n1\n"})
    sales = job({"path": "in.csv"}, {"path": "out.csv"}, after=(Transformation("table.none"),))

    service(sales, files, table__none=lambda data: pd.DataFrame(columns=["x"])).execute("shop", "sales")

    assert files.files["out.csv"] == b"x\n"


def skipping(origin: dict, destination: dict, **options) -> Job:
    """A job whose destination has skip_empty."""
    plain = job(origin, destination, **options)
    return replace(plain, destination=replace(plain.destination, skip_empty=True))


def test_with_skip_empty_an_empty_table_is_not_written_and_its_file_is_done():
    """
    Checks: with skip_empty, a file whose data ends without rows writes nothing, the job doesn't fail, and the
    file is moved to done/ as if it had been written.

    If it fails: a table that is empty for days would deliver one empty file a day, or fail every day, or its
    file would be read again on every run.
    """
    files = MemoryFiles({"in/a.csv": b"x\n1\n"})
    sales = skipping({"pattern": "in/*.csv"}, {"path": "out/{name}.csv"}, after=(Transformation("table.none"),))

    service(sales, files, table__none=lambda data: data.iloc[0:0]).execute("shop", "sales")

    assert [re.sub(r"_\d{14}", "", path) for path in files.files] == ["in/done/a.csv"]


def test_with_skip_empty_a_table_with_rows_is_written():
    """
    Checks: with skip_empty, data with rows is written as without it.

    If it fails: skip_empty would stop the data it should let through.
    """
    files = MemoryFiles({"in.csv": b"x\n1\n"})

    service(skipping({"path": "in.csv"}, {"path": "out.csv"}), files).execute("shop", "sales")

    assert files.files["out.csv"] == b"x\n1\n"
