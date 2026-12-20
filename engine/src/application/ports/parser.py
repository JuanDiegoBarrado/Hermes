from abc import ABC, abstractmethod

import pandas as pd


class Parser(ABC):
    """Turns the bytes read, in a given format (csv, json, yaml...), into a DataFrame."""

    @abstractmethod
    def parse(self, content: bytes) -> pd.DataFrame: ...
