import os
import re
from pathlib import Path
from typing import Any

import yaml

from application.ports.repositories.job_repository import InvalidJobError, JobRepository
from domain.destination import Destination
from domain.job import Job
from domain.location import Location
from domain.origin import Origin
from domain.schedule import Schedule
from domain.transformation import Transformation

_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class YamlJobRepository(JobRepository):
    """Jobs kept as YAML files: one per job, `<directory>/<name>.yaml`.

    The name of the job is that of the file. Format:

        origin:
          location:
            system: http         # the other keys of location are its options
            url: https://...
          format: json
        transforms:              # optional; so are before and after
          before:                # on the bytes read, before the parser
            - name: simpsons.extract_results
          after:                 # on the DataFrame, before the serializer
            - name: simpsons.select_columns
              options:           # arguments of the function (optional)
                columns: [name, age]
        destination:
          location:
            system: output
            path: ventas.csv     # can have {name} and {timestamp} (see RunJobService)
          format: csv
          skip_empty: true       # optional (by default, false); true: data without rows isn't written
        schedule:                # optional; when it runs in server mode
          cron: "0 6 * * *"
          timezone: Europe/Madrid  # optional; by default, the local time
        enabled: false           # optional (by default, true); false: the server mode doesn't serve it

    In any text of the YAML, `${NAME}` is replaced when the job is read by that environment variable
    (e.g. of the .env), so the credentials aren't in the file of the job. If the variable isn't defined,
    the job isn't valid. As they are replaced when reading, `save` writes the values already replaced:
    saving a job that was read would leave its secrets in the YAML.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def find(self, name: str) -> Job | None:
        path = self._path(name)
        if not path.is_file():
            return None
        return self._read(path)

    def find_names(self) -> list[str]:
        if not self._directory.is_dir():
            return []
        return [path.stem for path in sorted(self._directory.glob("*.yaml"))]

    def find_all(self) -> list[Job]:
        return [self._read(self._path(name)) for name in self.find_names()]

    def save(self, job: Job) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {"origin": _endpoint_to_dict(job.origin)}
        transforms = _transforms_to_dict(job)
        if transforms:
            data["transforms"] = transforms
        data["destination"] = _endpoint_to_dict(job.destination)
        if job.schedule is not None:
            data["schedule"] = _schedule_to_dict(job.schedule)
        if not job.enabled:
            data["enabled"] = False
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
        self._path(job.name).write_text(text, encoding="utf-8")

    def delete(self, name: str) -> None:
        self._path(name).unlink(missing_ok=True)

    def _path(self, name: str) -> Path:
        return self._directory / f"{name}.yaml"

    def _read(self, path: Path) -> Job:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise InvalidJobError(f"Not a valid job in {path}: {exc}") from exc
        # Looked at before validating the rest, to know if it is disabled even if it isn't valid
        enabled = data.get("enabled", True) if isinstance(data, dict) else True
        try:
            data = _expand_variables(data)
            transforms = data.get("transforms") or {}
            return Job(
                name=path.stem,
                origin=Origin(*_endpoint_from_dict(data["origin"])),
                destination=Destination(
                    *_endpoint_from_dict(data["destination"]),
                    skip_empty=_boolean("skip_empty", data["destination"].get("skip_empty", False)),
                ),
                before=_transformations_from_list(transforms.get("before") or []),
                after=_transformations_from_list(transforms.get("after") or []),
                schedule=_schedule_from_dict(data.get("schedule")),
                enabled=_enabled_from_value(enabled),
            )
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise InvalidJobError(f"Not a valid job in {path}: {exc!r}", enabled=enabled is not False) from exc


def _expand_variables(value: Any) -> Any:
    """`value` with every `${NAME}` of its texts replaced by that environment variable."""
    if isinstance(value, str):
        return _VARIABLE.sub(_variable_value, value)
    if isinstance(value, dict):
        return {key: _expand_variables(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand_variables(item) for item in value]
    return value


def _variable_value(match: re.Match[str]) -> str:
    name = match.group(1)
    value = os.environ.get(name)
    if value is None:
        raise ValueError(f"The environment variable '{name}' isn't defined")
    return value


def _endpoint_from_dict(data: dict[str, Any]) -> tuple[Location, str]:
    options = dict(data["location"])
    system = str(options.pop("system"))
    return Location(system=system, options=options), str(data["format"])


def _endpoint_to_dict(endpoint: Origin | Destination) -> dict[str, Any]:
    location = {"system": endpoint.location.system, **endpoint.location.options}
    data: dict[str, Any] = {"location": location, "format": endpoint.format}
    if isinstance(endpoint, Destination) and endpoint.skip_empty:
        data["skip_empty"] = True
    return data


def _transformations_from_list(data: list[dict[str, Any]]) -> tuple[Transformation, ...]:
    return tuple(
        Transformation(name=str(item["name"]), options=dict(item.get("options") or {})) for item in data
    )


def _schedule_from_dict(data: dict[str, Any] | None) -> Schedule | None:
    if data is None:
        return None
    timezone = data.get("timezone")
    return Schedule(cron=str(data["cron"]), timezone=None if timezone is None else str(timezone))


def _enabled_from_value(value: Any) -> bool:
    return _boolean("enabled", value)


def _boolean(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"'{key}' must be true or false, not {value!r}")
    return value


def _schedule_to_dict(schedule: Schedule) -> dict[str, Any]:
    if schedule.timezone is None:
        return {"cron": schedule.cron}
    return {"cron": schedule.cron, "timezone": schedule.timezone}


def _transforms_to_dict(job: Job) -> dict[str, Any]:
    transforms = {}
    for stage, transformations in (("before", job.before), ("after", job.after)):
        if transformations:
            transforms[stage] = [
                {"name": t.name, **({"options": dict(t.options)} if t.options else {})}
                for t in transformations
            ]
    return transforms
