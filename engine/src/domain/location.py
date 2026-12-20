from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Location:
    """Where the data is (or where it is written).

    `system` is the kind of system ("input", "http", "s3"...) and `options` what that system needs to
    find it (a path, a URL, a bucket and a key...).
    """

    system: str
    options: Mapping[str, Any] = field(default_factory=dict)
