import importlib.util
import inspect
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

from application.ports.repositories.transformation_repository import TransformationRepository


class PythonTransformationRepository(TransformationRepository):
    """Transformation functions in Python files: `<directory>/<extraction>/transforms/<file>.py`.

    "simpsons.select_columns" is the function `select_columns` of the simpsons.py of that extraction. The
    functions that start with "_" are helpers, not transformations.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def find(self, extraction: str, name: str) -> Callable[..., Any] | None:
        file_name, _, function_name = name.rpartition(".")
        path = self._folder(extraction) / f"{file_name}.py"
        if not file_name or not path.is_file():
            return None
        return _functions(_import(path)).get(function_name)

    def find_all(self, extraction: str) -> dict[str, Callable[..., Any]]:
        return {
            f"{path.stem}.{function_name}": function
            for path in sorted(self._folder(extraction).glob("*.py"))
            for function_name, function in _functions(_import(path)).items()
        }

    def _folder(self, extraction: str) -> Path:
        return self._directory / extraction / "transforms"


def _import(path: Path) -> ModuleType:
    # A name of its own, so a file of the user (e.g. json.py) doesn't clash with other modules.
    spec = importlib.util.spec_from_file_location(f"hermes_transforms.{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _functions(module: ModuleType) -> dict[str, Callable[..., Any]]:
    """The public functions defined in the module itself (not the imported ones)."""
    return {
        name: function
        for name, function in inspect.getmembers(module, inspect.isfunction)
        if not name.startswith("_") and function.__module__ == module.__name__
    }
