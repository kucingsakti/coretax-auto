from src.actions.cek_nik_npwp import CekNikNpwpAction


def test_nik_not_truncated():
    assert CekNikNpwpAction.clean_nik_data("32012345678901234") == "32012345678901234"


def test_nik_short_string_not_padded():
    assert CekNikNpwpAction.clean_nik_data("1234567890") == "1234567890"


def test_nik_numeric_lost_zero_padded():
    assert CekNikNpwpAction.clean_nik_data(123456789012345) == "0123456789012345"


def test_nik_float_lost_zero_padded():
    assert CekNikNpwpAction.clean_nik_data(123456789012345.0) == "0123456789012345"


def test_nik_separators_removed():
    assert CekNikNpwpAction.clean_nik_data("3201-2345 6789.0123") == "3201234567890123"


def test_npwp_numeric_14_padded():
    assert CekNikNpwpAction.clean_npwp_data(12345678901234) == "012345678901234"


def test_npwp_string_14_not_padded():
    assert CekNikNpwpAction.clean_npwp_data("12345678901234") == "12345678901234"


def test_npwp_not_truncated():
    assert CekNikNpwpAction.clean_npwp_data("12345678901234567") == "12345678901234567"


def test_invalid_after_clean_fails_validation():
    cleaned = CekNikNpwpAction.clean_nik_data("1234567890")
    assert CekNikNpwpAction.validate_nik(cleaned) is False


def test_empty_inputs_return_empty():
    for raw in (None, "", "  ", float("nan")):
        assert CekNikNpwpAction.clean_nik_data(raw) == ""
        assert CekNikNpwpAction.clean_npwp_data(raw) == ""


def test_bool_not_treated_as_number():
    assert CekNikNpwpAction.clean_nik_data(True) == ""


def test_nik_string_float_suffix_keeps_precision():
    assert CekNikNpwpAction.clean_nik_data("9201234567890123.0") == "9201234567890123"


def _run_execute(monkeypatch, fake_driver, rows):
    import time
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    action = CekNikNpwpAction(None, fake_driver, rows, use_api=False)
    calls = []

    def fake_validate(id_number, previous_name):
        calls.append(id_number)
        return "Valid", "NAMA"

    monkeypatch.setattr(action, "validate_id_on_website", fake_validate)
    monkeypatch.setattr(action, "_clear_all_fields", lambda: True)
    assert action.execute() is True
    return calls


def test_execute_uses_valid_npwp_when_nik_malformed(monkeypatch, fake_driver):
    rows = [{"nik": "12345", "npwp": "123456789012345", "status": "Pending", "nama": ""}]
    calls = _run_execute(monkeypatch, fake_driver, rows)
    assert calls == ["123456789012345"]
    assert rows[0]["status"] == "Valid"


def test_execute_skips_website_for_malformed_only(monkeypatch, fake_driver):
    rows = [{"nik": "12345", "npwp": "", "status": "Pending", "nama": ""}]
    calls = _run_execute(monkeypatch, fake_driver, rows)
    assert calls == []
    assert rows[0]["status"] == "Invalid"
    assert rows[0]["validation_result"] == "Invalid"
