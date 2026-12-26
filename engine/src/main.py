"""Where Hermes starts: puts the pieces together and launches the command line.

    python engine/src/main.py run [extraction | extraction/job] [--log]
    python engine/src/main.py serve [extraction ...]

Everything of the user is in the workspace: the extractions in extractions/, each with its jobs and its
transformations, and the data in data/, with the logs in data/logs/.

Settings, in the .env in the folder of Hermes (a variable already set in the environment wins):
    WORKSPACE_DIR           the folder of the workspace, absolute or relative to that of Hermes (by
                            default: workspace)
    HERMES_WAKEUP_SECONDS   in server mode, how often it wakes up at least (by default: 900)

    The e-mail sent when an extraction fails in server mode. If any is missing (but SMTP_PORT), none is sent:
    ALERT_EMAIL             who gets it
    SMTP_HOST               SMTP server it is sent through, as SMTP_USER, who is also the sender
    SMTP_PORT               465 uses TLS, any other STARTTLS (by default: 587)
    SMTP_USER
    SMTP_PASSWORD           in Gmail: smtp.gmail.com, 587 and an app password (not the account's)

    Those the jobs use with ${NAME} (see YamlJobRepository).
"""

import logging
import os
import sys
from datetime import timedelta
from functools import partial
from pathlib import Path

from dotenv import load_dotenv

from application.factories.lister_factory import ListerFactory
from application.factories.parser_factory import ParserFactory
from application.factories.reader_factory import ReaderFactory
from application.factories.serializer_factory import SerializerFactory
from application.factories.writer_factory import WriterFactory
from application.services.run_due_extractions_service import RunDueExtractionsService
from application.services.run_extraction_service import RunExtractionService
from application.services.run_job_service import RunJobService
from infrastructure.adapters.listers.local_filesystem_lister import LocalFilesystemLister
from infrastructure.adapters.parsers.csv_parser import CsvParser
from infrastructure.adapters.parsers.json_parser import JsonParser
from infrastructure.adapters.parsers.xlsx_parser import XlsxParser
from infrastructure.adapters.parsers.yaml_parser import YamlParser
from infrastructure.adapters.notifiers.email_notifier import EmailNotifier
from infrastructure.adapters.readers.filesystem_reader import FilesystemReader
from infrastructure.adapters.readers.garmin_reader import GarminReader
from infrastructure.adapters.readers.http_reader import HttpReader
from infrastructure.adapters.readers.s3_reader import S3Reader
from infrastructure.adapters.repositories.extraction_repositories.yaml_extraction_repository import (
    YamlExtractionRepository,
)
from infrastructure.adapters.repositories.job_repositories.yaml_job_repository import YamlJobRepository
from infrastructure.adapters.repositories.transformation_repositories.python_transformation_repository import (
    PythonTransformationRepository,
)
from infrastructure.adapters.run_logs.file_run_log import FileRunLog
from infrastructure.adapters.run_logs.screen_run_log import ScreenRunLog
from infrastructure.adapters.serializers.csv_serializer import CsvSerializer
from infrastructure.adapters.serializers.json_serializer import JsonSerializer
from infrastructure.adapters.serializers.yaml_serializer import YamlSerializer
from infrastructure.adapters.writers.filesystem_writer import FilesystemWriter
from infrastructure.adapters.writers.http_writer import HttpWriter
from infrastructure.adapters.writers.s3_writer import S3Writer
from infrastructure.cli.app import main, parse

# The folder of Hermes, with the .env and, by default, the workspace. In the Docker image it is /
ROOT = Path(__file__).resolve().parents[2]

# What the e-mail needs. SMTP_PORT is optional (587 by default)
EMAIL_VARIABLES = ("ALERT_EMAIL", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")


def workspace_dir() -> Path:
    """The folder with everything of the user: extractions/ and data/."""
    workspace = ROOT / (os.getenv("WORKSPACE_DIR") or "workspace")
    # Looks for extractions/, not only for the folder: Docker Desktop creates an empty one if it doesn't exist
    if (workspace / "extractions").is_dir():
        return workspace
    if (workspace / "jobs").is_dir():
        raise ValueError(
            f"The workspace is of Hermes 1, with its jobs in jobs/: {workspace}. Since Hermes 2 they go in "
            "extractions/<name>/jobs/, their transforms in extractions/<name>/transforms/ and their schedule in "
            "extractions/<name>/<name>.yaml. The README says how to move them"
        )
    raise ValueError(f"WORKSPACE_DIR is not a workspace, it has no folder extractions/: {workspace}")


def wakeup_seconds() -> float:
    value = os.getenv("HERMES_WAKEUP_SECONDS", "900")
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0
    if seconds <= 0:
        raise ValueError(f"HERMES_WAKEUP_SECONDS must be a number of seconds greater than 0, not '{value}'")
    return seconds


def build_notifier() -> EmailNotifier | None:
    """The one that sends e-mails, or None if any of the EMAIL_VARIABLES is missing."""
    missing = [name for name in EMAIL_VARIABLES if not os.getenv(name)]
    if missing:
        if len(missing) < len(EMAIL_VARIABLES):
            logging.getLogger(__name__).warning("No failure e-mails will be sent: missing %s", missing)
        return None
    return EmailNotifier(
        host=os.environ["SMTP_HOST"],
        port=int(os.getenv("SMTP_PORT") or 587),
        user=os.environ["SMTP_USER"],
        password=os.environ["SMTP_PASSWORD"],
        to=os.environ["ALERT_EMAIL"],
    )


def build_run_job_service(jobs: YamlJobRepository, workspace: Path) -> RunJobService:
    """The service with every system and format there is.

    The systems `input` and `output` are `filesystem` inside data/input/ and data/output/ of the workspace.
    """
    data = workspace / "data"
    return RunJobService(
        jobs=jobs,
        transformations=PythonTransformationRepository(workspace / "extractions"),
        listers=ListerFactory(
            {"filesystem": LocalFilesystemLister, "input": partial(LocalFilesystemLister, root=data / "input")}
        ),
        readers=ReaderFactory(
            {
                "filesystem": FilesystemReader,
                "input": partial(FilesystemReader, root=data / "input"),
                "http": HttpReader,
                "s3": S3Reader,
                # A job can still give its own tokenstore
                "garmin": partial(GarminReader, tokenstore=str(data / "garmin")),
            }
        ),
        parsers=ParserFactory({"csv": CsvParser, "json": JsonParser, "yaml": YamlParser, "xlsx": XlsxParser}),
        serializers=SerializerFactory({"csv": CsvSerializer, "json": JsonSerializer, "yaml": YamlSerializer}),
        writers=WriterFactory(
            {
                "filesystem": FilesystemWriter,
                "output": partial(FilesystemWriter, root=data / "output"),
                "http": HttpWriter,
                "s3": S3Writer,
            }
        ),
    )


def start(argv: list[str]) -> int:
    """Puts everything together and does what the command line asks for. Returns the exit code."""
    args = parse(argv)
    wakeup = wakeup_seconds()
    workspace = workspace_dir()
    extractions = YamlExtractionRepository(workspace / "extractions")
    jobs = YamlJobRepository(workspace / "extractions")
    run_log = FileRunLog(workspace / "data" / "logs") if args.log else ScreenRunLog()
    run_job = build_run_job_service(jobs, workspace)
    run_extraction = RunExtractionService(extractions, jobs, run_job, run_log)
    # How late a run has to be to be logged: the loop wakes up at the time of each run, so going over the
    # longest it waits only happens if the machine was asleep or very busy.
    run_due_extractions = RunDueExtractionsService(
        extractions, run_extraction, run_log, late_after=timedelta(seconds=wakeup), notifier=build_notifier()
    )
    return main(args, run_job, run_extraction, run_due_extractions, run_log, wakeup)


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    sys.exit(start(sys.argv[1:]))
