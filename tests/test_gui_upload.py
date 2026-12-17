"""CoreTax tab: the Upload Faktur actions, their input checks, the confirm dialog and
the signer password in Settings (docs/superpowers/specs/2026-12-17-upload-faktur-design.md)."""
import threading
from unittest.mock import MagicMock

import pytest

from src.actions.upload_faktur import UploadFakturAction
from src.core.config import config
from src.models.enums import ActionType, TaxType
from tests.test_gui_filter_toggles import filters_set


@pytest.fixture
def running_browser(gui_app, monkeypatch):
    controller = MagicMock()
    controller.is_running = True
    monkeypatch.setattr(gui_app, "browser_controller", controller)
    started = []
    monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self))
    gui_app.notifications = MagicMock()
    yield started
    gui_app.running_process = None
    gui_app.action_var.set(ActionType.DOWNLOAD_PDF.value)
    gui_app.tax_type_var.set(TaxType.PAJAK_KELUARAN.value)
    gui_app.start_button.configure(text="Mulai Proses")


def test_upload_radios_exist_with_enum_values(gui_app):
    from src.gui.widgets import ACTION_LABELS, UPLOAD_ACTIONS

    assert UPLOAD_ACTIONS == (ActionType.UPLOAD_FAKTUR_PREVIEW, ActionType.UPLOAD_FAKTUR)
    assert ACTION_LABELS[ActionType.UPLOAD_FAKTUR_PREVIEW] == "Pratinjau Upload Faktur"
    assert ACTION_LABELS[ActionType.UPLOAD_FAKTUR] == "Upload Faktur (tanda tangan)"
    radios = {r.cget("value"): r.cget("text") for r in gui_app.action_radios}
    assert radios[ActionType.UPLOAD_FAKTUR.value] == "Upload Faktur (tanda tangan)"
    assert radios[ActionType.UPLOAD_FAKTUR_PREVIEW.value] == "Pratinjau Upload Faktur"


def test_upload_has_no_download_mode(gui_app):
    try:
        gui_app.action_var.set(ActionType.UPLOAD_FAKTUR.value)
        gui_app._refresh_mode_visibility()
        assert not gui_app.mode_frame.winfo_manager()
    finally:
        gui_app.action_var.set(ActionType.DOWNLOAD_PDF.value)
        gui_app._refresh_mode_visibility()


@pytest.mark.parametrize("action", [ActionType.UPLOAD_FAKTUR, ActionType.UPLOAD_FAKTUR_PREVIEW])
def test_upload_refused_for_non_pk(gui_app, running_browser, action):
    with filters_set(gui_app, masa=True, tanggal=False, bulan="Desember", tahun="2026"):
        gui_app.action_var.set(action.value)
        gui_app.tax_type_var.set(TaxType.PAJAK_MASUKAN.value)
        gui_app.start_process()

    assert running_browser == []
    gui_app.notifications.error.assert_called_once_with("Upload Faktur hanya untuk Pajak Keluaran")
    assert gui_app.running_process is None


def test_upload_requires_masa_pajak(gui_app, running_browser):
    with filters_set(gui_app, masa=False, tanggal=False):
        gui_app.action_var.set(ActionType.UPLOAD_FAKTUR.value)
        gui_app.start_process()

    assert running_browser == []
    gui_app.notifications.error.assert_called_once_with("Upload Faktur memerlukan Masa Pajak (bulan dan tahun)")


def test_upload_starts_with_masa_pajak(gui_app, running_browser):
    with filters_set(gui_app, masa=True, tanggal=False, bulan="Desember", tahun="2026"):
        gui_app.action_var.set(ActionType.UPLOAD_FAKTUR_PREVIEW.value)
        gui_app.start_process()

    assert len(running_browser) == 1
    gui_app.notifications.error.assert_not_called()


def test_create_action_uses_browser_account_password(gui_app, monkeypatch):
    accounts = [
        {"name": "A", "username": "ua", "password": "pa", "sign_pass": "a"},
        {"name": "B", "username": "ub", "password": "pb", "sign_pass": "b"},
    ]
    original = config.get("coretax.accounts", [])
    config.set("coretax.accounts", accounts)
    try:
        monkeypatch.setattr(gui_app, "browser_controller", MagicMock())
        monkeypatch.setattr(gui_app, "browser_account", "A")
        gui_app.account_menu.set("B")
        gui_app.invoice_filters = MagicMock(bulan="Desember", tahun="2026", tanggal_dari=None, tanggal_sampai=None)
        gui_app.selected_tax_type = TaxType.PAJAK_KELUARAN

        for action_type, preview in ((ActionType.UPLOAD_FAKTUR, False), (ActionType.UPLOAD_FAKTUR_PREVIEW, True)):
            gui_app.selected_action = action_type
            action = gui_app.create_action()
            assert isinstance(action, UploadFakturAction)
            assert action.preview is preview
            assert action._password == "a"
            assert action.account_name == "A"
            assert action.confirm == gui_app._confirm_from_worker
    finally:
        config.set("coretax.accounts", original)


def _confirm_in_worker(gui_app):
    result = {}
    worker = threading.Thread(target=lambda: result.update(answer=gui_app._confirm_from_worker("Lanjut?")))
    worker.start()
    while worker.is_alive():
        gui_app.update()
        worker.join(0.02)
    return result["answer"]


@pytest.mark.parametrize("answer", [True, False])
def test_confirm_from_worker_returns_answer(gui_app, monkeypatch, answer):
    asked = []

    def askyesno(title, message, **kwargs):
        asked.append((title, message, threading.current_thread() is threading.main_thread()))
        assert kwargs.get("parent") is gui_app  # in front of the app window, not behind Chrome
        assert kwargs.get("default") == "no"
        return answer

    monkeypatch.setattr("src.gui.app.messagebox.askyesno", askyesno)
    gui_app.stop_process_requested = False

    assert _confirm_in_worker(gui_app) is answer
    assert asked == [("Konfirmasi Upload Faktur", "Lanjut?", True)]


def test_confirm_after_stop_is_no(gui_app, monkeypatch):
    asked = []
    monkeypatch.setattr("src.gui.app.messagebox.askyesno", lambda *a, **k: asked.append(a) or True)
    gui_app.stop_process_requested = True
    try:
        assert _confirm_in_worker(gui_app) is False
        assert asked == []
    finally:
        gui_app.stop_process_requested = False


def test_sign_pass_field_loads_and_saves(gui_app, monkeypatch):
    accounts = [{"name": "Default", "username": "u", "password": "p", "sign_pass": "lama"}]
    original = config.get("coretax.accounts", [])
    config.set("coretax.accounts", accounts)
    saved = []
    monkeypatch.setattr(config, "save", lambda *a, **k: saved.append(True))
    gui_app.notifications = MagicMock()
    try:
        assert gui_app.sign_pass_entry.cget("show") == "*"
        gui_app.account_menu.set("Default")
        gui_app.load_account_details("Default")
        assert gui_app.sign_pass_entry.get() == "lama"

        gui_app.sign_pass_entry.delete(0, "end")
        gui_app.sign_pass_entry.insert(0, " baru ")
        gui_app.save_settings()

        assert saved
        [acc] = config.get("coretax.accounts")
        assert acc["sign_pass"] == " baru "  # a password is kept exactly as typed
        assert acc["password"] == gui_app.password_entry.get()
    finally:
        config.set("coretax.accounts", original)


def test_action_columns_fit_window_width(gui_app):
    from tests.test_gui_layout import show_tab

    show_tab(gui_app, "Ekstrak Data CoreTax")
    gui_app.update()
    left, width = gui_app.winfo_rootx(), gui_app.winfo_width()
    for radio in gui_app.action_radios:
        assert radio.winfo_ismapped()
        assert left <= radio.winfo_rootx()
        assert radio.winfo_rootx() + radio.winfo_width() <= left + width, radio.cget("text")
