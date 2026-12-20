from dataclasses import dataclass

from domain.location import Location


@dataclass(frozen=True)
class Origin:
    """Where the data is read from and the format it comes in ("csv", "json", "yaml"...)."""

    location: Location
    format: str
