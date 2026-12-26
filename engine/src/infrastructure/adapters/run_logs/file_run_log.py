import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from application.ports.run_log import RunLog

logger = logging.getLogger(__name__)


class FileRunLog(RunLog):
    """A file per run: `<directory>/<extraction>/<YYYY-MM-DD_HH-MM-SS>.log`, with the local time it starts at
    and, if only a job runs, `_<job>` behind it. Hermes never deletes them.

    During the run, everything logged goes to its file and not to the screen, whoever logs it; what is logged
    outside of any run stays on the screen, as does the whole run if its file can't be opened. It changes the
    handlers of the root logger, so two runs can't be open at once.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    @contextmanager
    def execution(self, extraction: str, job: str | None = None) -> Iterator[None]:
        try:
            file = self._open(extraction, job)
        except OSError as exc:
            logger.warning("%s: its log can't be written, so it goes on here: %s", extraction, exc)
            yield
            return
        logger.info("%s: its log is %s", extraction, file.baseFilename)
        root = logging.getLogger()
        screen, root.handlers = root.handlers, [file]
        try:
            yield
        finally:
            root.handlers = screen
            try:
                file.close()
            except OSError as exc:  # e.g. the disk is full
                logger.warning("%s: its log is not complete: %s", extraction, exc)

    def _open(self, extraction: str, job: str | None) -> logging.FileHandler:
        folder = self._directory / extraction
        folder.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + (f"_{job}" if job else "")
        path, number = folder / f"{name}.log", 1
        while path.exists():  # another run started in the same second
            number += 1
            path = folder / f"{name}_{number}.log"
        file = logging.FileHandler(path, encoding="utf-8")
        file.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S"))
        return file
