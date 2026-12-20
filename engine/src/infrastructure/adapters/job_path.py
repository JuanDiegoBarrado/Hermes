import os
from pathlib import Path


def job_path(path: str, root: Path | None = None) -> Path:
    """The file or folder that a job calls `path`: relative to `root` and always inside it, or with no
    `root`, any of the machine, relative to the folder Hermes runs from.

    A link inside `root` can lead out of it: only whoever owns the folder can put it there.
    """
    if root is None:
        return Path(path)
    # normpath resolves the ".." without following links
    inside = Path(os.path.normpath(root / path))
    if not inside.is_relative_to(os.path.normpath(root)):
        raise ValueError(f"'{path}' is outside {root}")
    return inside
