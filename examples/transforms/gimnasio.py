from datetime import datetime

import pandas as pd

SHEET_PREFIX = "series_"
# Column of the Excel -> column of the CSV, in the order of the CSV
COLUMNS = {
    "fecha": "fecha",
    "num": "num",
    "ejercicio": "ejercicio",
    "peso": "peso",
    "reps": "reps",
    "RIR": "rir",
    "RPE": "rpe",
}
VALID = "Valido"


def series(data: pd.DataFrame) -> pd.DataFrame:
    """The series of the gym's Excel (parser xlsx): the rows with Validez "Valido" of the sheets
    "series_<name>", with the columns fecha, num, ejercicio, peso, reps, rir and rpe.

    The other sheets are ignored. It fails if there is no series_ sheet with rows, if one lacks any of its
    columns (or has it empty), or if a valid series has a date that isn't one. The other values go as they
    are, empty ones and placeholders ("-"...) included: whoever takes the CSV decides what to do with them.
    """
    rows = data[data["sheet"].astype(str).str.startswith(SHEET_PREFIX)]
    required = ["Validez", *COLUMNS]
    rows = rows.dropna(how="all", subset=[c for c in required if c in rows.columns])
    if rows.empty:
        raise ValueError(f"The Excel has no sheet {SHEET_PREFIX}<name> with rows")

    for sheet, sheet_rows in rows.groupby("sheet", sort=False):
        missing = [c for c in required if c not in sheet_rows.columns or sheet_rows[c].isna().all()]
        if missing:
            raise ValueError(f"The sheet '{sheet}' lacks the columns {missing} (or has them empty)")

    valid = rows[rows["Validez"] == VALID]
    not_dates = valid[~valid["fecha"].map(lambda value: isinstance(value, datetime))]
    if not not_dates.empty:
        first = not_dates.iloc[0]
        raise ValueError(
            f"The sheet '{first['sheet']}' has valid series with a date that isn't one: {first['fecha']!r}"
        )

    result = valid[list(COLUMNS)].rename(columns=COLUMNS)
    result["fecha"] = result["fecha"].map(lambda value: value.strftime("%Y-%m-%d"))
    result["num"] = result["num"].astype("Int64")
    return result.reset_index(drop=True)
