from pathlib import Path

from application.ports.writer import Writer
from infrastructure.adapters.job_path import job_path


class FilesystemWriter(Writer):
    """Writes a file, creating the folders it needs. Options: `path`, inside `root` when there is one
    (see job_path)."""

    def __init__(self, path: str, root: Path | None = None) -> None:
        self._path = job_path(path, root)

    def write(self, content: bytes) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_bytes(content)
