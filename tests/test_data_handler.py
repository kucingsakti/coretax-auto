import pandas as pd
import pytest
from openpyxl import Workbook

from src.utils.data_handler import DataHandler

NPWP = "NPWP Pembeli / Identitas lainnya"
FAKTUR = "Nomor Faktur Pajak"


def _make_xlsx(path, rows):
    wb = Workbook()
    ws = wb.active
    ws.append([NPWP, FAKTUR, "Nama"])
    for r in rows:
        ws.append(r)
    wb.save(path)


@pytest.fixture
def handler(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    h = DataHandler()
    h.data_dir = tmp_path / "data"
    h.xlsx_dir = h.data_dir / "xlsx"
    h.json_dir = h.data_dir / "json"
    h.pdf_dir = h.data_dir / "pdf"
    for d in (h.xlsx_dir, h.json_dir, h.pdf_dir):
        d.mkdir(parents=True, exist_ok=True)
    return h


def test_merge_preserves_identifiers(handler, tmp_path):
    a = tmp_path / "a.xlsx"
    b = tmp_path / "b.xlsx"
    _make_xlsx(a, [["0012345678901234", "04002500012345678", "PT A"]])
    _make_xlsx(b, [[None, None, "PT B"], ["0012345678901235", "04002500012345679", "PT C"]])
    out = handler.merge_xlsx_files([str(a), str(b)], "m.xlsx")
    df = pd.read_excel(out, dtype=str, keep_default_na=False)
    assert "'0012345678901234" in df[NPWP].tolist()
    assert "'0012345678901235" in df[NPWP].tolist()
    assert "'04002500012345678" in df[FAKTUR].tolist()
    assert "'04002500012345679" in df[FAKTUR].tolist()
    assert "" in df[NPWP].tolist()


def test_merge_trims_string_columns(handler, tmp_path):
    a = tmp_path / "a.xlsx"
    _make_xlsx(a, [["1", "2", "  PT A  "]])
    out = handler.merge_xlsx_files([str(a)], "m.xlsx")
    df = pd.read_excel(out, dtype=str, keep_default_na=False)
    assert df["Nama"].tolist() == ["PT A"]


# --- save_xlsx_sheets: typed multi-sheet XLSX ------------------------------------

from datetime import date, datetime

from openpyxl import load_workbook

COLUMNS = [("npwp", "NPWP"), ("tgl", "Tanggal"), ("dpp", "DPP"), ("n", "N")]


@pytest.fixture
def sheet_handler(tmp_path):
    h = DataHandler()
    h.xlsx_dir = tmp_path
    return h


def test_save_xlsx_sheets_keeps_types(sheet_handler, tmp_path):
    rows = [{"npwp": "0012345678901000", "tgl": date(2026, 12, 10), "dpp": 1000000.5, "n": 3}]
    path = sheet_handler.save_xlsx_sheets(
        {"Faktur": (COLUMNS, rows), "Barang": ([("nama", "Nama")], [{"nama": "SABUN"}])}, "x.xlsx"
    )

    assert path == str(tmp_path / "x.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Faktur", "Barang"]
    ws = wb["Faktur"]
    assert [c.value for c in ws[1]] == ["NPWP", "Tanggal", "DPP", "N"]
    npwp, tgl, dpp, n = ws[2]
    assert npwp.value == "0012345678901000"
    assert tgl.value == datetime(2026, 12, 10) and tgl.number_format == "dd-mm-yyyy"
    assert dpp.value == 1000000.5
    assert n.value == 3
    assert ws.freeze_panes == "A2"
    assert ws["A1"].font.bold


def test_save_xlsx_sheets_writes_empty_sheet_with_headers(sheet_handler):
    path = sheet_handler.save_xlsx_sheets({"Barang": (COLUMNS, [])}, "empty.xlsx")

    ws = load_workbook(path)["Barang"]
    assert ws.max_row == 1
    assert [c.value for c in ws[1]] == ["NPWP", "Tanggal", "DPP", "N"]


def test_save_xlsx_sheets_text_is_never_a_formula(sheet_handler):
    path = sheet_handler.save_xlsx_sheets({"S": ([("t", "T")], [{"t": "=SUM(A1)"}, {"t": "+62"}])}, "f.xlsx")

    ws = load_workbook(path)["S"]
    assert ws["A2"].value == "=SUM(A1)" and ws["A2"].data_type == "s"
    assert ws["A3"].value == "+62" and ws["A3"].data_type == "s"


def test_save_xlsx_sheets_strips_control_characters(sheet_handler):
    path = sheet_handler.save_xlsx_sheets({"S": ([("t", "T")], [{"t": "PT\x0bCONTOH\x1f"}])}, "c.xlsx")

    assert load_workbook(path)["S"]["A2"].value == "PTCONTOH"


def test_save_xlsx_sheets_none_is_empty(sheet_handler):
    path = sheet_handler.save_xlsx_sheets({"S": (COLUMNS, [{"npwp": None, "tgl": None, "dpp": None, "n": 0}])}, "n.xlsx")

    ws = load_workbook(path)["S"]
    assert [c.value for c in ws[2]] == [None, None, None, 0]


def test_save_xlsx_sheets_writes_other_values_as_text(sheet_handler):
    path = sheet_handler.save_xlsx_sheets({"S": ([("t", "T")], [{"t": {"a": 1}}, {"t": [1, 2]}])}, "o.xlsx")

    ws = load_workbook(path)["S"]
    assert (ws["A2"].value, ws["A3"].value) == ("{'a': 1}", "[1, 2]")


def test_save_xlsx_sheets_writes_datetime_with_time(sheet_handler):
    rows = [{"tgl": date(2026, 12, 10), "n": datetime(2026, 11, 3, 10, 22, 11)}]
    path = sheet_handler.save_xlsx_sheets({"Faktur": (COLUMNS, rows)}, "dt.xlsx")

    ws = load_workbook(path)["Faktur"]
    tgl, stamp = ws["B2"], ws["D2"]
    assert tgl.value == datetime(2026, 12, 10) and tgl.number_format == "dd-mm-yyyy"
    assert stamp.value == datetime(2026, 11, 3, 10, 22, 11)
    assert stamp.number_format == "dd-mm-yyyy hh:mm:ss"
