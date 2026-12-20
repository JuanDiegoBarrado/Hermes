"""Tests of the parsers and serializers: the formats Hermes reads and writes."""

import io
from datetime import datetime

import pandas as pd
import pytest

from infrastructure.adapters.parsers.csv_parser import CsvParser
from infrastructure.adapters.parsers.json_parser import JsonParser
from infrastructure.adapters.parsers.xlsx_parser import XlsxParser
from infrastructure.adapters.parsers.yaml_parser import YamlParser
from infrastructure.adapters.serializers.csv_serializer import CsvSerializer
from infrastructure.adapters.serializers.json_serializer import JsonSerializer
from infrastructure.adapters.serializers.yaml_serializer import YamlSerializer

ROWS = [{"id": 1, "name": "año"}, {"id": 2, "name": "b"}]


@pytest.mark.parametrize(
    "parser, content, rows",
    [
        pytest.param(CsvParser(), "id,name\n1,año\n2,b\n", ROWS, id="csv"),
        pytest.param(JsonParser(), '[{"id": 1, "name": "año"}, {"id": 2, "name": "b"}]', ROWS, id="json list"),
        pytest.param(JsonParser(), '{"id": 1, "name": "año"}', ROWS[:1], id="json object"),
        pytest.param(YamlParser(), "- {id: 1, name: año}\n- {id: 2, name: b}\n", ROWS, id="yaml"),
    ],
)
def test_parses_rows(parser, content, rows):
    """
    Checks: each format (the test id says which) is read as one row per record, in UTF-8. A single JSON
    object is one row.

    If it fails: the jobs that read that format would get other rows, or broken accents.
    """
    assert parser.parse(content.encode("utf-8")).to_dict(orient="records") == rows


def excel(**sheets: pd.DataFrame) -> bytes:
    content = io.BytesIO()
    with pd.ExcelWriter(content, engine="openpyxl") as writer:
        for name, sheet in sheets.items():
            sheet.to_excel(writer, sheet_name=name, index=False)
    return content.getvalue()


def test_parses_every_sheet_of_an_excel():
    """
    Checks: the rows of every sheet are read, with the sheet each comes from in `sheet`. Dates are dates,
    and a column that a sheet doesn't have is empty in its rows.

    If it fails: sheets would be lost, or a transform couldn't tell which one a row is from.
    """
    data = XlsxParser().parse(
        excel(one=pd.DataFrame({"day": [datetime(2026, 3, 1)], "a": [1]}), two=pd.DataFrame({"a": [2], "b": ["x"]}))
    )

    assert list(data["sheet"]) == ["one", "two"]
    assert list(data["a"]) == [1, 2]
    assert data["day"][0] == datetime(2026, 3, 1)
    assert pd.isna(data["b"][0]) and data["b"][1] == "x"


def test_an_excel_with_its_own_sheet_column_fails():
    """
    Checks: an Excel that already has a column named `sheet` fails with a ValueError.

    If it fails: a column of the user would be replaced by the name of the sheet without a word.
    """
    with pytest.raises(ValueError):
        XlsxParser().parse(excel(one=pd.DataFrame({"sheet": [1]})))


@pytest.mark.parametrize(
    "serializer, expected",
    [
        pytest.param(CsvSerializer(), "id,name\n1,año\n2,\n", id="csv"),
        pytest.param(JsonSerializer(), '[{"id":1,"name":"año"},{"id":2,"name":null}]', id="json"),
        pytest.param(YamlSerializer(), "- id: 1\n  name: año\n- id: 2\n  name: null\n", id="yaml"),
    ],
)
def test_serializes_rows(serializer, expected):
    """
    Checks: each format (the test id says which) is written in UTF-8, without the index, with \\n line ends
    on any system and an empty value as that format says it.

    If it fails: whoever receives the file would find an extra column, broken accents or "nan" as a value.
    """
    data = pd.DataFrame({"id": [1, 2], "name": ["año", None]})

    assert serializer.serialize(data).decode("utf-8") == expected
