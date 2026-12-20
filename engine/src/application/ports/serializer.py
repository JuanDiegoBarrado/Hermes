from abc import ABC, abstractmethod

import pandas as pd


class Serializer(ABC):
    """Turns a DataFrame into the bytes of a given format (csv, json, yaml...)."""

    @abstractmethod
    def serialize(self, data: pd.DataFrame) -> bytes: ...
