import pandas as pd


def select_columns(data: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Keeps only those columns, in that order."""
    return data[columns]
