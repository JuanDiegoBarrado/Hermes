from abc import ABC, abstractmethod

from domain.job import Job


class InvalidJobError(ValueError):
    """A stored job that can't be read. `enabled` says whether it is enabled: True if it is or if there
    is no way to know."""

    def __init__(self, message: str, enabled: bool = True) -> None:
        super().__init__(message)
        self.enabled = enabled


class JobRepository(ABC):
    """Where the jobs are stored. A job is identified by its name."""

    @abstractmethod
    def find(self, name: str) -> Job | None:
        """The job with that name, or None if there isn't one. Raises InvalidJobError if it can't be read."""

    @abstractmethod
    def find_names(self) -> list[str]:
        """The names of every stored job, without reading them (even if one isn't valid)."""

    @abstractmethod
    def find_all(self) -> list[Job]:
        """Every stored job."""

    @abstractmethod
    def save(self, job: Job) -> None:
        """Creates the job, or replaces the one with that name."""

    @abstractmethod
    def delete(self, name: str) -> None:
        """Deletes the job with that name. If there isn't one, it does nothing."""
