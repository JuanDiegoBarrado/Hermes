from abc import ABC, abstractmethod
from datetime import datetime


class Notifier(ABC):
    """Tells someone that a job failed, through the channel of each implementation."""

    @abstractmethod
    def notify_failure(self, job: str, scheduled: datetime, error: str) -> None:
        """Tells that the job `job` failed in its run due at `scheduled`; `error` is the error as it is
        (with its traceback)."""
