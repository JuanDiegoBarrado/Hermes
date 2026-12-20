from dataclasses import dataclass

from domain.location import Location


@dataclass(frozen=True)
class Destination:
    """Where the data is written and in which format ("csv", "json", "yaml"...)."""

    location: Location
    format: str
