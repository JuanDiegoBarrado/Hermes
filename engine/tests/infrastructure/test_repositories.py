"""Tests of the repositories: the jobs in YAML files and the transforms in Python files."""

import json

import pytest

from application.ports.repositories.job_repository import InvalidJobError
from domain import Destination, Job, Location, Origin, Schedule, Transformation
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


def write(folder, name: str, text: str) -> None:
    (folder / name).write_text(text, encoding="utf-8")


def test_reads_every_part_of_a_job(tmp_path):
    """
    Checks: the origin, destination, transforms with their options, schedule and enabled of a job's YAML
    are read, and its name is that of the file.

    If it fails: part of what a job says would be ignored without any error.
    """
    write(tmp_path, "sales.yaml", """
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
schedule: {cron: "0 6 * * *", timezone: Europe/Madrid}
enabled: false
""")

    assert YamlJobRepository(tmp_path).find("sales") == Job(
        name="sales",
        origin=Origin(Location("filesystem", {"pattern": "in/*.xlsx"}), "xlsx"),
        destination=Destination(Location("http", {"url": "https://example.com", "basic_auth": "jd:secret"}), "csv",
                                skip_empty=True),
        before=(Transformation("text.clean"),),
        after=(Transformation("table.select", {"columns": ["a", "b"]}),),
        schedule=Schedule("0 6 * * *", "Europe/Madrid"),
        enabled=False,
    )


def test_what_a_job_does_not_say_has_a_default(tmp_path):
    """
    Checks: a job with only its origin and destination has no transforms nor schedule, is enabled, and writes
    its data even without rows.

    If it fails: the simplest job would not be valid, or would not be served, or would stop delivering the
    days without data.
    """
    write(tmp_path, "simple.yaml", MINIMAL)

    job = YamlJobRepository(tmp_path).find("simple")

    assert (job.before, job.after, job.schedule, job.enabled) == ((), (), None, True)
    assert job.destination.skip_empty is False


def test_variables_come_from_the_environment(tmp_path, monkeypatch):
    """
    Checks: ${NAME} is replaced by that environment variable, also several in one text.

    If it fails: the credentials would be sent as "${NAME}", and nothing could be delivered.
    """
    monkeypatch.setenv("HOST", "example.com")
    monkeypatch.setenv("FOLDER", "sales")
    write(tmp_path, "sales.yaml", MINIMAL.replace("https://example.com", "https://${HOST}/${FOLDER}"))

    assert YamlJobRepository(tmp_path).find("sales").origin.location.options["url"] == "https://example.com/sales"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(MINIMAL.replace("example.com", "${HERMES_TEST_UNDEFINED}"), id="undefined variable"),
        pytest.param("origin: {location: {system: http}, format: json}", id="no destination"),
        pytest.param(MINIMAL + "schedule: {cron: every day}", id="wrong cron"),
        pytest.param("origin: [", id="not yaml"),
        pytest.param("just text", id="not a job"),
    ],
)
def test_a_wrong_job_is_invalid_and_counts_as_enabled(tmp_path, text):
    """
    Checks: a file that isn't a valid job (the test id says why) raises an InvalidJobError that says it is
    enabled.

    If it fails: a broken job would pass for a disabled one, and stop running with only a warning.
    """
    write(tmp_path, "wrong.yaml", text)

    with pytest.raises(InvalidJobError) as error:
        YamlJobRepository(tmp_path).find("wrong")

    assert error.value.enabled is True


def test_an_invalid_job_says_if_it_is_disabled(tmp_path):
    """
    Checks: a job that can't be read for lack of a variable, but says enabled: false, raises an
    InvalidJobError with enabled False.

    If it fails: a job turned off until its variables exist would stop the whole server.
    """
    write(tmp_path, "off.yaml", MINIMAL.replace("example.com", "${HERMES_TEST_UNDEFINED}") + "enabled: false")

    with pytest.raises(InvalidJobError) as error:
        YamlJobRepository(tmp_path).find("off")

    assert error.value.enabled is False


def test_enabled_must_be_true_or_false(tmp_path):
    """
    Checks: enabled with text ("no thanks") makes the job invalid.

    If it fails: any text counts as true, so a job someone meant to turn off would keep running.
    """
    write(tmp_path, "odd.yaml", MINIMAL + "enabled: no thanks")

    with pytest.raises(InvalidJobError):
        YamlJobRepository(tmp_path).find("odd")


def test_skip_empty_must_be_true_or_false(tmp_path):
    """
    Checks: skip_empty with text ("yes please") in the destination makes the job invalid.

    If it fails: any text counts as true, and a job could stop delivering its empty days without anyone having
    asked for it.
    """
    write(tmp_path, "odd.yaml", MINIMAL + "  skip_empty: yes please\n")

    with pytest.raises(InvalidJobError):
        YamlJobRepository(tmp_path).find("odd")


def test_lists_the_jobs_without_reading_them(tmp_path):
    """
    Checks: the names are those of the .yaml files, in order, invalid ones included. A folder that doesn't
    exist has none, and a job with no file is None.

    If it fails: one invalid job would hide the rest, or a new installation without jobs would fail.
    """
    write(tmp_path, "b.yaml", MINIMAL)
    write(tmp_path, "a.yaml", "origin: [")
    write(tmp_path, "notes.txt", "")

    assert YamlJobRepository(tmp_path).find_names() == ["a", "b"]
    assert YamlJobRepository(tmp_path).find("c") is None
    assert YamlJobRepository(tmp_path / "missing").find_names() == []


def test_a_saved_job_is_read_back_the_same(tmp_path):
    """
    Checks: a job saved in a folder that doesn't exist yet is read back equal, and is gone once deleted.

    If it fails: saving a job would lose part of it.
    """
    jobs = YamlJobRepository(tmp_path / "jobs")
    job = Job(
        "sales",
        Origin(Location("http", {"url": "https://example.com"}), "json"),
        Destination(Location("filesystem", {"path": "año.csv"}), "csv", skip_empty=True),
        before=(Transformation("text.clean"),),
        after=(Transformation("table.select", {"columns": ["a"]}),),
        schedule=Schedule("0 6 * * *", "Europe/Madrid"),
        enabled=False,
    )

    jobs.save(job)

    assert jobs.find_all() == [job]
    jobs.delete("sales")
    jobs.delete("sales")
    assert jobs.find_all() == []


def test_finds_the_public_functions_of_a_file(tmp_path):
    """
    Checks: the transforms are the public functions defined in each file, as <file>.<function>. The ones
    starting with _ and the imported ones aren't.

    If it fails: jobs wouldn't find their transforms, or could call helpers that aren't meant for them.
    """
    write(tmp_path, "table.py", "from os.path import join\ndef double(data): return data * 2\ndef _help(): ...\n")
    transforms = PythonTransformationRepository(tmp_path)

    assert transforms.find("table.double")(2) == 4
    assert list(transforms.find_all()) == ["table.double"]
    for name in ("table._help", "table.join", "table.missing", "missing.double", "double"):
        assert transforms.find(name) is None


def test_a_transform_is_read_again_when_its_file_changes(tmp_path):
    """
    Checks: after editing its file, the function found is the new one.

    If it fails: every change in a transform would need a restart of the server.
    """
    transforms = PythonTransformationRepository(tmp_path)
    write(tmp_path, "table.py", "def value(): return 1\n")
    assert transforms.find("table.value")() == 1
    write(tmp_path, "table.py", "def value(): return 'other'\n")

    assert transforms.find("table.value")() == "other"


def test_a_file_named_as_a_module_does_not_replace_it(tmp_path):
    """
    Checks: transforms/json.py works, and Python's own json is still the one everything else uses.

    If it fails: the name of a user's file could break Hermes itself.
    """
    write(tmp_path, "json.py", "def loads(data): return 'mine'\n")

    assert PythonTransformationRepository(tmp_path).find("json.loads")("{}") == "mine"
    assert json.loads("{}") == {}
