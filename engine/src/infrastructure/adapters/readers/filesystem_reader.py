from pathlib import Path

from application.ports.reader import Reader
from infrastructure.adapters.job_path import job_path


class FilesystemReader(Reader):
    """Reads a file. Options: `path`, inside `root` when there is one (see job_path)."""

    def __init__(self, path: str, root: Path | None = None) -> None:
        self._path = job_path(path, root)

    def read(self) -> bytes:
        return self._path.read_bytes()
