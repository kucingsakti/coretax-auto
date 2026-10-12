import datetime

import pandas as pd
import pytest
from openpyxl import Workbook

from src.utils.excel_io import cell_to_text, read_excel_text


@pytest.mark.parametrize("raw,expected", [
    (None, ""),
    (float("nan"), ""),
    (pd.NA, ""),
    (12345.0, "12345"),
    (12.5, "12.5"),
    ("  0012 ", "0012"),
    (pd.Timestamp("2025-01-15"), "2025-01-15"),
    (datetime.datetime(2025, 1, 15, 8, 30), "2025-01-15"),
    ("2025-01-15 00:00:00", "2025-01-15"),
])
def test_cell_to_text(raw, expected):
    assert cell_to_text(raw) == expected


def test_read_excel_text_keeps_leading_zeros_and_blanks(tmp_path):
    p = tmp_path / "a.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["npwp", "ref"])
    ws.append(["0012345678901234", "A1"])
    ws.append([None, "A2"])
    ws.append(["0000000000000001", datetime.datetime(2025, 1, 15)])
    wb.save(p)
    df = read_excel_text(p)
    assert df["npwp"].tolist() == ["0012345678901234", "", "0000000000000001"]
    assert cell_to_text(df["ref"].tolist()[2]) == "2025-01-15"
