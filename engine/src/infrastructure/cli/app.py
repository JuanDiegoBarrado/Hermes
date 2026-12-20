import argparse
import logging
import signal
import sys
import threading
from datetime import datetime

from application.services.run_due_jobs_service import RunDueJobsService
from application.services.run_job_service import RunJobService

logger = logging.getLogger(__name__)


def main(argv: list[str], run_job: RunJobService, run_due_jobs: RunDueJobsService, wakeup_seconds: float) -> int:
    """The command line of Hermes. Returns the exit code.

        hermes run <job>         runs that job once
        hermes serve [job ...]   server mode: runs the jobs on their schedule until Ctrl+C; only the ones
                                 named or, with no names, the ones that are `enabled`
    """
    parser = argparse.ArgumentParser(prog="hermes")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Runs a job once")
    run.add_argument("job", help="Name of the job (that of its file in jobs/, without .yaml)")
    serve = commands.add_parser("serve", help="Runs the jobs on their schedule until Ctrl+C")
    serve.add_argument(
        "jobs", nargs="*", help="The jobs to serve, even if they are disabled (by default: the enabled ones)"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.command == "serve":
        _serve(run_due_jobs, wakeup_seconds, args.jobs or None)
        return 0
    try:
        run_job.execute(args.job)
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    logger.info("Job '%s' done", args.job)
    return 0


def _serve(run_due_jobs: RunDueJobsService, wakeup_seconds: float, names: list[str] | None) -> None:
    """The loop of the server mode: runs what is due and waits until the next run, or `wakeup_seconds` at
    most, to look again at the clock (in case the machine slept or the time changed) and the jobs (in case
    one was added or changed).

    Ctrl+C / SIGTERM: finishes the job running and exits. A second Ctrl+C stops at once.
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
            next_run = run_due_jobs.execute(_now(), names)
        except Exception:  # e.g. a wrong YAML: it is logged and retried on the next pass
            logger.exception("Error looking at the jobs")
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
