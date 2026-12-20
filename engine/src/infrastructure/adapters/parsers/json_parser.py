import json

import pandas as pd

from application.ports.parser import Parser


class JsonParser(Parser):
    """Expects a list of objects `[{"id": 1, ...}, ...]` or a single object, which is one row."""

    def parse(self, content: bytes) -> pd.DataFrame:
        records = json.loads(content)
        return pd.DataFrame([records] if isinstance(records, dict) else records)
