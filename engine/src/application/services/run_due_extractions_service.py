import logging
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta

from application.ports.notifier import Notifier
from application.ports.repositories.extraction_repository import ExtractionRepository, InvalidExtractionError
from application.ports.run_log import RunLog
from application.services.run_extraction_service import JobsFailedError, RunExtractionService
from domain.schedule import Schedule

logger = logging.getLogger(__name__)


@dataclass
class _Planned:
    schedule: Schedule
    next_run: datetime


class RunDueExtractionsService:
    """Use case: one pass of the server mode. Runs the extractions with a schedule that are due.

    It serves the extractions asked for by name or, if none is, every one that is `enabled`. One that can't
    be read is left out until it can, and the others go on.

    It keeps in memory the next run of each extraction. It is worked out the first time the extraction is
    seen (on start, or when it is added or its schedule changes), so the extractions are read again on every
    pass and the changes in their files apply without restarting.

    If several runs have gone by when an extraction is looked at (the machine was asleep, or another took
    longer than its interval), only the last one runs and the earlier ones are logged as missed. If the one
    that runs is more than `late_after` late, that is logged too. What happens while the server is stopped is
    neither known nor logged.

    If there is a `notifier`, it is told once of every run that fails, however many of its jobs did, and of
    every extraction that can't be read: also once, not on every pass, unless its error changes. With each
    e-mail there is a log of `run_log`: RunExtractionService writes that of a run, and this one that of an
    extraction that can't be read.
    """

    def __init__(
        self,
        extractions: ExtractionRepository,
        run_extraction: RunExtractionService,
        run_log: RunLog,
        late_after: timedelta,
        notifier: Notifier | None = None,
    ) -> None:
        self._extractions = extractions
        self._run_extraction = run_extraction
        self._run_log = run_log
        self._late_after = late_after
        self._notifier = notifier
        self._planned: dict[str, _Planned] = {}
        self._invalid: dict[str, str] = {}  # the error already told of each extraction that can't be read

    def execute(self, now: datetime, names: list[str] | None = None) -> datetime | None:
        """Runs, one after another, the extractions due at `now` (with a time zone): those in `names`, even if
        they aren't enabled, or if it is None the ones that are. Returns the next run of all of them, or None
        if none has a schedule."""
        self._refresh(now, names)
        due = sorted((p.next_run, name) for name, p in self._planned.items() if p.next_run <= now)
        for _, name in due:
            self._run(name, now)
        return min((p.next_run for p in self._planned.values()), default=None)

    def _refresh(self, now: datetime, names: list[str] | None) -> None:
        """Brings the plan up to date with the extractions there are now."""
        schedules, invalid = {}, {}
        for name in self._extractions.find_names() if names is None else names:
            try:
                extraction = self._extractions.find(name)
            except InvalidExtractionError as exc:
                invalid[name] = str(exc)
                continue
            if extraction is None:
                logger.warning("There is no extraction '%s'", name)
            elif extraction.schedule is not None and (names is not None or extraction.enabled):
                schedules[name] = extraction.schedule
        for name in self._planned.keys() - schedules.keys():
            del self._planned[name]
            logger.info("%s: no longer planned (it is gone, disabled, not valid or without a schedule)", name)
        for name, schedule in schedules.items():
            planned = self._planned.get(name)
            if planned is None or planned.schedule != schedule:
                self._planned[name] = _Planned(schedule, schedule.next_run(now))
                logger.info("%s: planned with '%s'. Next run: %s", name, schedule.cron, self._planned[name].next_run)
        told, self._invalid = self._invalid, invalid
        for name, error in invalid.items():
            if told.get(name) != error:
                logger.error("%s: it won't run, it is not a valid extraction", name)
                with self._run_log.execution(name):
                    logger.error("%s: failed, it is not a valid extraction\n%s", name, error)
                self._notify_failure(name, error)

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
            logger.warning("%s: %d run(s) missed, due between %s and %s", name, len(missed), missed[0], missed[-1])
        delay = now - scheduled
        if delay > self._late_after:
            logger.warning(
                "%s: it runs %s late (it was due at %s)",
                name,
                timedelta(seconds=int(delay.total_seconds())),
                scheduled,
            )
        logger.info("%s: running (due at %s)", name, scheduled)
        try:
            self._run_extraction.execute(name)
        except JobsFailedError as exc:
            logger.error("%s. Next run: %s", exc.summary, planned.next_run)
            self._notify_failure(name, str(exc), scheduled)
        except Exception:  # a broken extraction doesn't stop the server
            logger.exception("%s: failed. Next run: %s", name, planned.next_run)
            self._notify_failure(name, traceback.format_exc(), scheduled)
        else:
            logger.info("%s: finished. Next run: %s", name, planned.next_run)

    def _notify_failure(self, name: str, error: str, scheduled: datetime | None = None) -> None:
        if self._notifier is None:
            return
        try:
            self._notifier.notify_failure(name, error, scheduled)
        except Exception:  # if telling it fails, the server goes on
            logger.exception("%s: could not tell that it failed", name)
