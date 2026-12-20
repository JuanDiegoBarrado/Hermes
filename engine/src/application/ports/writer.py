from abc import ABC, abstractmethod


class Writer(ABC):
    """Writes bytes to a data system (a file system, HTTP, S3...).

    Each implementation is built with the options of its `Location` (a path, a URL...).
    """

    @abstractmethod
    def write(self, content: bytes) -> None: ...
