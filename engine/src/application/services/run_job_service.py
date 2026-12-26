import logging
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from functools import partial
from pathlib import PurePosixPath
from typing import Any

from application.factories.lister_factory import ListerFactory
from application.factories.parser_factory import ParserFactory
from application.factories.reader_factory import ReaderFactory
from application.factories.serializer_factory import SerializerFactory
from application.factories.writer_factory import WriterFactory
from application.ports.repositories.job_repository import JobRepository
from application.ports.repositories.transformation_repository import TransformationRepository
from domain.job import Job
from domain.location import Location
from domain.transformation import Transformation

logger = logging.getLogger(__name__)


class NotFoundError(LookupError):
    """What was asked for by its name (an extraction, a job or a transformation) doesn't exist."""


class ItemsFailedError(Exception):
    """Some of the Items of a job that reads several failed; the others were processed."""


class RunJobService:
    """Use case: run a job, whether it is enabled or not.

    Origin -> bytes -> [before] -> DataFrame -> [after] -> bytes -> destination.

    The Lister of the origin's system says what is read: that path is followed once per Item (in a
    system that doesn't list, one: the location itself), and each Item is marked as processed as soon as
    its output is written (or, with `skip_empty` in the destination, as soon as it turns out to have no rows:
    then nothing is written). If one fails, the others go on and ItemsFailedError is raised at the end with
    the error of each; if there was only one, its own error is raised.

    In the texts of the options of the destination's location, every time it is written:
    - `{name}` is replaced by the name of the Item without its extension (that of the file read). Only
      if it has one.
    - `{timestamp}` is replaced by the moment it is written, as YYYYMMDDHHMMSS (UTC).
    """

    def __init__(
        self,
        jobs: JobRepository,
        transformations: TransformationRepository,
        listers: ListerFactory,
        readers: ReaderFactory,
        parsers: ParserFactory,
        serializers: SerializerFactory,
        writers: WriterFactory,
    ) -> None:
        self._jobs = jobs
        self._transformations = transformations
        self._listers = listers
        self._readers = readers
        self._parsers = parsers
        self._serializers = serializers
        self._writers = writers

    def execute(self, extraction: str, name: str) -> None:
        """Runs the job `name` of `extraction`. Raises NotFoundError if the job or one of its transformations
        doesn't exist; the latter is checked before reading the origin."""
        job = self._jobs.find(extraction, name)
        if job is None:
            raise NotFoundError(f"There is no job '{extraction}/{name}'")

        before = [self._resolve(extraction, t) for t in job.before]
        after = [self._resolve(extraction, t) for t in job.after]

        lister = self._listers.create(job.origin.location)
        items = lister.items()
        if not items:
            logger.info("%s: nothing pending", job.id)
        failures = []
        for item in items:
            try:
                raw = self._readers.create(item.location).read()
                self._run(job, raw, before, after, item.name)
                lister.done(item)
            except Exception:
                if len(items) == 1:
                    raise
                logger.exception("%s: '%s' failed", job.id, item.name)
                failures.append((item.name, traceback.format_exc()))
            else:
                if item.name is not None:
                    logger.info("%s: '%s' processed", job.id, item.name)
        if failures:
            names = ", ".join(f"'{name}'" for name, _ in failures)
            details = "\n".join(f"--- {name}\n{error}" for name, error in failures)
            raise ItemsFailedError(f"{job.id}: {len(failures)} of {len(items)} failed ({names})\n\n{details}")

    def _run(
        self,
        job: Job,
        raw: bytes,
        before: list[Callable[[Any], Any]],
        after: list[Callable[[Any], Any]],
        name: str | None,
    ) -> None:
        """From the bytes read to the destination. `name` is that of the Item, if it has one."""
        for transform in before:
            raw = transform(raw)
        data = self._parsers.create(job.origin.format).parse(raw)

        for transform in after:
            data = transform(data)
        if job.destination.skip_empty and len(data) == 0:
            logger.info("%s: nothing to write (0 rows)", job.id)
            return
        content = self._serializers.create(job.destination.format).serialize(data)
        self._writers.create(_destination(job.destination.location, name)).write(content)

    def _resolve(self, extraction: str, transformation: Transformation) -> Callable[[Any], Any]:
        """The function of the transformation, with its arguments already given."""
        function = self._transformations.find(extraction, transformation.name)
        if function is None:
            raise NotFoundError(f"There is no transformation '{transformation.name}' in '{extraction}'")
        return partial(function, **transformation.options)


def _destination(location: Location, name: str | None) -> Location:
    """`location` with `{name}` and `{timestamp}` replaced in the texts of its options."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")

    def fill(value: Any) -> Any:
        if isinstance(value, str):
            if "{name}" in value:
                if name is None:
                    raise ValueError("'{name}' only works if what is read has a name (e.g. a file)")
                value = value.replace("{name}", PurePosixPath(name).stem)
            return value.replace("{timestamp}", timestamp)
        if isinstance(value, dict):
            return {key: fill(item) for key, item in value.items()}
        if isinstance(value, list):
            return [fill(item) for item in value]
        return value

    return Location(system=location.system, options=fill(dict(location.options)))
