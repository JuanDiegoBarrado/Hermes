from abc import ABC, abstractmethod

from domain.extraction import Extraction


class InvalidExtractionError(ValueError):
    """A stored extraction that can't be read."""


class ExtractionRepository(ABC):
    """Where the extractions are stored. An extraction is identified by its name."""

    @abstractmethod
    def find(self, name: str) -> Extraction | None:
        """The extraction with that name, or None if there isn't one. Raises InvalidExtractionError if it
        can't be read. Its jobs aren't read, so an invalid one doesn't matter here."""

    @abstractmethod
    def find_names(self) -> list[str]:
        """The names of every stored extraction, without reading them (even if one isn't valid)."""

    @abstractmethod
    def find_all(self) -> list[Extraction]:
        """Every stored extraction."""

    @abstractmethod
    def save(self, extraction: Extraction) -> None:
        """Creates the extraction, or replaces the one with that name. Its jobs are saved apart, in the
        JobRepository."""
