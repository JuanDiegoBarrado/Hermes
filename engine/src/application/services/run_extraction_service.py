import logging
import traceback

from application.ports.repositories.extraction_repository import ExtractionRepository, InvalidExtractionError
from application.ports.repositories.job_repository import InvalidJobError, JobRepository
from application.ports.run_log import RunLog
from application.services.run_job_service import NotFoundError, RunJobService
from domain.extraction import Extraction

logger = logging.getLogger(__name__)


class JobsFailedError(Exception):
    """Some of the jobs of an extraction failed; the others ran. `summary` is one line with which ones, and
    the whole text has also the error of each."""

    def __init__(self, extraction: str, ran: int, errors: dict[str, str]) -> None:
        self.summary = f"{extraction}: {len(errors)} of {ran} jobs failed ({', '.join(errors)})"
        details = "\n".join(f"--- {extraction}/{name}\n{error}" for name, error in errors.items())
        super().__init__(f"{self.summary}\n\n{details}")


class ExtractionsFailedError(Exception):
    """Some of the extractions run failed; the others ran. The error of each is already in the log."""


class RunExtractionService:
    """Use case: run an extraction, that is, each of its enabled jobs, one after another.

    Running each one is up to RunJobService, the same as when a job is run alone. If one fails, or can't be
    read, the others run all the same, and JobsFailedError is raised at the end. A disabled job is skipped,
    even if it can't be read.

    What happens in each run, failures included, is written in its own log of `run_log`.
    """

    def __init__(
        self, extractions: ExtractionRepository, jobs: JobRepository, run_job: RunJobService, run_log: RunLog
    ) -> None:
        self._extractions = extractions
        self._jobs = jobs
        self._run_job = run_job
        self._run_log = run_log

    def execute(self, name: str) -> None:
        """Runs the extraction with that name, even if it is disabled. Raises NotFoundError if it doesn't
        exist, and InvalidExtractionError if it can't be read."""
        extraction = self._find(name)
        if extraction is None:
            raise NotFoundError(f"There is no extraction '{name}'")
        self._run(extraction)

    def execute_enabled(self) -> None:
        """Runs every enabled extraction, with or without a schedule. If one fails, or can't be read, the
        others run all the same, and ExtractionsFailedError is raised at the end."""
        failed = []
        for name in self._extractions.find_names():
            try:
                extraction = self._find(name)
                if extraction is not None and extraction.enabled:
                    self._run(extraction)
                else:
                    logger.info("%s: skipped, it is disabled", name)
            except (InvalidExtractionError, JobsFailedError):  # already in its log
                failed.append(name)
        if failed:
            raise ExtractionsFailedError(f"{len(failed)} extractions failed ({', '.join(failed)})")

    def _find(self, name: str) -> Extraction | None:
        """The extraction, or None if there isn't one. If it can't be read, its log says so, as of any other run
        that fails."""
        try:
            return self._extractions.find(name)
        except InvalidExtractionError as exc:
            with self._run_log.execution(name):
                logger.error("%s: failed, it is not a valid extraction\n%s", name, exc)
            raise

    def _run(self, extraction: Extraction) -> None:
        with self._run_log.execution(extraction.name):
            logger.info("%s: %d jobs", extraction.name, len(extraction.jobs))
            ran, errors = 0, {}
            for name in extraction.jobs:
                job_id = f"{extraction.name}/{name}"
                if not self._is_enabled(extraction.name, name):
                    logger.info("%s: skipped, it is disabled", job_id)
                    continue
                ran += 1
                try:
                    self._run_job.execute(extraction.name, name)
                except InvalidJobError as exc:
                    logger.error("%s: failed, it is not a valid job\n%s", job_id, exc)
                    errors[name] = str(exc)
                except Exception:  # the jobs are independent: a broken one doesn't stop the rest
                    logger.exception("%s: failed", job_id)
                    errors[name] = traceback.format_exc()
                else:
                    logger.info("%s: done", job_id)
            if errors:
                failure = JobsFailedError(extraction.name, ran, errors)
                logger.error(failure.summary)
                raise failure
            logger.info("%s: done", extraction.name)

    def _is_enabled(self, extraction: str, name: str) -> bool:
        """Whether the job has to run. One that is gone or isn't valid does: running it says what is wrong."""
        try:
            job = self._jobs.find(extraction, name)
        except InvalidJobError as exc:
            return exc.enabled
        return job is None or job.enabled
