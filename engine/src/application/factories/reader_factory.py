from collections.abc import Callable

from application.ports.reader import Reader
from domain.location import Location


class ReaderFactory:
    """Creates the Reader of `location.system`, configured with `location.options`.

    The dictionary {system: what builds its Reader} is given when the application starts.
    """

    def __init__(self, readers: dict[str, Callable[..., Reader]]) -> None:
        self._readers = readers

    def create(self, location: Location) -> Reader:
        return self._readers[location.system](**location.options)
