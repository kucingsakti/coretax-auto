import pytest

from src.actions.cek_nik_npwp import CekNikNpwpAction

NIK = "3201234567890123"
NPWP = "012345678901234"


def test_manual_valid_format_is_pending():
    assert CekNikNpwpAction.build_entry(NIK, NPWP)["status"] == "Pending"


def test_single_valid_id_is_pending():
    assert CekNikNpwpAction.build_entry(NIK, "")["status"] == "Pending"
    assert CekNikNpwpAction.build_entry("", NPWP)["status"] == "Pending"


def test_entry_has_nama_key():
    assert CekNikNpwpAction.build_entry(NIK, "")["nama"] == ""


def test_both_empty_returns_none():
    assert CekNikNpwpAction.build_entry("", "") is None
    assert CekNikNpwpAction.build_entry(None, float("nan")) is None


def test_any_invalid_id_is_invalid():
    assert CekNikNpwpAction.build_entry("123", NPWP)["status"] == "Invalid"
    assert CekNikNpwpAction.build_entry(NIK, "99")["status"] == "Invalid"
    assert CekNikNpwpAction.build_entry("123", "")["status"] == "Invalid"


def test_entry_uses_cleaned_digits():
    e = CekNikNpwpAction.build_entry(" 3201-2345-6789-0123 ", "")
    assert e["nik"] == NIK and e["npwp"] == ""


def test_export_without_nama_key():
    df = CekNikNpwpAction.to_export_frame([{"nik": "1", "npwp": "", "status": "Pending"}])
    assert list(df.columns) == ["nik", "npwp", "nama", "status"]
    assert df.loc[0, "nama"] == ""


def test_export_empty_rows_has_columns():
    assert list(CekNikNpwpAction.to_export_frame([]).columns) == ["nik", "npwp", "nama", "status"]
