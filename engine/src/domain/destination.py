from dataclasses import dataclass

from domain.location import Location


@dataclass(frozen=True)
class Destination:
    """Where the data is written and in which format ("csv", "json", "yaml"...).

    With `skip_empty`, data without rows isn't written: nothing reaches the destination that run.
    """

    location: Location
    format: str
    skip_empty: bool = False
