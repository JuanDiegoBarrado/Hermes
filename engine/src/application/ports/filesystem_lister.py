from abc import abstractmethod
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from application.ports.lister import Item, Lister
from domain.location import Location

DONE_FOLDER = "done"


class FilesystemLister(Lister):
    """Lister of a file system (local, S3...). The location has `path` or `pattern`, one of the two:

    - `path`: that file. It is read every time and not moved.
    - `pattern`: the files of a folder whose name matches it (`*`, `?`, `[...]`), e.g.
      `gimnasio/*.xlsx`, in order of name. The wildcards only work in the name, not in the folder, and
      subfolders aren't looked into. The folder is the landing zone of the job: each file processed is
      moved to its subfolder `done/`, as `<name>_<YYYYMMDDHHMMSS><extension>` (UTC), so each run only
      finds what is pending.

    Each Item is the location with `path` instead of `pattern` (the other options are kept), and its
    name is that of the file, with its extension. Paths use `/`. Each system implements listing and
    moving; the rest is common.
    """

    def __init__(self, location: Location) -> None:
        options = dict(location.options)
        pattern = options.pop("pattern", None)
        if ("path" in options) == (pattern is not None):
            raise ValueError(f"The location '{location.system}' needs 'path' or 'pattern', one of the two")
        self._system = location.system
        self._options = options
        self._pattern = None if pattern is None else PurePosixPath(pattern)

    def items(self) -> list[Item]:
        if self._pattern is None:
            return [self._item(self._options["path"])]
        folder = self._pattern.parent
        names = sorted(name for name in self._list(str(folder)) if fnmatchcase(name, self._pattern.name))
        return [self._item(str(folder / name)) for name in names]

    def done(self, item: Item) -> None:
        if self._pattern is None:
            return
        path = item.location.options["path"]
        file = PurePosixPath(path)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        self._move(path, str(file.parent / DONE_FOLDER / f"{file.stem}_{timestamp}{file.suffix}"))

    def _item(self, path: str) -> Item:
        return Item(Location(self._system, {**self._options, "path": path}), PurePosixPath(path).name)

    @abstractmethod
    def _list(self, folder: str) -> list[str]:
        """The names of the files directly in `folder` (not in its subfolders). None if it doesn't exist."""

    @abstractmethod
    def _move(self, path: str, target: str) -> None:
        """Moves the file `path` to `target`, creating its folder if needed."""
