import argparse
import logging
import signal
import sys
import threading
from datetime import datetime

from application.ports.repositories.extraction_repository import InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError
from application.ports.run_log import RunLog
from application.services.run_due_extractions_service import RunDueExtractionsService
from application.services.run_extraction_service import (
    ExtractionsFailedError,
    JobsFailedError,
    RunExtractionService,
)
from application.services.run_job_service import NotFoundError, RunJobService

logger = logging.getLogger(__name__)


def parse(argv: list[str]) -> argparse.Namespace:
    """What the command line of Hermes asks for. If it is wrong, it says why and exits.

        hermes run                       runs once every extraction that is `enabled`
        hermes run <extraction>          runs once that extraction, even if it is disabled
        hermes run <extraction>/<job>    runs once only that job, even if it is disabled
        hermes run ... --log             the same, with the log of each run in a file instead of on the screen
        hermes serve [extraction ...]    server mode: runs the extractions on their schedule until Ctrl+C; only
                                         the ones named or, with no names, the ones that are `enabled`

    In both commands, `log` says whether the log of each run goes to a file: in server mode it always does.
    """
    parser = argparse.ArgumentParser(prog="hermes")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Runs now, and once, an extraction or a job")
    run.add_argument(
        "name",
        nargs="?",
        help="<extraction> or <extraction>/<job>, even if it is disabled (by default: the enabled extractions)",
    )
    run.add_argument(
        "--log",
        action="store_true",
        help="Writes the log of each run in a file of data/logs/, as the server does, instead of on the screen",
    )
    serve = commands.add_parser("serve", help="Runs the extractions on their schedule until Ctrl+C")
    serve.set_defaults(log=True)
    serve.add_argument(
        "extractions",
        nargs="*",
        help="The extractions to serve, even if they are disabled (by default: the enabled ones)",
    )
    args = parser.parse_args(argv)
    if args.command == "serve" and any("/" in name for name in args.extractions):
        parser.error("serve takes extractions, not jobs: the schedule is that of the extraction")
    return args


def main(
    args: argparse.Namespace,
    run_job: RunJobService,
    run_extraction: RunExtractionService,
    run_due_extractions: RunDueExtractionsService,
    run_log: RunLog,
    wakeup_seconds: float,
) -> int:
    """Does what `args`, from parse(), asks for. Returns the exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.command == "serve":
        _serve(run_due_extractions, wakeup_seconds, args.extractions or None)
        return 0
    if args.name is not None and "/" in args.name:
        extraction, _, job = args.name.partition("/")
        return _run_job(extraction, job, run_job, run_log)
    return _run_extractions(args.name, run_extraction)


def _run_job(extraction: str, name: str, run_job: RunJobService, run_log: RunLog) -> int:
    """Runs only that job. Its log is opened here: RunExtractionService, which opens the rest, has no part in it."""
    job_id = f"{extraction}/{name}"
    with run_log.execution(extraction, name):
        try:
            run_job.execute(extraction, name)
        except (InvalidJobError, NotFoundError) as exc:
            logger.error("%s: failed\n%s", job_id, exc)
            return 1
        except Exception:
            logger.exception("%s: failed", job_id)
            return 1
        logger.info("%s: done", job_id)
        return 0


def _run_extractions(name: str | None, run_extraction: RunExtractionService) -> int:
    """Runs that extraction or, if `name` is None, every enabled one."""
    try:
        if name is None:
            run_extraction.execute_enabled()
        else:
            run_extraction.execute(name)
    except NotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (ExtractionsFailedError, InvalidExtractionError, JobsFailedError):  # already in the log of its run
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
