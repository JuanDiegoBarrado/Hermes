from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any


class TransformationRepository(ABC):
    """Where the transformation functions are stored.

    A function is identified by its extraction and its name "<file>.<function>": each extraction only sees
    its own. It is read-only: the functions are written by the user, not by Hermes.
    """

    @abstractmethod
    def find(self, extraction: str, name: str) -> Callable[..., Any] | None:
        """That function, or None if there isn't one."""

    @abstractmethod
    def find_all(self, extraction: str) -> dict[str, Callable[..., Any]]:
        """Every function an extraction has, by name."""
