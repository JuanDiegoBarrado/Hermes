import io

import pandas as pd

from application.ports.parser import Parser

SHEET_COLUMN = "sheet"


class XlsxParser(Parser):
    """Reads every sheet of an Excel (.xlsx), with the first row of each as its header, and puts them
    together in a DataFrame. The column `sheet` says which one each row comes from; the columns a sheet
    doesn't have are empty in its rows.

    Cells with a formula have the last value Excel saved.
    """

    def parse(self, content: bytes) -> pd.DataFrame:
        sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, engine="openpyxl")
        for name, sheet in sheets.items():
            if SHEET_COLUMN in sheet.columns:
                raise ValueError(f"The sheet '{name}' already has a column '{SHEET_COLUMN}'")
        return pd.concat(
            [sheet.assign(**{SHEET_COLUMN: name}) for name, sheet in sheets.items()], ignore_index=True
        )
