from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter


@dataclass(frozen=True)
class Schedule:
    """When an extraction runs in server mode.

    `cron` is a cron expression of 5 fields (minute hour day-of-month month day-of-week), e.g.
    "0 6 * * *" = every day at 06:00. `timezone` is the IANA time zone it is read in (e.g.
    "Europe/Madrid"); without it, the local time of the system.
    """

    cron: str
    timezone: str | None = None

    def __post_init__(self) -> None:
        if not croniter.is_valid(self.cron):
            raise ValueError(f"Not a valid cron expression: '{self.cron}'")
        if self.timezone is not None:
            ZoneInfo(self.timezone)  # raises if the zone doesn't exist

    def next_run(self, after: datetime) -> datetime:
        """The first run strictly after `after`, with its time zone."""
        if self.timezone is not None:
            return croniter(self.cron, after.astimezone(ZoneInfo(self.timezone))).get_next(datetime)
        # Local time: worked out as clock time and localized afterwards, to follow daylight saving time.
        local = after.astimezone().replace(tzinfo=None)
        return croniter(self.cron, local).get_next(datetime).astimezone()
