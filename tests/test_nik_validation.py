"""Tests for online NIK/NPWP validation (NIK-1, NIK-3, NIK-4, NIK-5, GUI-7 retry)."""
import time
from unittest.mock import MagicMock

import pytest
from selenium.common.exceptions import NoSuchElementException

from src.actions.cek_nik_npwp import CekNikNpwpAction, NameFieldStable


class FakeClock:
    """Deterministic clock; advanced explicitly by the fake driver."""

    def __init__(self, step=0.15):
        self.step = step
        self.ticks = 0

    def advance(self):
        self.ticks += 1

    def __call__(self):
        return self.ticks * self.step


def fake_driver_with_name_sequence(values, clock, readonly=None):
    """Driver whose Name field returns the next value of `values` on every lookup.

    Every lookup advances `clock` by one step, i.e. one poll per condition call.
    """
    seq = iter(values)
    driver = MagicMock()

    def find_element(*_locator):
        clock.advance()
        value = next(seq)
        element = MagicMock()
        element.get_attribute.side_effect = lambda name: {
            "value": value,
            "readonly": readonly,
            "class": "",
        }.get(name)
        return element

    driver.find_element.side_effect = find_element
    return driver


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda *_: None)


def action_for(rows, driver=None):
    action = CekNikNpwpAction(None, driver or MagicMock(), rows, use_api=False)
    action.progress_messages = []
    action.set_progress_callback(lambda msg, pct: action.progress_messages.append(msg))
    return action


# --- NameFieldStable -------------------------------------------------------

def test_same_name_twice_is_detected():  # NIK-1
    clock = FakeClock(); drv = fake_driver_with_name_sequence(["", "BUDI", "BUDI", "BUDI"], clock)
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    results = [cond(drv) for _ in range(4)]   # clock maju 0.15 per panggilan
    assert results[-1] == "BUDI"


def test_stability_with_fast_polling():  # NIK-3: poll 0.1s tetap sukses
    clock = FakeClock(step=0.1)
    drv = fake_driver_with_name_sequence(["", "BUDI", "BUDI", "BUDI", "BUDI", "BUDI", "BUDI"], clock)
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    results = [cond(drv) for _ in range(7)]
    assert any(r == "BUDI" for r in results)


def test_changing_value_is_not_stable():  # "B"→"BU"→"BUDI" tidak boleh mengembalikan "B"/"BU"
    clock = FakeClock(step=0.15)
    drv = fake_driver_with_name_sequence(["B", "B", "BU", "BU", "BUDI", "BUDI", "BUDI"], clock)
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    results = [cond(drv) for _ in range(7)]
    assert "B" not in results and "BU" not in results
    assert results[-1] == "BUDI"


def test_empty_value_never_returned():
    clock = FakeClock(step=0.5)
    drv = fake_driver_with_name_sequence(["", "", "", "  "], clock)
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    assert [cond(drv) for _ in range(4)] == [False, False, False, False]


def test_readonly_field_is_not_stable():
    clock = FakeClock(step=0.5)
    drv = fake_driver_with_name_sequence(["BUDI"] * 4, clock, readonly="true")
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    assert [cond(drv) for _ in range(4)] == [False, False, False, False]


def test_missing_field_resets_stability():
    clock = FakeClock(step=0.2)
    values = iter(["BUDI", None, "BUDI", "BUDI"])
    driver = MagicMock()

    def find_element(*_locator):
        clock.advance()
        value = next(values)
        if value is None:
            raise NoSuchElementException()
        element = MagicMock()
        element.get_attribute.side_effect = lambda name: value if name == "value" else None
        return element

    driver.find_element.side_effect = find_element
    cond = NameFieldStable(("id", "name"), stable_for=0.3, clock=clock)
    # BUDI seen at 0.2, lost at 0.4, re-seen at 0.6 -> only 0.2s stable at 0.8
    assert [cond(driver) for _ in range(4)] == [False, False, False, False]


# --- no_implicit_wait (NIK-4) ----------------------------------------------

def test_no_implicit_wait_restores(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    with a.no_implicit_wait(): pass
    assert [c.args[0] for c in fake_driver.implicitly_wait.call_args_list] == [0, 10]


def test_no_implicit_wait_restores_on_exception(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    with pytest.raises(RuntimeError):
        with a.no_implicit_wait():
            raise RuntimeError("boom")
    assert [c.args[0] for c in fake_driver.implicitly_wait.call_args_list] == [0, 10]


def test_popup_check_runs_without_implicit_wait_and_honours_stop(fake_driver):
    fake_driver.find_element.side_effect = NoSuchElementException()
    a = CekNikNpwpAction(None, fake_driver, [])
    a.set_stop_flag(True)
    started = time.monotonic()
    assert a._check_for_popup(timeout=3) is False
    assert time.monotonic() - started < 1
    assert [c.args[0] for c in fake_driver.implicitly_wait.call_args_list] == [0, 10]


# --- validate_id_on_website tri-state (NIK-5, GUI-7) -------------------------

def test_validate_returns_error_after_retries_exhausted(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    calls = []

    def once(id_number):
        calls.append(id_number)
        return None, "timeout"

    a._validate_once = once
    assert a.validate_id_on_website("3201234567890123", max_retries=2) == ("Error", None)
    assert len(calls) == 3


def test_validate_exception_is_error_not_invalid(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])

    def once(id_number):
        raise RuntimeError("session expired")

    a._validate_once = once
    assert a.validate_id_on_website("3201234567890123", max_retries=1) == ("Error", None)


def test_validate_passes_through_valid_and_invalid(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    a._validate_once = lambda id_number: ("Valid", "BUDI")
    assert a.validate_id_on_website("3201234567890123") == ("Valid", "BUDI")
    a._validate_once = lambda id_number: ("Invalid", None)
    assert a.validate_id_on_website("3201234567890123") == ("Invalid", None)


def test_validate_stopped_before_first_attempt(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    a.set_stop_flag(True)
    a._validate_once = MagicMock(side_effect=AssertionError("must not run"))
    assert a.validate_id_on_website("3201234567890123") == ("Stopped", None)


def test_validate_stopped_before_retry_sleep(fake_driver):  # Review Focus 5
    a = CekNikNpwpAction(None, fake_driver, [])
    calls = []

    def once(id_number):
        calls.append(id_number)
        a.set_stop_flag(True)
        return None, "timeout"

    a._validate_once = once
    assert a.validate_id_on_website("3201234567890123", max_retries=2) == ("Stopped", None)
    assert len(calls) == 1


def _prepare_once(a, monkeypatch, name, popup, cleared=True):
    monkeypatch.setattr(a, "_clear_all_fields", lambda: cleared)
    monkeypatch.setattr(a, "_wait_for_name_field_value", lambda **k: name)
    monkeypatch.setattr(a, "_check_for_popup", lambda **k: popup)


def test_once_invalid_only_when_popup(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    _prepare_once(a, monkeypatch, name=None, popup=True)
    assert a._validate_once("3201234567890123") == ("Invalid", None)


def test_once_popup_overrides_name(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    _prepare_once(a, monkeypatch, name="BUDI", popup=True)
    assert a._validate_once("3201234567890123") == ("Invalid", None)


def test_once_name_without_popup_is_valid(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    _prepare_once(a, monkeypatch, name="BUDI", popup=False)
    assert a._validate_once("3201234567890123") == ("Valid", "BUDI")


def test_name_timeout_without_popup_is_error(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    _prepare_once(a, monkeypatch, name=None, popup=False)
    status, reason = a._validate_once("3201234567890123")
    assert status is None and reason
    assert a.validate_id_on_website("3201234567890123") == ("Error", None)


def test_uncleared_name_field_is_error(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    _prepare_once(a, monkeypatch, name="LAMA", popup=False, cleared=False)
    assert a.validate_id_on_website("3201234567890123") == ("Error", None)


def test_fields_cleared_before_every_attempt(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    cleared = []
    monkeypatch.setattr(a, "_clear_all_fields", lambda: cleared.append(1) or True)
    monkeypatch.setattr(a, "_wait_for_name_field_value", lambda **k: None)
    monkeypatch.setattr(a, "_check_for_popup", lambda **k: False)
    assert a.validate_id_on_website("3201234567890123", max_retries=2) == ("Error", None)
    assert len(cleared) == 3


def test_stop_during_name_wait_is_stopped(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    monkeypatch.setattr(a, "_clear_all_fields", lambda: True)

    def wait(**k):
        a.set_stop_flag(True)
        return None

    monkeypatch.setattr(a, "_wait_for_name_field_value", wait)
    monkeypatch.setattr(a, "_check_for_popup", MagicMock(side_effect=AssertionError("must not run")))
    assert a.validate_id_on_website("3201234567890123") == ("Stopped", None)


# --- execute() --------------------------------------------------------------

def test_error_keeps_existing_name_and_aborts_after_5(monkeypatch):
    rows = [{"nik": "3201234567890123", "npwp": "", "status": "Pending", "nama": "LAMA"} for _ in range(6)]
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Error", None))
    action = action_for(rows)
    ok = action.execute()
    assert ok is False and rows[0]["status"] == "Error" and rows[0]["nama"] == "LAMA" and rows[5]["status"] == "Pending"
    assert all(r["status"] == "Error" for r in rows[:5])
    assert action.progress_messages[-1] == "Dihentikan: 5 error berturut-turut, cek sesi login"


def test_non_consecutive_errors_do_not_abort(monkeypatch):
    rows = [{"nik": "3201234567890123", "npwp": "", "status": "Pending", "nama": ""} for _ in range(10)]
    results = iter([("Error", None)] * 4 + [("Valid", "BUDI")] + [("Error", None)] * 4 + [("Invalid", None)])
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: next(results))
    assert action_for(rows).execute() is True
    assert [r["status"] for r in rows] == ["Error"] * 4 + ["Valid"] + ["Error"] * 4 + ["Invalid"]
    assert rows[4]["nama"] == "BUDI" and rows[9]["nama"] == ""


def test_stop_during_retry_leaves_row_untouched(monkeypatch):  # Review Focus 5
    rows = [{"nik": "3201234567890123", "npwp": "", "status": "Pending", "nama": "LAMA"} for _ in range(2)]
    calls = []

    def fake_validate(self, *a, **k):
        calls.append(a)
        return ("Stopped", None)

    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", fake_validate)
    ok = action_for(rows).execute()
    assert ok is False
    assert len(calls) == 1
    assert rows[0] == {"nik": "3201234567890123", "npwp": "", "status": "Pending", "nama": "LAMA"}
    assert rows[1]["status"] == "Pending"


def test_error_rows_are_revalidated_valid_rows_skipped(monkeypatch):
    rows = [
        {"nik": "3201234567890123", "npwp": "", "status": "Error", "nama": "LAMA"},
        {"nik": "3201234567890124", "npwp": "", "status": "Valid", "nama": "SUDAH"},
    ]
    calls = []

    def fake_validate(self, id_number, *a, **k):
        calls.append(id_number)
        return ("Valid", "BARU")

    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", fake_validate)
    assert action_for(rows).execute() is True
    assert calls == ["3201234567890123"]
    assert rows[0]["status"] == "Valid" and rows[0]["nama"] == "BARU"
    assert rows[1]["nama"] == "SUDAH"


def test_name_wait_returns_none_on_stop_without_implicit_wait(fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])
    a.set_stop_flag(True)
    started = time.monotonic()
    assert a._wait_for_name_field_value(timeout=5) is None
    assert time.monotonic() - started < 1
    assert [c.args[0] for c in fake_driver.implicitly_wait.call_args_list] == [0, 10]


# --- fix round 1: field clearing never blocks on implicit wait; stop after clear ---

def _driver_recording_implicit_wait(name_present):
    """Driver that tracks the implicit wait in effect at every find_element call."""
    driver = MagicMock()
    state = {"implicit": 10}
    lookups = []

    def implicitly_wait(seconds):
        state["implicit"] = seconds

    def find_element(by, value):
        lookups.append((value, state["implicit"]))
        if value == "Name-input" and name_present:
            element = MagicMock()
            element.get_attribute.return_value = ""
            element.is_enabled.return_value = False
            return element
        raise NoSuchElementException(value)

    driver.implicitly_wait.side_effect = implicitly_wait
    driver.find_element.side_effect = find_element
    return driver, lookups


@pytest.fixture
def fast_clock(monkeypatch):
    """Let WebDriverWait time out instantly (sleep is already a no-op)."""
    now = [0.0]

    def monotonic():
        now[0] += 1.0
        return now[0]

    monkeypatch.setattr(time, "monotonic", monotonic)


def test_clear_all_fields_missing_page_never_uses_implicit_wait(fast_clock):
    driver, lookups = _driver_recording_implicit_wait(name_present=False)
    a = CekNikNpwpAction(None, driver, [])
    assert a._clear_all_fields() is False
    assert lookups and all(v == "Name-input" for v, _ in lookups)  # input field skipped
    assert all(wait == 0 for _, wait in lookups)


def test_clear_all_fields_missing_input_never_uses_implicit_wait():
    driver, lookups = _driver_recording_implicit_wait(name_present=True)
    a = CekNikNpwpAction(None, driver, [])
    assert a._clear_all_fields() is True
    assert ("input-TaxIdentificationNumber", 0) in lookups
    assert all(wait == 0 for _, wait in lookups)


def test_stop_during_clear_returns_stopped_without_input(monkeypatch, fake_driver):
    a = CekNikNpwpAction(None, fake_driver, [])

    def clear():
        a.set_stop_flag(True)
        return False

    monkeypatch.setattr(a, "_clear_all_fields", clear)
    fake_driver.find_element.side_effect = AssertionError("must not proceed to input")
    assert a._validate_once("3201234567890123") == ("Stopped", None)
    assert a.validate_id_on_website("3201234567890123") == ("Stopped", None)
