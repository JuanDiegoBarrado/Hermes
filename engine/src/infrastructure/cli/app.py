import argparse
import logging
import signal
import sys
import threading
from datetime import datetime

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError
from application.services.run_due_extractions_service import RunDueExtractionsService
from application.services.run_extraction_service import (
    ExtractionsFailedError,
    JobsFailedError,
    RunExtractionService,
)
from application.services.run_job_service import NotFoundError, RunJobService

logger = logging.getLogger(__name__)


def main(
    argv: list[str],
    run_job: RunJobService,
    run_extraction: RunExtractionService,
    run_due_extractions: RunDueExtractionsService,
    wakeup_seconds: float,
) -> int:
    """The command line of Hermes. Returns the exit code.

        hermes run                       runs once every extraction that is `enabled`
        hermes run <extraction>          runs once that extraction, even if it is disabled
        hermes run <extraction>/<job>    runs once only that job, even if it is disabled
        hermes serve [extraction ...]    server mode: runs the extractions on their schedule until Ctrl+C; only
                                         the ones named or, with no names, the ones that are `enabled`
    """
    parser = argparse.ArgumentParser(prog="hermes")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Runs now, and once, an extraction or a job")
    run.add_argument(
        "name",
        nargs="?",
        help="<extraction> or <extraction>/<job>, even if it is disabled (by default: the enabled extractions)",
    )
    serve = commands.add_parser("serve", help="Runs the extractions on their schedule until Ctrl+C")
    serve.add_argument(
        "extractions",
        nargs="*",
        help="The extractions to serve, even if they are disabled (by default: the enabled ones)",
    )
    args = parser.parse_args(argv)
    if args.command == "serve" and any("/" in name for name in args.extractions):
        parser.error("serve takes extractions, not jobs: the schedule is that of the extraction")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.command == "serve":
        _serve(run_due_extractions, wakeup_seconds, args.extractions or None)
        return 0
    return _run(args.name, run_job, run_extraction)


def _run(name: str | None, run_job: RunJobService, run_extraction: RunExtractionService) -> int:
    """Runs what `name` says: a job, an extraction or, if it is None, every enabled one. Returns the exit code."""
    try:
        if name is None:
            run_extraction.execute_enabled()
        elif "/" in name:
            extraction, _, job = name.partition("/")
            run_job.execute(extraction, job)
            logger.info("%s: done", name)
        else:
            run_extraction.execute(name)
    except NotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (JobsFailedError, ExtractionsFailedError):  # already in the log
        return 1
    except (InvalidExtractionError, InvalidJobError) as exc:
        logger.error("%s: failed\n%s", name, exc)
        return 1
    except Exception:
        logger.exception("%s: failed", name)
        return 1
    return 0


def _serve(run_due_extractions: RunDueExtractionsService, wakeup_seconds: float, names: list[str] | None) -> None:
    """The loop of the server mode: runs what is due and waits until the next run, or `wakeup_seconds` at
    most, to look again at the clock (in case the machine slept or the time changed) and the extractions (in
    case one was added or changed).

    Ctrl+C / SIGTERM: finishes what is running and exits. A second Ctrl+C stops at once.
    """
    stop = threading.Event()

    def request_stop(*_: object) -> None:
        if stop.is_set():
            raise KeyboardInterrupt
        logger.info("Asked to stop: exiting when what is running ends (Ctrl+C again to stop now)")
        stop.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK = Ctrl+Break on Windows
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), request_stop)

    logger.info("Server started: it wakes up every %g s at most", wakeup_seconds)
    while not stop.is_set():
        try:
            next_run = run_due_extractions.execute(_now(), names)
        except Exception:  # e.g. the folder can't be listed: it is logged and retried on the next pass
            logger.exception("Error looking at the extractions")
            next_run = None
        if next_run is None:
            wait = wakeup_seconds
        else:
            wait = min(max((next_run - _now()).total_seconds(), 0), wakeup_seconds)
        # On Linux the signal cuts the wait at once; on Windows it doesn't (see the README).
        stop.wait(wait)
    logger.info("Server stopped")


def _now() -> datetime:
    return datetime.now().astimezone()
