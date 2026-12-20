import datetime as dt
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from garminconnect import Garmin, GarminConnectAuthenticationError, GarminConnectTooManyRequestsError

from application.ports.reader import Reader

logger = logging.getLogger(__name__)


class GarminReader(Reader):
    """Reads data from Garmin Connect and returns it as JSON: a list of objects.

    Options:
      dataset     activities | daily_summary
      date        today | yesterday | YYYY-MM-DD, the last day read (by default: yesterday)
      days        number of days that end in `date`, included (by default: 1)
      tokenstore  folder with the tokens of the Garmin session (by default: ~/.garminconnect; main.py
                  gives the one of the workspace)

    - activities: the activities of those days, as Garmin gives them.
    - daily_summary: an object per day with the answer of each endpoint:
      {"date", "summary", "sleep", "hrv", "training_readiness", "weigh_ins"}.
    """

    def __init__(
        self, dataset: str, date: str = "yesterday", days: int = 1, tokenstore: str = "~/.garminconnect"
    ) -> None:
        if dataset not in ("activities", "daily_summary"):
            raise ValueError(f"Garmin: dataset must be activities or daily_summary, not '{dataset}'")
        self._dataset = dataset
        self._date = date
        self._days = days
        self._tokenstore = tokenstore

    def read(self) -> bytes:
        end = _resolve_date(self._date)
        start = end - dt.timedelta(days=self._days - 1)
        api = Garmin()
        api.login(str(Path(self._tokenstore).expanduser()))
        if self._dataset == "activities":
            records = api.get_activities_by_date(start.isoformat(), end.isoformat()) or []
        else:
            records = [_daily_summary(api, start + dt.timedelta(days=i)) for i in range(self._days)]
        return json.dumps(records, ensure_ascii=False).encode("utf-8")


def _daily_summary(api: Garmin, day: dt.date) -> dict[str, Any]:
    d = day.isoformat()
    return {
        "date": d,
        "summary": api.get_user_summary(d),  # required: if it fails, the job fails
        "sleep": _optional(api.get_sleep_data, d),
        "hrv": _optional(api.get_hrv_data, d),
        "training_readiness": _optional(api.get_training_readiness, d),
        "weigh_ins": _optional(api.get_daily_weigh_ins, d),
    }


def _optional(method: Callable[[str], Any], day: str) -> Any:
    """Measures that not every day or device has: if they fail, they are None."""
    try:
        return method(day)
    except (GarminConnectAuthenticationError, GarminConnectTooManyRequestsError):
        raise
    except Exception as exc:
        logger.warning("Garmin: no %s for %s (%s)", method.__name__, day, exc)
        return None


def _resolve_date(spec: str) -> dt.date:
    value = str(spec).strip().lower()
    if value == "today":
        return dt.date.today()
    if value == "yesterday":
        return dt.date.today() - dt.timedelta(days=1)
    return dt.date.fromisoformat(value)
