from dataclasses import dataclass

from domain.destination import Destination
from domain.origin import Origin
from domain.transformation import Transformation


@dataclass(frozen=True)
class Job:
    """One flow of an extraction: read from an origin and write to a destination.

    `extraction` is the name of the one it belongs to. `before` is applied, in order, to the bytes read
    (before the parser) and `after` to the DataFrame (before the serializer). Its extraction skips a job
    with `enabled` False, but it can still be run by its name.
    """

    extraction: str
    name: str
    origin: Origin
    destination: Destination
    before: tuple[Transformation, ...] = ()
    after: tuple[Transformation, ...] = ()
    enabled: bool = True

    @property
    def id(self) -> str:
        """What tells it from every other job: two extractions can have one with the same name."""
        return f"{self.extraction}/{self.name}"
