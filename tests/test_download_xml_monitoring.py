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


def test_filter_failure_returns_false(tmp_path, monkeypatch):
    monkeypatch.setattr(mod.time, "sleep", lambda *_a, **_k: None)
    driver = MagicMock()

    def find(by, sel):
        if "filterTaxInvoiceYear" in sel:
            raise RuntimeError("boom")
        return MagicMock()

    driver.find_element.side_effect = find
    a = DownloadXMLMonitoringAction(
        TaxType.PAJAK_KELUARAN, driver, MagicMock(), masa_pajak_tahun="2025"
    )
    assert a._navigate_and_filter() is False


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
