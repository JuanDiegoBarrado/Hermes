from collections.abc import Callable

from application.ports.writer import Writer
from domain.location import Location


class WriterFactory:
    """Creates the Writer of `location.system`, configured with `location.options`.

    The dictionary {system: what builds its Writer} is given when the application starts.
    """

    def __init__(self, writers: dict[str, Callable[..., Writer]]) -> None:
        self._writers = writers

    def create(self, location: Location) -> Writer:
        return self._writers[location.system](**location.options)
