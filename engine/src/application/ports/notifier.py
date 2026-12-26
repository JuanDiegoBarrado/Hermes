from abc import ABC, abstractmethod
from datetime import datetime


class Notifier(ABC):
    """Tells someone that an extraction failed, through the channel of each implementation."""

    @abstractmethod
    def notify_failure(self, extraction: str, error: str, scheduled: datetime | None = None) -> None:
        """Tells that `extraction` failed. `error` says which of its jobs did, with the error of each as it is
        (with its traceback). `scheduled` is when that run was due; None if it isn't known, as with an
        extraction that can't be read."""
