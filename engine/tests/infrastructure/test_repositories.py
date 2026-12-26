"""Tests of the repositories: the extractions and the jobs in YAML files, and the transforms in Python files."""

import json
import logging

import pytest

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError
from domain import Destination, Extraction, Job, Location, Origin, Schedule, Transformation
from infrastructure.adapters.repositories.extraction_repositories.yaml_extraction_repository import (
    YamlExtractionRepository,
)
from infrastructure.adapters.repositories.job_repositories.yaml_job_repository import YamlJobRepository
from infrastructure.adapters.repositories.transformation_repositories.python_transformation_repository import (
    PythonTransformationRepository,
)

MINIMAL = """
origin:
  location: {system: http, url: "https://example.com"}
  format: json
destination:
  location: {system: filesystem, path: out.csv}
  format: csv
"""


def write(folder, path: str, text: str) -> None:
    file = folder / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def test_reads_every_part_of_an_extraction(tmp_path):
    """
    Checks: the schedule and enabled of the .yaml of an extraction are read, its name is that of the folder,
    whatever that of the file, and its jobs are the files of its jobs/, in order, without reading them (one of
    them isn't valid).

    If it fails: an extraction would run at another time or without some of its jobs, or a wrong job would stop
    all of it.
    """
    write(tmp_path, "shop/every_morning.yaml", """
schedule: {cron: "0 6 * * *", timezone: Europe/Madrid}
enabled: false
""")
    write(tmp_path, "shop/jobs/stock.yaml", MINIMAL)
    write(tmp_path, "shop/jobs/sales.yaml", "origin: [")
    write(tmp_path, "shop/jobs/notes.txt", "")

    assert YamlExtractionRepository(tmp_path).find("shop") == Extraction(
        name="shop", jobs=("sales", "stock"), schedule=Schedule("0 6 * * *", "Europe/Madrid"), enabled=False
    )


@pytest.mark.parametrize("text", ["", "# only a comment", "enabled: true"], ids=["empty", "comment", "enabled"])
def test_what_an_extraction_does_not_say_has_a_default(tmp_path, text):
    """
    Checks: a .yaml that says nothing, or only that it is enabled (the test id says which), is an enabled
    extraction without schedule, also with no jobs/ folder.

    If it fails: an extraction meant to be run by hand would need a schedule, or wouldn't be valid.
    """
    write(tmp_path, "shop/shop.yaml", text)

    assert YamlExtractionRepository(tmp_path).find("shop") == Extraction("shop", ())


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("schedule: {cron: every day}", id="wrong cron"),
        pytest.param('schedule: {cron: "0 6 * * *", timezone: Europe/Madriz}', id="wrong timezone"),
        pytest.param("schedule: {timezone: Europe/Madrid}", id="no cron"),
        pytest.param('schedule: "0 6 * * *"', id="cron as text"),
        pytest.param("enabled: no thanks", id="enabled as text"),
        pytest.param("schedule: [", id="not yaml"),
        pytest.param("just text", id="not an extraction"),
    ],
)
def test_a_wrong_extraction_is_invalid(tmp_path, text):
    """
    Checks: a file that isn't a valid extraction (the test id says why) raises an InvalidExtractionError with
    the path of the file.

    If it fails: an extraction would run at another time, or not at all, without anyone being told why.
    """
    write(tmp_path, "shop/shop.yaml", text)

    with pytest.raises(InvalidExtractionError, match="shop.yaml"):
        YamlExtractionRepository(tmp_path).find("shop")


def test_an_extraction_defined_twice_is_invalid(tmp_path):
    """
    Checks: a folder with two .yaml raises an InvalidExtractionError that names both.

    If it fails: Hermes would choose one of them, and the extraction could run on a schedule nobody expects.
    """
    write(tmp_path, "shop/shop.yaml", "")
    write(tmp_path, "shop/copy.yaml", 'schedule: {cron: "0 6 * * *"}')

    with pytest.raises(InvalidExtractionError, match="copy.yaml, shop.yaml"):
        YamlExtractionRepository(tmp_path).find("shop")


def test_lists_the_extractions_without_reading_them(tmp_path, caplog):
    """
    Checks: the names are those of the folders with a .yaml, in order, invalid ones included. A folder without
    one is left out, with a warning only the first time. A folder that doesn't exist has none, and an
    extraction with no folder is None.

    If it fails: one invalid extraction would hide the rest, a forgotten .yaml would go unnoticed, or fill the
    log with the same warning.
    """
    write(tmp_path, "shop/shop.yaml", "")
    write(tmp_path, "gym/gym.yaml", "schedule: [")
    write(tmp_path, "forgotten/jobs/sales.yaml", MINIMAL)
    write(tmp_path, ".gitkeep", "")
    extractions = YamlExtractionRepository(tmp_path)

    with caplog.at_level(logging.WARNING):
        assert extractions.find_names() == ["gym", "shop"]
        assert extractions.find_names() == ["gym", "shop"]

    [warning] = caplog.records
    assert "forgotten" in warning.getMessage()
    assert extractions.find("forgotten") is None
    assert extractions.find("missing") is None
    assert YamlExtractionRepository(tmp_path / "missing").find_names() == []


def test_a_saved_extraction_is_read_back_the_same(tmp_path):
    """
    Checks: extractions saved in a folder that doesn't exist yet, with everything and with nothing, are read
    back equal once their jobs are saved too.

    If it fails: saving an extraction would lose part of it.
    """
    folder = tmp_path / "extractions"
    extractions, jobs = YamlExtractionRepository(folder), YamlJobRepository(folder)
    nowhere = Location("memory")
    gym = Extraction("gym", ())
    shop = Extraction("shop", ("sales",), Schedule("0 6 * * *", "Europe/Madrid"), enabled=False)

    extractions.save(shop)
    extractions.save(gym)
    jobs.save(Job("shop", "sales", Origin(nowhere, "csv"), Destination(nowhere, "csv")))

    assert extractions.find_all() == [gym, shop]


def test_saving_an_extraction_keeps_the_name_of_its_file(tmp_path):
    """
    Checks: saving an extraction whose .yaml has a name of its own replaces that file, and adds no other.

    If it fails: the folder would end with two .yaml, and the extraction wouldn't be valid any more.
    """
    write(tmp_path, "shop/every_morning.yaml", "enabled: true")
    extractions = YamlExtractionRepository(tmp_path)

    extractions.save(Extraction("shop", (), enabled=False))

    assert [file.name for file in (tmp_path / "shop").iterdir()] == ["every_morning.yaml"]
    assert extractions.find("shop").enabled is False


def test_reads_every_part_of_a_job(tmp_path):
    """
    Checks: the origin, destination, transforms with their options and enabled of a job's YAML are read, its
    name is that of the file, and its extraction that of the folder.

    If it fails: part of what a job says would be ignored without any error.
    """
    write(tmp_path, "shop/jobs/sales.yaml", """
origin:
  location: {system: filesystem, pattern: "in/*.xlsx"}
  format: xlsx
transforms:
  before:
    - name: text.clean
  after:
    - name: table.select
      options: {columns: [a, b]}
destination:
  location: {system: http, url: "https://example.com", basic_auth: "jd:secret"}
  format: csv
  skip_empty: true
enabled: false
""")

    assert YamlJobRepository(tmp_path).find("shop", "sales") == Job(
        extraction="shop",
        name="sales",
        origin=Origin(Location("filesystem", {"pattern": "in/*.xlsx"}), "xlsx"),
        destination=Destination(Location("http", {"url": "https://example.com", "basic_auth": "jd:secret"}), "csv",
                                skip_empty=True),
        before=(Transformation("text.clean"),),
        after=(Transformation("table.select", {"columns": ["a", "b"]}),),
        enabled=False,
    )


def test_what_a_job_does_not_say_has_a_default(tmp_path):
    """
    Checks: a job with only its origin and destination has no transforms, is enabled, and writes its data even
    without rows.

    If it fails: the simplest job would not be valid, or would be skipped, or would stop delivering the days
    without data.
    """
    write(tmp_path, "shop/jobs/simple.yaml", MINIMAL)

    job = YamlJobRepository(tmp_path).find("shop", "simple")

    assert (job.before, job.after, job.enabled) == ((), (), True)
    assert job.destination.skip_empty is False


def test_variables_come_from_the_environment(tmp_path, monkeypatch):
    """
    Checks: ${NAME} is replaced by that environment variable, also several in one text.

    If it fails: the credentials would be sent as "${NAME}", and nothing could be delivered.
    """
    monkeypatch.setenv("HOST", "example.com")
    monkeypatch.setenv("FOLDER", "sales")
    write(tmp_path, "shop/jobs/sales.yaml", MINIMAL.replace("https://example.com", "https://${HOST}/${FOLDER}"))

    job = YamlJobRepository(tmp_path).find("shop", "sales")

    assert job.origin.location.options["url"] == "https://example.com/sales"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(MINIMAL.replace("example.com", "${HERMES_TEST_UNDEFINED}"), id="undefined variable"),
        pytest.param("origin: {location: {system: http}, format: json}", id="no destination"),
        pytest.param("origin: [", id="not yaml"),
        pytest.param("just text", id="not a job"),
    ],
)
def test_a_wrong_job_is_invalid_and_counts_as_enabled(tmp_path, text):
    """
    Checks: a file that isn't a valid job (the test id says why) raises an InvalidJobError that says it is
    enabled.

    If it fails: a broken job would pass for a disabled one, and stop running without anyone being told.
    """
    write(tmp_path, "shop/jobs/wrong.yaml", text)

    with pytest.raises(InvalidJobError) as error:
        YamlJobRepository(tmp_path).find("shop", "wrong")

    assert error.value.enabled is True


def test_a_job_with_a_schedule_is_invalid(tmp_path):
    """
    Checks: a job with a schedule, as those of Hermes 1, isn't valid, and the error says where it goes now.

    If it fails: whoever wrote it would believe that the job runs at that time.
    """
    write(tmp_path, "shop/jobs/sales.yaml", MINIMAL + 'schedule: {cron: "0 6 * * *"}')

    with pytest.raises(InvalidJobError, match="move it to the .yaml of its extraction"):
        YamlJobRepository(tmp_path).find("shop", "sales")


def test_an_invalid_job_says_if_it_is_disabled(tmp_path):
    """
    Checks: a job that can't be read for lack of a variable, but says enabled: false, raises an
    InvalidJobError with enabled False.

    If it fails: a job turned off until its variables exist would make its extraction fail every day.
    """
    write(
        tmp_path,
        "shop/jobs/off.yaml",
        MINIMAL.replace("example.com", "${HERMES_TEST_UNDEFINED}") + "enabled: false",
    )

    with pytest.raises(InvalidJobError) as error:
        YamlJobRepository(tmp_path).find("shop", "off")

    assert error.value.enabled is False


def test_enabled_must_be_true_or_false(tmp_path):
    """
    Checks: enabled with text ("no thanks") makes the job invalid.

    If it fails: any text counts as true, so a job someone meant to turn off would keep running.
    """
    write(tmp_path, "shop/jobs/odd.yaml", MINIMAL + "enabled: no thanks")

    with pytest.raises(InvalidJobError):
        YamlJobRepository(tmp_path).find("shop", "odd")


def test_skip_empty_must_be_true_or_false(tmp_path):
    """
    Checks: skip_empty with text ("yes please") in the destination makes the job invalid.

    If it fails: any text counts as true, and a job could stop delivering its empty days without anyone having
    asked for it.
    """
    write(tmp_path, "shop/jobs/odd.yaml", MINIMAL + "  skip_empty: yes please\n")

    with pytest.raises(InvalidJobError):
        YamlJobRepository(tmp_path).find("shop", "odd")


def test_lists_the_jobs_without_reading_them(tmp_path):
    """
    Checks: the names are those of the .yaml files of that extraction, in order, invalid ones included. An
    extraction that doesn't exist has none, and a job with no file is None.

    If it fails: one invalid job would hide the rest, or a new extraction without jobs would fail.
    """
    write(tmp_path, "shop/jobs/b.yaml", MINIMAL)
    write(tmp_path, "shop/jobs/a.yaml", "origin: [")
    write(tmp_path, "shop/jobs/notes.txt", "")
    write(tmp_path, "gym/jobs/c.yaml", MINIMAL)
    jobs = YamlJobRepository(tmp_path)

    assert jobs.find_names("shop") == ["a", "b"]
    assert jobs.find("shop", "c") is None
    assert jobs.find_names("missing") == []


def test_a_saved_job_is_read_back_the_same(tmp_path):
    """
    Checks: a job saved in a folder that doesn't exist yet is read back equal, and is gone once deleted.

    If it fails: saving a job would lose part of it.
    """
    jobs = YamlJobRepository(tmp_path / "extractions")
    job = Job(
        "shop",
        "sales",
        Origin(Location("http", {"url": "https://example.com"}), "json"),
        Destination(Location("filesystem", {"path": "año.csv"}), "csv", skip_empty=True),
        before=(Transformation("text.clean"),),
        after=(Transformation("table.select", {"columns": ["a"]}),),
        enabled=False,
    )

    jobs.save(job)

    assert jobs.find_all() == [job]
    jobs.delete("shop", "sales")
    jobs.delete("shop", "sales")
    assert jobs.find_all() == []


def test_finds_the_public_functions_of_a_file(tmp_path):
    """
    Checks: the transforms are the public functions defined in each file, as <file>.<function>. The ones
    starting with _ and the imported ones aren't.

    If it fails: jobs wouldn't find their transforms, or could call helpers that aren't meant for them.
    """
    write(
        tmp_path,
        "shop/transforms/table.py",
        "from os.path import join\ndef double(data): return data * 2\ndef _help(): ...\n",
    )
    transforms = PythonTransformationRepository(tmp_path)

    assert transforms.find("shop", "table.double")(2) == 4
    assert list(transforms.find_all("shop")) == ["table.double"]
    for name in ("table._help", "table.join", "table.missing", "missing.double", "double"):
        assert transforms.find("shop", name) is None


def test_each_extraction_has_its_own_jobs_and_transforms(tmp_path):
    """
    Checks: two extractions with a job and a transform of the same name keep each their own, and neither sees
    a transform that only the other has.

    If it fails: a job would deliver the data of another extraction, or change when another's files do.
    """
    for name in ("gym", "shop"):
        write(tmp_path, f"{name}/jobs/sales.yaml", MINIMAL.replace("example.com", f"{name}.example.com"))
        write(tmp_path, f"{name}/transforms/table.py", f"def owner(): return '{name}'\ndef only_{name}(): ...\n")
    jobs, transforms = YamlJobRepository(tmp_path), PythonTransformationRepository(tmp_path)

    for name in ("gym", "shop"):
        assert jobs.find(name, "sales").origin.location.options["url"] == f"https://{name}.example.com"
        assert transforms.find(name, "table.owner")() == name
    assert transforms.find("gym", "table.only_shop") is None
    assert transforms.find_all("missing") == {}


def test_a_transform_is_read_again_when_its_file_changes(tmp_path):
    """
    Checks: after editing its file, the function found is the new one.

    If it fails: every change in a transform would need a restart of the server.
    """
    transforms = PythonTransformationRepository(tmp_path)
    write(tmp_path, "shop/transforms/table.py", "def value(): return 1\n")
    assert transforms.find("shop", "table.value")() == 1
    write(tmp_path, "shop/transforms/table.py", "def value(): return 'other'\n")

    assert transforms.find("shop", "table.value")() == "other"


def test_a_file_named_as_a_module_does_not_replace_it(tmp_path):
    """
    Checks: transforms/json.py works, and Python's own json is still the one everything else uses.

    If it fails: the name of a user's file could break Hermes itself.
    """
    write(tmp_path, "shop/transforms/json.py", "def loads(data): return 'mine'\n")

    assert PythonTransformationRepository(tmp_path).find("shop", "json.loads")("{}") == "mine"
    assert json.loads("{}") == {}
