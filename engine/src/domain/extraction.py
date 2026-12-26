from dataclasses import dataclass

from domain.schedule import Schedule


@dataclass(frozen=True)
class Extraction:
    """A group of jobs that are launched together. The jobs are independent: they have no order, and none can
    count on another having run.

    `jobs` are their names, not the jobs themselves, so one that can't be read doesn't stop the others.
    `schedule` is when it runs in server mode; without it, it only runs when asked. An extraction with
    `enabled` False only runs if it is asked for by its name.
    """

    name: str
    jobs: tuple[str, ...]
    schedule: Schedule | None = None
    enabled: bool = True
