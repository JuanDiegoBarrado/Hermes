from contextlib import AbstractContextManager, nullcontext

from application.ports.run_log import RunLog


class ScreenRunLog(RunLog):
    """Leaves every run on the screen, where all that is logged already goes."""

    def execution(self, extraction: str, job: str | None = None) -> AbstractContextManager[None]:
        return nullcontext()
