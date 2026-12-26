from abc import ABC, abstractmethod
from contextlib import AbstractContextManager


class RunLog(ABC):
    """Where what happens in each run is written."""

    @abstractmethod
    def execution(self, extraction: str, job: str | None = None) -> AbstractContextManager[None]:
        """What is logged inside the `with` goes to the log of this run of `extraction`, or only of its `job` if
        that is all that runs. Not being able to write it doesn't stop the run."""
