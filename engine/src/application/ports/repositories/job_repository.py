from abc import ABC, abstractmethod

from domain.job import Job


class InvalidJobError(ValueError):
    """A stored job that can't be read. `enabled` says whether it is enabled: True if it is or if there
    is no way to know."""

    def __init__(self, message: str, enabled: bool = True) -> None:
        super().__init__(message)
        self.enabled = enabled


class JobRepository(ABC):
    """Where the jobs are stored. A job is identified by its extraction and its name."""

    @abstractmethod
    def find(self, extraction: str, name: str) -> Job | None:
        """That job, or None if there isn't one. Raises InvalidJobError if it can't be read."""

    @abstractmethod
    def find_names(self, extraction: str) -> list[str]:
        """The names of the jobs of an extraction, without reading them (even if one isn't valid)."""

    @abstractmethod
    def find_all(self) -> list[Job]:
        """Every stored job, of every extraction."""

    @abstractmethod
    def save(self, job: Job) -> None:
        """Creates the job, or replaces the one with that name in its extraction."""

    @abstractmethod
    def delete(self, extraction: str, name: str) -> None:
        """Deletes that job. If there isn't one, it does nothing."""
