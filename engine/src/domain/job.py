from dataclasses import dataclass

from domain.destination import Destination
from domain.origin import Origin
from domain.schedule import Schedule
from domain.transformation import Transformation


@dataclass(frozen=True)
class Job:
    """An extraction: read from an origin and write to a destination.

    `before` is applied, in order, to the bytes read (before the parser) and `after` to the
    DataFrame (before the serializer). `schedule` is when it runs in server mode; without it, the
    job only runs when asked. A job with `enabled` False isn't served in server mode (unless it is
    asked for by its name), but it can be run by hand.
    """

    name: str
    origin: Origin
    destination: Destination
    before: tuple[Transformation, ...] = ()
    after: tuple[Transformation, ...] = ()
    schedule: Schedule | None = None
    enabled: bool = True
