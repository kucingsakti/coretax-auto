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
    assert list(df.columns) == ["nik", "npwp", "nama", "status_wp", "status"]
    assert df.loc[0, "nama"] == ""


def test_export_empty_rows_has_columns():
    assert list(CekNikNpwpAction.to_export_frame([]).columns) == ["nik", "npwp", "nama", "status_wp", "status"]


def test_entry_has_empty_status_wp():
    assert CekNikNpwpAction.build_entry(NIK, "")["status_wp"] == ""


def test_export_has_status_wp_column():
    df = CekNikNpwpAction.to_export_frame([{"nik": NIK, "status": "Valid", "status_wp": "ACTIVE"}])
    assert list(df.columns) == ["nik", "npwp", "nama", "status_wp", "status"]
    assert df.iloc[0]["status_wp"] == "ACTIVE" and df.iloc[0]["npwp"] == ""


def test_use_api_defaults_true():
    # same pattern as test_keep_session_alive_defaults_to_true
    from src.core.config import Config
    c = Config()
    c._load_defaults()
    assert c.get("validation.use_api") is True
