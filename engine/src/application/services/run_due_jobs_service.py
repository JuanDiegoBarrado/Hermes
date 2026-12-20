import logging
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta

from application.ports.notifier import Notifier
from application.ports.repositories.job_repository import InvalidJobError, JobRepository
from application.services.run_job_service import RunJobService
from domain.schedule import Schedule

logger = logging.getLogger(__name__)


@dataclass
class _Planned:
    schedule: Schedule
    next_run: datetime


class RunDueJobsService:
    """Use case: one pass of the server mode. Runs the jobs with a schedule that are due.

    It serves the jobs asked for by name or, if none is, every one that is `enabled`. A disabled job that
    can't be read (an environment variable is missing...) is ignored with a warning; one that is enabled
    (or asked for by its name) makes the pass fail.

    It keeps in memory the next run of each job. It is worked out the first time the job is seen (on
    start, or when it is added or its schedule changes), so the jobs are read again on every pass and the
    changes in their YAML apply without restarting.

    If several runs have gone by when a job is looked at (the machine was asleep, or a job took longer
    than its interval), only the last one runs and the earlier ones are logged as missed. If the one that
    runs is more than `late_after` late, that is logged too. What happens while the server is stopped is
    neither known nor logged.

    If there is a `notifier`, it is told of every job that fails.
    """

    def __init__(
        self, jobs: JobRepository, run_job: RunJobService, late_after: timedelta, notifier: Notifier | None = None
    ) -> None:
        self._jobs = jobs
        self._run_job = run_job
        self._late_after = late_after
        self._notifier = notifier
        self._planned: dict[str, _Planned] = {}

    def execute(self, now: datetime, names: list[str] | None = None) -> datetime | None:
        """Runs, one after another, the jobs due at `now` (with a time zone): those in `names`, even if they
        aren't enabled, or if it is None the ones that are. Returns the next run of all of them, or None if
        none has a schedule."""
        self._refresh(now, names)
        due = sorted((p.next_run, name) for name, p in self._planned.items() if p.next_run <= now)
        for _, name in due:
            self._run(name, now)
        return min((p.next_run for p in self._planned.values()), default=None)

    def _refresh(self, now: datetime, names: list[str] | None) -> None:
        """Brings the plan up to date with the jobs there are now."""
        schedules = {}
        for name in self._jobs.find_names() if names is None else names:
            try:
                job = self._jobs.find(name)
            except InvalidJobError as exc:
                if names is not None or exc.enabled:
                    raise
                logger.warning("Ignoring the disabled job '%s', which can't be read: %s", name, exc)
                continue
            if job is None:
                logger.warning("There is no job '%s'", name)
            elif job.schedule is not None and (names is not None or job.enabled):
                schedules[name] = job.schedule
        for name in self._planned.keys() - schedules.keys():
            del self._planned[name]
            logger.info("'%s' is no longer planned (it has no schedule or is disabled)", name)
        for name, schedule in schedules.items():
            planned = self._planned.get(name)
            if planned is None or planned.schedule != schedule:
                self._planned[name] = _Planned(schedule, schedule.next_run(now))
                logger.info("'%s' planned with '%s': next run %s", name, schedule.cron, self._planned[name].next_run)

    def _run(self, name: str, now: datetime) -> None:
        planned = self._planned[name]
        fires = []
        moment = planned.next_run
        while moment <= now:
            fires.append(moment)
            moment = planned.schedule.next_run(moment)
        planned.next_run = moment

        *missed, scheduled = fires
        if missed:
            logger.warning(
                "'%s': %d run(s) missed, due between %s and %s", name, len(missed), missed[0], missed[-1]
            )
        delay = now - scheduled
        if delay > self._late_after:
            logger.warning(
                "'%s' runs %s late (it was due at %s)",
                name,
                timedelta(seconds=int(delay.total_seconds())),
                scheduled,
            )
        logger.info("Running '%s' (due at %s)", name, scheduled)
        try:
            self._run_job.execute(name)
        except Exception:  # a broken job doesn't stop the server
            logger.exception("Job '%s' failed", name)
            self._notify_failure(name, scheduled, traceback.format_exc())
        else:
            logger.info("Job '%s' done. Next run: %s", name, planned.next_run)

    def _notify_failure(self, name: str, scheduled: datetime, error: str) -> None:
        if self._notifier is None:
            return
        try:
            self._notifier.notify_failure(name, scheduled, error)
        except Exception:  # if telling it fails, the server goes on
            logger.exception("Could not tell that the job '%s' failed", name)
