import openpyxl
import pytest
from datetime import datetime

from src.actions.offline_bulk_rename_pdf import (
    OfflineBulkRenamePDFAction,
    match_faktur_keys,
)
from src.models.enums import TaxType

KEYS = ["04002500012345678", "04002500012345679"]


def test_exact_match():
    assert match_faktur_keys("04002500012345678", KEYS) == ["04002500012345678"]


def test_leading_zero_match():
    assert match_faktur_keys("4002500012345678", KEYS) == ["04002500012345678"]


@pytest.mark.parametrize("seg", ["", "01", "copy", "0400250001234567890"])
def test_rejects_short_or_garbage(seg):
    assert match_faktur_keys(seg, KEYS) == []


def test_no_substring_match():
    assert match_faktur_keys("04002500012345670", KEYS) == []


def _make_xlsx(path, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "data"
    ws.append(["Referensi", "Nomor Faktur Pajak", "Tanggal Faktur Pajak", "Nama Pembeli"])
    for r in rows:
        ws.append(r)
    wb.save(path)


def _pdf(directory, faktur, name=None):
    p = directory / (
        name or f"OutputTaxInvoice-e742f3f6-1ad4-4b34-9ee5-5a489ffb42db-0805935582605000-{faktur}-0943019133647000.pdf"
    )
    p.write_bytes(b"%PDF-1.4 test")
    return p


def _action(tmp_path, xlsx):
    return OfflineBulkRenamePDFAction(TaxType.PAJAK_KELUARAN, str(xlsx), str(tmp_path))


def test_collision_suffix_does_not_stack(tmp_path):
    action = _action(tmp_path, tmp_path / "x.xlsx")
    results = []
    for i in range(3):
        src = tmp_path / f"src{i}.pdf"
        src.write_bytes(b"x")
        results.append(action._rename_file(src, "REF1", "2025-01-15", "Budi", "04002500012345678"))
    names = [p.name for p in results]
    base = "pk-REF1-2025-01-15-Budi-04002500012345678"
    assert names == [f"{base}.pdf", f"{base}_1.pdf", f"{base}_2.pdf"]
    assert all(p.exists() for p in results)


def test_date_cell_has_no_time_component(tmp_path):
    xlsx = tmp_path / "in.xlsx"
    _make_xlsx(xlsx, [["REF1", "04002500012345678", datetime(2025, 1, 15), "Budi"]])
    pdf = _pdf(tmp_path, "04002500012345678")
    action = _action(tmp_path, xlsx)
    assert action.execute()
    names = [p.name for p in tmp_path.glob("*.pdf")]
    assert len(names) == 1
    assert "2025-01-15" in names[0]
    assert "00_00_00" not in names[0]
    assert not pdf.exists()


def test_ambiguous_not_renamed(tmp_path):
    xlsx = tmp_path / "in.xlsx"
    _make_xlsx(
        xlsx,
        [
            ["R1", "04002500012345678", "2025-01-15", "A"],
            ["R2", "4002500012345678", "2025-01-16", "B"],
        ],
    )
    pdf = _pdf(tmp_path, "04002500012345678")
    action = _action(tmp_path, xlsx)
    assert action.execute()
    assert pdf.exists()
    assert [r["status"] for r in action.results] == ["Ambiguous"]
    assert action.renamed_count == 0


def test_success_message_uses_final_path(tmp_path):
    xlsx = tmp_path / "in.xlsx"
    _make_xlsx(xlsx, [["R1", "04002500012345678", "2025-01-15", "A"]])
    _pdf(tmp_path, "04002500012345678", "a-b-04002500012345678-c.pdf")
    _pdf(tmp_path, "04002500012345678", "d-e-04002500012345678-f.pdf")
    action = _action(tmp_path, xlsx)
    assert action.execute()
    msgs = [r["message"] for r in action.results if r["status"] == "Success"]
    assert any(m.endswith("_1.pdf") for m in msgs)
    for m in msgs:
        assert (tmp_path / m.replace("Renamed to: ", "")).exists()


def test_no_match_is_not_found(tmp_path):
    xlsx = tmp_path / "in.xlsx"
    _make_xlsx(xlsx, [["R1", "04002500012345678", "2025-01-15", "A"]])
    _pdf(tmp_path, "04002500099999999")
    action = _action(tmp_path, xlsx)
    assert action.execute()
    assert action.results[0]["status"] == "Not Found"
