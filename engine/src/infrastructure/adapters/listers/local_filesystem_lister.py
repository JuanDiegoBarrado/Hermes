from pathlib import Path

from application.ports.filesystem_lister import FilesystemLister
from domain.location import Location
from infrastructure.adapters.job_path import job_path


class LocalFilesystemLister(FilesystemLister):
    """FilesystemLister of the local file system. With a `root`, the paths of the job are inside it
    (see job_path)."""

    def __init__(self, location: Location, root: Path | None = None) -> None:
        super().__init__(location)
        self._root = root

    def _list(self, folder: str) -> list[str]:
        directory = job_path(folder, self._root)
        if not directory.is_dir():
            return []
        return [entry.name for entry in directory.iterdir() if entry.is_file()]

    def _move(self, path: str, target: str) -> None:
        destination = job_path(target, self._root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        job_path(path, self._root).replace(destination)
