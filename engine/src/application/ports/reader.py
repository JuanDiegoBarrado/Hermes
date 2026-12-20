from abc import ABC, abstractmethod


class Reader(ABC):
    """Reads bytes from a data system (a file system, HTTP, S3...).

    Each implementation is built with the options of its `Location` (a path, a URL...).
    """

    @abstractmethod
    def read(self) -> bytes: ...
