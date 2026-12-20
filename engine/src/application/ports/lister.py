from abc import ABC, abstractmethod
from dataclasses import dataclass

from domain.location import Location


@dataclass(frozen=True)
class Item:
    """One of the things to read from the origin of a job: the exact location its Reader reads and its
    name, if it has one (that of a file, with its extension), which the logs and errors show."""

    location: Location
    name: str | None = None


class Lister(ABC):
    """Says what there is to read in the location of a job's origin, and marks what is already processed.

    Each implementation is built with that location. The job reads each Item with the Reader of its
    system, and calls done() as soon as its output is written.
    """

    @abstractmethod
    def items(self) -> list[Item]: ...

    @abstractmethod
    def done(self, item: Item) -> None: ...
