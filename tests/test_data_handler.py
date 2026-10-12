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
