import logging
from pathlib import Path
from typing import Any

import yaml

from application.ports.repositories.extraction_repository import ExtractionRepository, InvalidExtractionError
from domain.extraction import Extraction
from domain.schedule import Schedule

logger = logging.getLogger(__name__)


class YamlExtractionRepository(ExtractionRepository):
    """Extractions kept as folders: one per extraction, `<directory>/<name>/`, with the YAML that defines it.

    The name of the extraction is that of the folder, and its jobs are the files of its jobs/ (see
    YamlJobRepository). What defines it is the only .yaml directly in the folder, whatever its name, though
    `<name>.yaml` is the usual one. Without any, the folder isn't an extraction; with several, it isn't valid.
    Format, where everything is optional, so an empty file is valid:

        schedule:                  # when it runs in server mode; without it, only when asked
          cron: "0 6 * * *"
          timezone: Europe/Madrid  # by default, the local time
        enabled: false             # by default, true; false: it only runs if it is asked for by its name
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._warned: set[str] = set()  # the folders already said not to be extractions

    def find(self, name: str) -> Extraction | None:
        path = self._definition(name)
        if path is None:
            return None
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            data = {} if data is None else data
            return Extraction(
                name=name,
                jobs=tuple(job.stem for job in sorted((path.parent / "jobs").glob("*.yaml"))),
                schedule=_schedule_from_dict(data.get("schedule")),
                enabled=_enabled_from_value(data.get("enabled", True)),
            )
        except yaml.YAMLError as exc:
            raise InvalidExtractionError(f"Not a valid extraction in {path}: {exc}") from exc
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
            raise InvalidExtractionError(f"Not a valid extraction in {path}: {exc!r}") from exc

    def find_names(self) -> list[str]:
        if not self._directory.is_dir():
            return []
        names = []
        for folder in sorted(path for path in self._directory.iterdir() if path.is_dir()):
            if any(folder.glob("*.yaml")):
                names.append(folder.name)
            elif folder.name not in self._warned:
                self._warned.add(folder.name)
                logger.warning("Ignoring the folder %s: it has no .yaml that defines the extraction", folder)
        return names

    def find_all(self) -> list[Extraction]:
        return [extraction for name in self.find_names() if (extraction := self.find(name)) is not None]

    def save(self, extraction: Extraction) -> None:
        data: dict[str, Any] = {}
        if extraction.schedule is not None:
            data["schedule"] = _schedule_to_dict(extraction.schedule)
        data["enabled"] = extraction.enabled
        path = self._definition(extraction.name)
        if path is None:
            path = self._directory / extraction.name / f"{extraction.name}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def _definition(self, name: str) -> Path | None:
        """The file that defines the extraction, or None if there isn't one."""
        folder = self._directory / name
        files = sorted(folder.glob("*.yaml"))
        if len(files) > 1:
            found = ", ".join(file.name for file in files)
            raise InvalidExtractionError(f"Not a valid extraction in {folder}: it has several .yaml ({found})")
        return files[0] if files else None


def _schedule_from_dict(data: dict[str, Any] | None) -> Schedule | None:
    if data is None:
        return None
    timezone = data.get("timezone")
    return Schedule(cron=str(data["cron"]), timezone=None if timezone is None else str(timezone))


def _schedule_to_dict(schedule: Schedule) -> dict[str, Any]:
    if schedule.timezone is None:
        return {"cron": schedule.cron}
    return {"cron": schedule.cron, "timezone": schedule.timezone}


def _enabled_from_value(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"'enabled' must be true or false, not {value!r}")
    return value
