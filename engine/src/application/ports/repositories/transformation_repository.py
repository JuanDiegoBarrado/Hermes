from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any


class TransformationRepository(ABC):
    """Where the transformation functions are stored.

    A function is identified by its name "<file>.<function>". It is read-only: the functions are
    written by the user, not by Hermes.
    """

    @abstractmethod
    def find(self, name: str) -> Callable[..., Any] | None:
        """The function with that name, or None if there isn't one."""

    @abstractmethod
    def find_all(self) -> dict[str, Callable[..., Any]]:
        """Every function available, by name."""
