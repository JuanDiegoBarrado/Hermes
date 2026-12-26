"""In-memory doubles of the ports, shared by the tests of the services."""

from contextlib import AbstractContextManager, nullcontext
from datetime import datetime

from application.ports.filesystem_lister import FilesystemLister
from application.ports.notifier import Notifier
from application.ports.reader import Reader
from application.ports.repositories.extraction_repository import ExtractionRepository
from application.ports.repositories.job_repository import JobRepository
from application.ports.repositories.transformation_repository import TransformationRepository
from application.ports.run_log import RunLog
from application.ports.writer import Writer
from domain.extraction import Extraction
from domain.job import Job


class MemoryExtractions(ExtractionRepository):
    """Extractions in a dict. A value that is an exception is raised when its extraction is read, as an invalid
    file would."""

    def __init__(self, *extractions: Extraction) -> None:
        self.extractions: dict[str, Extraction | Exception] = {
            extraction.name: extraction for extraction in extractions
        }

    def find(self, name: str) -> Extraction | None:
        extraction = self.extractions.get(name)
        if isinstance(extraction, Exception):
            raise extraction
        return extraction

    def find_names(self) -> list[str]:
        return sorted(self.extractions)

    def find_all(self) -> list[Extraction]:
        return [self.find(name) for name in self.find_names()]

    def save(self, extraction: Extraction) -> None:
        self.extractions[extraction.name] = extraction


class MemoryJobs(JobRepository):
    """Jobs in a dict, by extraction and name. A value that is an exception is raised when its job is read, as
    an invalid file would."""

    def __init__(self, *jobs: Job) -> None:
        self.jobs: dict[tuple[str, str], Job | Exception] = {(job.extraction, job.name): job for job in jobs}

    def find(self, extraction: str, name: str) -> Job | None:
        job = self.jobs.get((extraction, name))
        if isinstance(job, Exception):
            raise job
        return job

    def find_names(self, extraction: str) -> list[str]:
        return sorted(name for owner, name in self.jobs if owner == extraction)

    def find_all(self) -> list[Job]:
        return [self.find(*key) for key in sorted(self.jobs)]

    def save(self, job: Job) -> None:
        self.jobs[job.extraction, job.name] = job

    def delete(self, extraction: str, name: str) -> None:
        self.jobs.pop((extraction, name), None)


class MemoryTransformations(TransformationRepository):
    """The functions of one extraction; any other has none."""

    def __init__(self, extraction: str, **functions) -> None:
        self._extraction = extraction
        self._functions = {name.replace("__", "."): function for name, function in functions.items()}

    def find(self, extraction: str, name: str):
        return self.find_all(extraction).get(name)

    def find_all(self, extraction: str):
        return dict(self._functions) if extraction == self._extraction else {}


class MemoryFiles:
    """A file system in a dict, with the adapters that use it as the system "memory". `broken` are the paths
    whose writing fails."""

    def __init__(self, files: dict[str, bytes] | None = None, broken: tuple[str, ...] = ()) -> None:
        self.files = dict(files or {})
        self.reads: list[str] = []
        memory = self

        class MemoryLister(FilesystemLister):
            def _list(self, folder: str) -> list[str]:
                prefix = f"{folder}/"
                names = [path.removeprefix(prefix) for path in memory.files if path.startswith(prefix)]
                return [name for name in names if "/" not in name]

            def _move(self, path: str, target: str) -> None:
                memory.files[target] = memory.files.pop(path)

        class MemoryReader(Reader):
            def __init__(self, path: str) -> None:
                self._path = path

            def read(self) -> bytes:
                memory.reads.append(self._path)
                return memory.files[self._path]

        class MemoryWriter(Writer):
            def __init__(self, path: str, labels: object = None) -> None:
                self._path = path
                memory.labels = labels

            def write(self, content: bytes) -> None:
                if self._path in broken:
                    raise OSError(f"cannot write {self._path}")
                memory.files[self._path] = content

        self.lister, self.reader, self.writer = MemoryLister, MemoryReader, MemoryWriter


class RecordingRunLog(RunLog):
    """Writes down the runs whose log is opened, as (extraction, job)."""

    def __init__(self) -> None:
        self.executions: list[tuple[str, str | None]] = []

    def execution(self, extraction: str, job: str | None = None) -> AbstractContextManager[None]:
        self.executions.append((extraction, job))
        return nullcontext()


class RecordingNotifier(Notifier):
    def __init__(self, error: Exception | None = None) -> None:
        self.failures: list[tuple[str, str, datetime | None]] = []
        self._error = error

    def notify_failure(self, extraction: str, error: str, scheduled: datetime | None = None) -> None:
        self.failures.append((extraction, error, scheduled))
        if self._error is not None:
            raise self._error
