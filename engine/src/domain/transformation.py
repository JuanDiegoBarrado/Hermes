from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Transformation:
    """A reference to a transformation that a job applies.

    `name` follows the convention "<file>.<function>" (e.g. "simpsons.select_columns") and `options`
    are the arguments that function is called with.
    """

    name: str
    options: Mapping[str, Any] = field(default_factory=dict)
