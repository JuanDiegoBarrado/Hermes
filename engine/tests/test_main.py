"""Tests of main.py: what Hermes takes from the environment when it starts, and how it is wired."""

import logging
from pathlib import Path

import pytest

import main
from infrastructure.adapters.readers import garmin_reader
from infrastructure.adapters.repositories.job_repositories.yaml_job_repository import YamlJobRepository

SMTP = {"ALERT_EMAIL": "jd@example.com", "SMTP_HOST": "smtp.example.com", "SMTP_USER": "u", "SMTP_PASSWORD": "p"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in (*SMTP, "SMTP_PORT", "HERMES_WAKEUP_SECONDS", "WORKSPACE_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_reads_how_often_to_wake_up(monkeypatch):
    """
    Checks: HERMES_WAKEUP_SECONDS is read as a number, and is 900 when it isn't set.

    If it fails: the server would look at its extractions at another pace than the one configured.
    """
    assert main.wakeup_seconds() == 900
    monkeypatch.setenv("HERMES_WAKEUP_SECONDS", "0.5")
    assert main.wakeup_seconds() == 0.5


@pytest.mark.parametrize("value", ["0", "-1", "soon", ""])
def test_rejects_a_wakeup_that_is_not_a_positive_number(monkeypatch, value):
    """
    Checks: zero, a negative number, text and an empty value fail with a ValueError.

    If it fails: the server would loop without a rest, using a whole CPU.
    """
    monkeypatch.setenv("HERMES_WAKEUP_SECONDS", value)

    with pytest.raises(ValueError):
        main.wakeup_seconds()


def test_there_are_e_mails_only_with_everything_set(monkeypatch):
    """
    Checks: there is a notifier when every variable of the e-mail but SMTP_PORT is set, and none when one
    is missing or empty.

    If it fails: every failure would try to send an e-mail it can't, or none would be sent.
    """
    assert main.build_notifier() is None
    for name, value in SMTP.items():
        monkeypatch.setenv(name, value)
    assert main.build_notifier() is not None
    monkeypatch.setenv("SMTP_HOST", "")
    assert main.build_notifier() is None


def test_the_workspace_is_the_folder_configured(monkeypatch, tmp_path):
    """
    Checks: the workspace is workspace/ in the folder of Hermes, the one of WORKSPACE_DIR when it is set,
    relative to the folder of Hermes unless it is absolute.

    If it fails: Hermes would run the extractions of another folder, or none.
    """
    root = Path(__file__).parents[2]
    assert main.workspace_dir() == root / "workspace"
    monkeypatch.setenv("WORKSPACE_DIR", "examples")
    assert main.workspace_dir() == root / "examples"
    (tmp_path / "extractions").mkdir()
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path))
    assert main.workspace_dir() == tmp_path


def test_a_workspace_that_does_not_exist_stops_hermes(monkeypatch, tmp_path):
    """
    Checks: a WORKSPACE_DIR that doesn't exist, or has no extractions/ in it, fails with a ValueError.

    If it fails: the server would start with a mistyped WORKSPACE_DIR, find no extractions and run nothing.
    """
    wrong = tmp_path / "wrokspace"
    monkeypatch.setenv("WORKSPACE_DIR", str(wrong))

    with pytest.raises(ValueError):
        main.workspace_dir()
    wrong.mkdir()  # as Docker Desktop does
    with pytest.raises(ValueError):
        main.workspace_dir()


def test_a_workspace_of_hermes_1_stops_hermes_and_says_what_to_do(monkeypatch, tmp_path):
    """
    Checks: a workspace with jobs/ and without extractions/ fails with a ValueError that says where its files
    go now.

    If it fails: whoever updates Hermes would be told that their workspace isn't one, or that it has nothing to
    run.
    """
    (tmp_path / "jobs").mkdir()
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path))

    with pytest.raises(ValueError, match="extractions/<name>/jobs/"):
        main.workspace_dir()


@pytest.mark.parametrize(
    "arguments, files",
    [
        (["run"], []),
        (["run", "shop/sales"], []),
        (["run", "--log"], ["draft/*.log", "shop/*.log"]),
        (["run", "shop/sales", "--log"], ["shop/*_sales.log"]),
    ],
    ids=["run", "run a job", "run with --log", "run a job with --log"],
)
def test_the_log_of_a_run_goes_to_the_screen_or_to_its_file(monkeypatch, tmp_path, caplog, arguments, files):
    """
    Checks: the whole program, from its command line. `run` writes no files and shows what each job does; with
    --log, each run leaves its file in data/logs/ of the workspace, also that of an extraction that can't be
    read, and what each job does isn't shown (the test id says which).

    If it fails: the logs would be somewhere the workspace doesn't cover, and be lost with the container, or
    --log would do nothing.
    """
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path))
    (tmp_path / "data" / "input").mkdir(parents=True)
    (tmp_path / "data" / "input" / "in.csv").write_text("a\n1\n", encoding="utf-8")
    for path, text in {
        "draft/draft.yaml": "schedule: {cron: every day}",
        "shop/shop.yaml": "",
        "shop/jobs/sales.yaml": """
origin: {location: {system: input, path: in.csv}, format: csv}
destination: {location: {system: output, path: out.csv}, format: csv}
""",
    }.items():
        file = tmp_path / "extractions" / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    with caplog.at_level(logging.INFO):
        main.start(arguments)

    logs = tmp_path / "data" / "logs"
    assert len(list(logs.rglob("*.log"))) == len(files)
    assert all(len(list(logs.glob(pattern))) == 1 for pattern in files)
    assert ("shop/sales: done" in caplog.text) == (not files)
    assert (tmp_path / "data" / "output" / "out.csv").is_file()


def run(workspace: Path, name: str, job: str) -> None:
    """Runs a job of the extraction shop of the workspace, with everything wired as main.py does."""
    jobs = workspace / "extractions" / "shop" / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    (jobs / f"{name}.yaml").write_text(job, encoding="utf-8")
    main.build_run_job_service(YamlJobRepository(workspace / "extractions"), workspace).execute("shop", name)


def test_runs_the_jobs_and_transforms_of_the_workspace(tmp_path):
    """
    Checks: a job of an extraction of the workspace finds its transform in the transforms/ of that extraction.

    If it fails: nothing the user writes in the workspace would run.
    """
    transforms = tmp_path / "extractions" / "shop" / "transforms"
    transforms.mkdir(parents=True)
    (transforms / "table.py").write_text("def double(data): return data * 2\n", encoding="utf-8")
    (tmp_path / "in.csv").write_text("a\n1\n", encoding="utf-8")
    folder = tmp_path.as_posix()

    run(tmp_path, "sales", f"""
origin: {{location: {{system: filesystem, path: "{folder}/in.csv"}}, format: csv}}
transforms: {{after: [{{name: table.double}}]}}
destination: {{location: {{system: filesystem, path: "{folder}/out.csv"}}, format: csv}}
""")

    assert (tmp_path / "out.csv").read_text(encoding="utf-8") == "a\n2\n"


@pytest.mark.parametrize("own", [False, True], ids=["default", "own"])
def test_garmin_takes_its_tokens_from_the_workspace(monkeypatch, tmp_path, own):
    """
    Checks: Garmin logs in with the tokens of data/garmin/ in the workspace, unless the job gives another
    tokenstore (the test id says which).

    If it fails: the tokens would have to be somewhere the workspace doesn't cover, and Garmin ask for a login.
    """
    used = []

    class Garmin:
        def login(self, tokenstore):
            used.append(Path(tokenstore))

        def get_activities_by_date(self, start, end):
            return [{"id": 1}]

    monkeypatch.setattr(garmin_reader, "Garmin", Garmin)

    option = f', tokenstore: "{(tmp_path / "mine").as_posix()}"' if own else ""

    run(tmp_path, "activities", f"""
origin: {{location: {{system: garmin, dataset: activities{option}}}, format: json}}
destination: {{location: {{system: filesystem, path: "{tmp_path.as_posix()}/out.csv"}}, format: csv}}
""")

    assert used == [tmp_path / "mine" if own else tmp_path / "data" / "garmin"]


def test_a_job_takes_its_files_from_input_and_leaves_them_in_output(tmp_path):
    """
    Checks: with `input` and `output`, a job reads the pending files of a folder of data/input/, writes in
    data/output/ and moves each one to done/ beside where it was.

    If it fails: the files left for Hermes wouldn't be read, or would be read again on every run.
    """
    folder = tmp_path / "data" / "input" / "sales"
    folder.mkdir(parents=True)
    (folder / "march.csv").write_text("a\n1\n", encoding="utf-8")

    run(tmp_path, "sales", """
origin: {location: {system: input, pattern: "sales/*.csv"}, format: csv}
destination: {location: {system: output, path: "sales/{name}.csv"}, format: csv}
""")

    assert (tmp_path / "data" / "output" / "sales" / "march.csv").read_text(encoding="utf-8") == "a\n1\n"
    assert [entry.name for entry in folder.iterdir()] == ["done"]
    assert len(list((folder / "done").iterdir())) == 1


@pytest.mark.parametrize("path", ["../secret.csv", "sales/../../secret.csv", "{folder}/secret.csv"])
@pytest.mark.parametrize(
    "origin, destination",
    [
        pytest.param('{{system: input, path: "{path}"}}', "{{system: output, path: out.csv}}", id="read"),
        pytest.param('{{system: input, pattern: "{path}"}}', "{{system: output, path: out.csv}}", id="list"),
        pytest.param("{{system: input, path: in.csv}}", '{{system: output, path: "{path}"}}', id="write"),
    ],
)
def test_input_and_output_do_not_leave_their_folders(tmp_path, origin, destination, path):
    """
    Checks: a path that leaves data/input/ or data/output/, with .. or by being absolute, fails with a
    ValueError, whether the job reads, lists or writes it (the test id says which).

    If it fails: a job meant for the workspace would read or overwrite other files of the machine.
    """
    (tmp_path / "data" / "input").mkdir(parents=True)
    (tmp_path / "data" / "input" / "in.csv").write_text("a\n1\n", encoding="utf-8")
    (tmp_path / "data" / "secret.csv").write_text("a\n1\n", encoding="utf-8")
    path = path.format(folder=(tmp_path / "data").as_posix())

    with pytest.raises(ValueError):
        run(tmp_path, "sales", f"""
origin: {{location: {origin.format(path=path)}, format: csv}}
destination: {{location: {destination.format(path=path)}, format: csv}}
""")

    assert (tmp_path / "data" / "secret.csv").read_text(encoding="utf-8") == "a\n1\n"
