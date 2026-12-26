"""Tests of FileRunLog: the file each run leaves."""

import logging
import re
from datetime import datetime
from pathlib import Path

import pytest

from infrastructure.adapters.run_logs import file_run_log
from infrastructure.adapters.run_logs.file_run_log import FileRunLog

logger = logging.getLogger("anything.that.logs")


@pytest.fixture(autouse=True)
def screen(caplog):
    """What goes to the screen: caplog hangs from the root logger, as the handler of the screen does."""
    caplog.set_level(logging.INFO)
    return caplog


def logs(directory: Path) -> dict[str, str]:
    """The text of every file, by its path in the directory."""
    return {
        file.relative_to(directory).as_posix(): file.read_text(encoding="utf-8") for file in directory.rglob("*.log")
    }


def test_each_run_goes_to_its_file_and_the_rest_to_the_screen(tmp_path, screen):
    """
    Checks: what is logged during a run is in the file of its extraction, and only there. What is logged before,
    between and after stays on the screen, which also says where each file is.

    If it fails: the log of a run would have lines of another or be cut short, or the screen would fill up with
    every run.
    """
    run_log = FileRunLog(tmp_path / "logs")

    logger.info("before")
    with run_log.execution("shop"):
        logger.info("sales: año")
    logger.info("between")
    with run_log.execution("gym"):
        logger.info("sets")
    logger.info("after")

    (gym, gym_text), (shop, shop_text) = sorted(logs(tmp_path / "logs").items())
    assert re.fullmatch(r"gym/\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.log", gym)
    assert re.fullmatch(r"shop/\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.log", shop)
    assert re.fullmatch(r"\d\d:\d\d:\d\d INFO    sets\n", gym_text)
    assert re.fullmatch(r"\d\d:\d\d:\d\d INFO    sales: año\n", shop_text)
    before, where_shop, between, where_gym, after = screen.messages
    assert (before, between, after) == ("before", "between", "after")
    assert Path(shop).name in where_shop and Path(gym).name in where_gym


def test_a_run_that_fails_leaves_its_whole_error_and_gives_the_screen_back(tmp_path, screen):
    """
    Checks: an error logged during a run is in its file with its traceback, and when the run ends with an
    exception, that comes out and what is logged later goes to the screen again.

    If it fails: the log wouldn't say why a run failed, or Hermes would go silent after the first failure.
    """
    with pytest.raises(OSError):
        with FileRunLog(tmp_path).execution("shop"):
            try:
                raise OSError("disk full")
            except OSError:
                logger.exception("sales: failed")
                raise
    logger.info("after")

    [text] = logs(tmp_path).values()
    assert "Traceback" in text and "OSError: disk full" in text
    assert screen.messages[-1] == "after"


def test_runs_in_the_same_second_do_not_share_a_file(tmp_path, monkeypatch):
    """
    Checks: three runs that start in the same second, one of them of a single job, leave a file each, and the
    one of the job says which it is.

    If it fails: the log of a run would be mixed with that of another, or replace it.
    """

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 27, 6, 0, 0)

    monkeypatch.setattr(file_run_log, "datetime", Clock)
    run_log = FileRunLog(tmp_path)

    for job in (None, None, "sales"):
        with run_log.execution("shop", job):
            logger.info("a run")

    files = logs(tmp_path)
    assert files.keys() == {
        "shop/2026-12-27_06-00-00.log", "shop/2026-12-27_06-00-00_2.log", "shop/2026-12-27_06-00-00_sales.log"
    }
    assert all(text.count("a run") == 1 for text in files.values())


def test_without_a_file_the_run_goes_on_and_is_seen_on_the_screen(tmp_path, screen):
    """
    Checks: when the log can't be opened (here, data/logs is a file), what is inside runs all the same, and what
    it logs goes to the screen after a warning.

    If it fails: a full disk, or a folder of another user, would leave the data of that day undelivered.
    """
    (tmp_path / "logs").write_text("", encoding="utf-8")

    with FileRunLog(tmp_path / "logs").execution("shop"):
        logger.info("sales: done")

    warning, done = screen.records
    assert warning.levelno == logging.WARNING and "shop" in warning.getMessage()
    assert done.getMessage() == "sales: done"
