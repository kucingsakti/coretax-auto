"""Tests for DownloadXMLMonitoringAction failure reporting and merge behaviour."""
from unittest.mock import MagicMock

import pytest

from src.actions import download_xml_monitoring as mod
from src.actions.download_xml_monitoring import DownloadXMLMonitoringAction
from src.models.enums import TaxType


@pytest.fixture
def action(tmp_path, monkeypatch):
    monkeypatch.setattr(mod.time, "sleep", lambda *_a, **_k: None)
    a = DownloadXMLMonitoringAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())
    a.xlsx_dir = tmp_path
    a.data_handler = MagicMock()
    a._navigate_and_filter = lambda: True
    a._click_xml_monitoring_button = lambda: True
    a._apply_status_filter = lambda: True
    a._is_xml_monitoring_panel_open = lambda: True
    a._wait_for_view_button_click = lambda: True
    a._wait_for_modal = lambda: True
    a._close_modal = lambda: True
    btn = MagicMock()
    btn.is_displayed.return_value = True
    btn.is_enabled.return_value = True
    btn.tag_name = "button"
    panel = MagicMock()
    panel.find_elements.return_value = [btn]
    a._find_visible_panel = lambda header_contains=None: panel
    return a


def test_xml_monitoring_reports_failure_on_download_timeout(action, monkeypatch):
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: None)
    assert action.execute() is False
    action.data_handler.merge_xlsx_files.assert_not_called()


def test_xml_monitoring_merges_on_stop(action, tmp_path, monkeypatch):
    downloaded = tmp_path / "dl.xlsx"
    downloaded.write_bytes(b"x")
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: downloaded)

    def next_page():
        action.set_stop_flag(True)
        return True

    action.navigate_next_page = next_page
    assert action.execute() is False
    action.data_handler.merge_xlsx_files.assert_called_once()
    files, name = action.data_handler.merge_xlsx_files.call_args[0]
    assert len(files) == 1
    assert name.endswith("_merged.xlsx")


def test_xml_monitoring_no_next_page_is_success(action, tmp_path, monkeypatch):
    downloaded = tmp_path / "dl.xlsx"
    downloaded.write_bytes(b"x")
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: downloaded)
    action.navigate_next_page = lambda: False
    assert action.execute() is True
    action.data_handler.merge_xlsx_files.assert_called_once()


def test_xml_monitoring_view_click_timeout_is_failure(action):
    action._wait_for_view_button_click = lambda: False
    assert action.execute() is False


def test_xml_monitoring_modal_timeout_is_failure(action):
    action._wait_for_modal = lambda: False
    action._is_any_panel_open = lambda: False
    assert action.execute() is False


def test_modal_selectors_have_no_contains(action):
    import inspect

    assert ":contains(" not in inspect.getsource(mod)




def _capture(action):
    msgs = []
    action.set_progress_callback(lambda m, p=0: msgs.append(m))
    return msgs


def test_last_message_after_timeout_with_prior_file_is_error(action, tmp_path, monkeypatch):
    downloaded = tmp_path / "dl.xlsx"
    downloaded.write_bytes(b"x")
    results = iter([downloaded, None])
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: next(results))
    action.navigate_next_page = lambda: True
    msgs = _capture(action)
    assert action.execute() is False
    action.data_handler.merge_xlsx_files.assert_called_once()
    assert "berhasil digabungkan" not in msgs[-1]
    assert "ERROR" in msgs[-1]


def test_last_message_on_stop_mentions_stop(action, tmp_path, monkeypatch):
    downloaded = tmp_path / "dl.xlsx"
    downloaded.write_bytes(b"x")
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: downloaded)

    def next_page():
        action.set_stop_flag(True)
        return True

    action.navigate_next_page = next_page
    msgs = _capture(action)
    assert action.execute() is False
    assert "berhasil digabungkan" not in msgs[-1]
    assert "dihentikan" in msgs[-1].lower()


def test_stop_during_download_not_reported_as_timeout(action, monkeypatch):
    def stop_wait(*a, **k):
        action.set_stop_flag(True)
        return None

    monkeypatch.setattr(mod, "wait_for_new_file", stop_wait)
    msgs = _capture(action)
    assert action.execute() is False
    assert not any("Gagal mengunduh" in m for m in msgs)


def test_merge_exception_does_not_mask_success(action, tmp_path, monkeypatch):
    downloaded = tmp_path / "dl.xlsx"
    downloaded.write_bytes(b"x")
    monkeypatch.setattr(mod, "wait_for_new_file", lambda *a, **k: downloaded)
    action.navigate_next_page = lambda: False

    def boom():
        raise RuntimeError("merge boom")

    action._merge_files = boom
    errors = []
    monkeypatch.setattr(mod.log, "error", lambda m, *a, **k: errors.append(str(m)))
    assert action._process_xml_monitoring_pages() is True
    assert any("merge boom" in e for e in errors)


# --- The XML Monitoring dialog of the CoreTax UI of 2026-12-18 ----------------
# Monitoring is a menu (XML, Submit by Period, ...); "XML" opens a dialog whose
# p-panel header is "XML Monitoring", with its own Filter panel (Status is a text
# field), a "Lihat" button per row that opens "Detail Pesan", and a paginator.


class ScriptDriver:
    """Answers execute_script with a callable per module script constant."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def execute_script(self, script, *args):
        self.calls.append((script, args))
        for key, answer in self.answers.items():
            if script == key:
                return answer(*args) if callable(answer) else answer
        raise AssertionError(f"unexpected script: {script[:80]}")


@pytest.fixture
def bare(monkeypatch):
    monkeypatch.setattr(mod.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(mod, "XML_STEP_TIMEOUT", 0.05)

    def make(answers):
        a = DownloadXMLMonitoringAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())
        a.driver = ScriptDriver(answers)
        return a

    return make


def test_opens_xml_monitoring_from_the_monitoring_menu(bare):
    a = bare({
        mod.OPEN_MONITORING_MENU_SCRIPT: True,
        mod.CLICK_XML_MENU_ITEM_SCRIPT: True,
        mod.XML_DIALOG_OPEN_SCRIPT: True,
    })
    assert a._click_xml_monitoring_button() is True
    scripts = [c[0] for c in a.driver.calls]
    assert scripts.index(mod.OPEN_MONITORING_MENU_SCRIPT) < scripts.index(mod.CLICK_XML_MENU_ITEM_SCRIPT)


def test_missing_monitoring_menu_fails(bare):
    a = bare({mod.OPEN_MONITORING_MENU_SCRIPT: False})
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))
    assert a._click_xml_monitoring_button() is False
    assert messages[-1] == "ERROR: Tombol Monitoring tidak ditemukan"


def test_missing_xml_item_fails(bare):
    a = bare({mod.OPEN_MONITORING_MENU_SCRIPT: True, mod.CLICK_XML_MENU_ITEM_SCRIPT: False})
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))
    assert a._click_xml_monitoring_button() is False
    assert messages[-1] == "ERROR: Menu Monitoring > XML tidak ditemukan"


def test_status_filter_uses_the_dialog_filter_panel(bare):
    a = bare({
        mod.OPEN_XML_FILTER_SCRIPT: True,
        mod.SET_XML_STATUS_SCRIPT: lambda value: value == "VALIDATING FAILED",
        mod.APPLY_FILTER_PANEL_SCRIPT: True,
    })
    assert a._apply_status_filter() is True
    assert (mod.SET_XML_STATUS_SCRIPT, ("VALIDATING FAILED",)) in a.driver.calls
    assert a.driver.calls[-1][0] == mod.APPLY_FILTER_PANEL_SCRIPT


def test_status_filter_without_status_field_fails(bare):
    a = bare({mod.OPEN_XML_FILTER_SCRIPT: True, mod.SET_XML_STATUS_SCRIPT: False})
    assert a._apply_status_filter() is False


def test_next_page_uses_the_dialog_paginator(bare):
    a = bare({mod.XML_NEXT_PAGE_SCRIPT: True})
    assert a.navigate_next_page() is True
    a = bare({mod.XML_NEXT_PAGE_SCRIPT: False})
    assert a.navigate_next_page() is False


def test_detail_panel_is_detail_pesan(bare):
    a = bare({})
    seen = []
    a._find_visible_panel = lambda header_contains=None: seen.append(header_contains)
    a._is_message_detail_panel_open()
    assert "detail pesan" in seen[0]


def test_close_modal_clicks_tutup_in_the_detail_panel(bare):
    a = bare({})
    tutup = MagicMock()
    panel = MagicMock()
    panel.find_elements.return_value = [tutup]
    a._find_visible_panel = lambda header_contains=None: panel if "detail pesan" in header_contains else None
    assert a._close_modal() is True
    tutup.click.assert_called_once_with()
    assert panel.find_elements.call_args.args[1] == mod.CLOSE_BUTTON


@pytest.mark.parametrize("answers", [
    {mod.OPEN_XML_FILTER_SCRIPT: False},
    {mod.OPEN_XML_FILTER_SCRIPT: True, mod.SET_XML_STATUS_SCRIPT: False},
    {mod.OPEN_XML_FILTER_SCRIPT: True, mod.SET_XML_STATUS_SCRIPT: True, mod.APPLY_FILTER_PANEL_SCRIPT: False},
])
def test_status_filter_failure_tells_the_user(bare, answers):
    a = bare(answers)
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))
    assert a._apply_status_filter() is False
    assert messages[-1].startswith("ERROR: ")


def test_view_wait_only_watches_the_detail_panel(bare):
    # The old #ViewButton is gone; looking it up blocked ~10 s per poll on the
    # driver's implicit wait. ScriptDriver has no find_element, so a lookup fails.
    a = bare({})
    opened = iter([False, False, True])
    a._is_message_detail_panel_open = lambda: next(opened)
    assert a._wait_for_view_button_click(timeout=5) is True
