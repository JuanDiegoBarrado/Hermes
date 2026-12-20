"""In-memory doubles of the ports, shared by the tests of the services."""

from datetime import datetime

from application.ports.filesystem_lister import FilesystemLister
from application.ports.notifier import Notifier
from application.ports.reader import Reader
from application.ports.repositories.job_repository import JobRepository
from application.ports.repositories.transformation_repository import TransformationRepository
from application.ports.writer import Writer
from domain.job import Job


class MemoryJobs(JobRepository):
    """Jobs in a dict. A value that is an exception is raised when its job is read, as an invalid file would."""

    def __init__(self, *jobs: Job) -> None:
        self.jobs: dict[str, Job | Exception] = {job.name: job for job in jobs}

    def find(self, name: str) -> Job | None:
        job = self.jobs.get(name)
        if isinstance(job, Exception):
            raise job
        return job

    def find_names(self) -> list[str]:
        return sorted(self.jobs)

    def find_all(self) -> list[Job]:
        return [self.find(name) for name in self.find_names()]

    def save(self, job: Job) -> None:
        self.jobs[job.name] = job

    def delete(self, name: str) -> None:
        self.jobs.pop(name, None)


class MemoryTransformations(TransformationRepository):
    def __init__(self, **functions) -> None:
        self._functions = {name.replace("__", "."): function for name, function in functions.items()}

    def find(self, name: str):
        return self._functions.get(name)

    def find_all(self):
        return dict(self._functions)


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


class RecordingNotifier(Notifier):
    def __init__(self, error: Exception | None = None) -> None:
        self.failures: list[tuple[str, datetime, str]] = []
        self._error = error

    def notify_failure(self, job: str, scheduled: datetime, error: str) -> None:
        self.failures.append((job, scheduled, error))
        if self._error is not None:
            raise self._error
