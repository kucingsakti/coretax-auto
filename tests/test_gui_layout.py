"""Main window layout at its minimum size (900x600): key controls reachable without scrolling."""
import hashlib
import threading
import time
from pathlib import Path

import pytest

from datetime import date
from unittest.mock import MagicMock

from src import __version__
from src.actions.invoice_filters import InvoiceFilters
from src.models.enums import ActionType, TaxType


def pump(app, until, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update()
        if until():
            return True
        time.sleep(0.02)
    return until()


def show_tab(app, name):
    """Select a tab and let CTkTabview's delayed (100 ms) hide of the other tabs run.

    Two set() calls within 100 ms would otherwise hide the second tab again.
    """
    app.tabview.set(name)
    pump(app, lambda: False, timeout=0.2)


def test_window_defaults(gui_app):
    # CTk.minsize() with no arguments is not a getter; CTk keeps the unscaled values here
    assert (gui_app._min_width, gui_app._min_height) == (900, 600)
    assert gui_app.title() == f"CoreTax Auto v{__version__}"


def test_header_visible(gui_app, fully_visible):
    fully_visible(gui_app, gui_app.browser_status)
    fully_visible(gui_app, gui_app.update_btn)
    assert "Cek Pembaruan" in gui_app.update_btn.cget("text")
    assert gui_app.browser_status.cget("text") == "● Browser tidak aktif"


def test_log_toggle_visible_and_collapsed(gui_app, fully_visible):
    fully_visible(gui_app, gui_app.log_panel.toggle_button)
    assert gui_app.log_panel.expanded is False


def test_add_log_from_worker_thread(gui_app):
    worker = threading.Thread(target=gui_app.add_log, args=("dari thread",))
    worker.start()
    worker.join()
    assert pump(gui_app, lambda: "dari thread" in gui_app.log_panel.preview_label.cget("text"))


def launch_buttons(app):
    return [app.launch_button, app.launch_button_nik, app.launch_import_btn]


def start_buttons(app):
    return [app.start_button, app.start_validation_button, app.start_import_btn]


def test_browser_state_launching_disables_all_launch_buttons(gui_app):
    try:
        gui_app._set_browser_state("launching")
        assert [b.cget("state") for b in launch_buttons(gui_app)] == ["disabled"] * 3
        assert gui_app.browser_status.cget("text") == "● Meluncurkan browser…"
    finally:
        gui_app._set_browser_state("idle")


def test_browser_state_ready(gui_app):
    try:
        gui_app.browser_account = "Default"
        gui_app._set_browser_state("ready")
        assert [b.cget("text") for b in launch_buttons(gui_app)] == ["Tutup Browser"] * 3
        assert [b.cget("state") for b in launch_buttons(gui_app)] == ["normal"] * 3
        assert [b.cget("state") for b in start_buttons(gui_app)] == ["normal"] * 3
        assert "· akun Default" in gui_app.browser_status.cget("text")
    finally:
        gui_app.browser_account = None
        gui_app._set_browser_state("idle")
    assert [b.cget("text") for b in launch_buttons(gui_app)] == ["Buka Browser"] * 3
    assert [b.cget("state") for b in start_buttons(gui_app)] == ["disabled"] * 3


def test_failed_launch_returns_to_idle(gui_app, monkeypatch):
    import src.gui.app as app_module

    release = threading.Event()

    class FailingBrowser:
        is_running = False

        def launch(self, **kwargs):
            release.wait(5)
            return False

        def close(self):
            pass

    monkeypatch.setattr(app_module, "BrowserController", FailingBrowser)
    gui_app.toggle_browser()
    assert gui_app.browser_status.state == "launching"
    assert [b.cget("state") for b in launch_buttons(gui_app)] == ["disabled"] * 3
    release.set()
    assert pump(gui_app, lambda: gui_app.browser_status.state == "idle")
    # let any queued updates land
    pump(gui_app, lambda: False, timeout=0.2)
    assert gui_app.browser_status.state == "idle"
    assert [b.cget("text") for b in launch_buttons(gui_app)] == ["Buka Browser"] * 3
    assert [b.cget("state") for b in launch_buttons(gui_app)] == ["normal"] * 3
    assert gui_app.browser_running is False


def test_offline_import_start_stays_enabled_when_browser_idle(gui_app):
    try:
        gui_app.import_mode_var.set("offline")
        gui_app._set_browser_state("idle")
        assert gui_app.start_import_btn.cget("state") == "normal"
    finally:
        gui_app.import_mode_var.set("auto")
        gui_app._set_browser_state("idle")
    assert gui_app.start_import_btn.cget("state") == "disabled"


def test_extract_controls_visible(gui_app, fully_visible):
    show_tab(gui_app, "Ekstrak Data CoreTax")
    for widget in (gui_app.launch_button, gui_app.start_button, gui_app.progress_bar, gui_app.progress_label):
        fully_visible(gui_app, widget)
    assert gui_app.start_button.cget("text") == "Mulai Proses"


def test_action_radios_keep_enum_values(gui_app):
    from src.gui.widgets import DATA_ACTIONS, DOWNLOAD_ACTIONS, UPLOAD_ACTIONS

    try:
        for action in DOWNLOAD_ACTIONS + DATA_ACTIONS + UPLOAD_ACTIONS:
            gui_app.action_var.set(action.value)
            gui_app._refresh_mode_visibility()
            chosen = next(a for a in ActionType if a.value == gui_app.action_var.get())
            assert chosen is action
        # every radio stores an ActionType value, never its display label
        values = {r.cget("value") for r in gui_app.action_radios}
        assert values == {a.value for a in DOWNLOAD_ACTIONS + DATA_ACTIONS + UPLOAD_ACTIONS}
    finally:
        gui_app.action_var.set(ActionType.DOWNLOAD_PDF.value)
        gui_app._refresh_mode_visibility()


def test_mode_only_for_download_actions(gui_app):
    show_tab(gui_app, "Ekstrak Data CoreTax")
    try:
        gui_app.action_var.set(ActionType.DOWNLOAD_PDF.value)
        gui_app._refresh_mode_visibility()
        gui_app.update()
        assert gui_app.mode_frame.winfo_ismapped()
        gui_app.action_var.set(ActionType.GET_DATA_XLSX.value)
        gui_app._refresh_mode_visibility()
        gui_app.update()
        assert not gui_app.mode_frame.winfo_ismapped()
    finally:
        gui_app.action_var.set(ActionType.DOWNLOAD_PDF.value)
        gui_app._refresh_mode_visibility()


def test_process_finish_resets_start_button(gui_app):
    gui_app.start_button.configure(text="Hentikan Proses")
    gui_app.running_process = "extract"
    gui_app._finish_process("Proses selesai dengan sukses!")
    gui_app.update()
    assert gui_app.start_button.cget("text") == "Mulai Proses"
    assert gui_app.process_running is False
    assert "Proses selesai" in gui_app.log_panel.preview_label.cget("text")


def test_nik_controls_visible(gui_app, fully_visible):
    show_tab(gui_app, "Cek NIK NPWP")
    for widget in (
        gui_app.launch_button_nik,
        gui_app.start_validation_button,
        gui_app.stop_validation_button,
        gui_app.nik_npwp_status,
    ):
        fully_visible(gui_app, widget)
    assert gui_app.start_validation_button.cget("text") == "Mulai Validasi"
    assert gui_app.stop_validation_button.cget("text") == "Hentikan"


def test_import_controls_visible(gui_app, fully_visible):
    show_tab(gui_app, "Cek Import CoreTax")
    for widget in (
        gui_app.launch_import_btn,
        gui_app.start_import_btn,
        gui_app.stop_import_btn,
        gui_app.download_pdf_import_btn,
    ):
        fully_visible(gui_app, widget)
    assert gui_app.start_import_btn.cget("text") == "Mulai Proses"
    assert gui_app.stop_import_btn.cget("text") == "Hentikan"


def test_import_finish_restores_buttons_for_mode(gui_app):
    try:
        gui_app._set_browser_state("idle")
        gui_app.stop_import_btn.configure(state="normal")
        gui_app.running_process = "import"
        gui_app._finish_import_process()
        assert gui_app.process_running is False
        assert gui_app.stop_import_btn.cget("state") == "disabled"
        assert gui_app.start_import_btn.cget("state") == "disabled"

        gui_app.import_mode_var.set("offline")
        gui_app.running_process = "import"
        gui_app._finish_import_process()
        assert gui_app.start_import_btn.cget("state") == "normal"
    finally:
        gui_app.import_mode_var.set("auto")
        gui_app._set_browser_state("idle")


def test_nik_finish_restores_buttons(gui_app):
    try:
        gui_app._set_browser_state("ready")
        gui_app.stop_validation_button.configure(state="normal")
        gui_app.launch_button_nik.configure(state="disabled")
        gui_app.running_process = "nik"
        gui_app._finish_validation("Validasi gagal!", "error")
        assert gui_app.process_running is False
        assert gui_app.stop_validation_button.cget("state") == "disabled"
        assert gui_app.launch_button_nik.cget("state") == "normal"
        assert gui_app.start_validation_button.cget("state") == "normal"
        assert gui_app.nik_npwp_status.cget("text") == "Validasi gagal!"
    finally:
        gui_app._set_browser_state("idle")


def _texts(widget):
    import customtkinter as ctk

    found = []
    for child in widget.winfo_children():
        if isinstance(child, (ctk.CTkLabel, ctk.CTkCheckBox, ctk.CTkButton)):
            found.append(child.cget("text"))
        found.extend(_texts(child))
    return found


def test_settings_save_visible(gui_app, fully_visible):
    show_tab(gui_app, "Settings")
    fully_visible(gui_app, gui_app.save_settings_btn)
    assert "Simpan & Aktifkan" in gui_app.save_settings_btn.cget("text")


def test_settings_labels_indonesian(gui_app):
    texts = " | ".join(_texts(gui_app.tabview.tab("Settings")))
    for english in ("Username", "Password", "Select Account", "Browser Settings", "Version Main", "Auto submit"):
        assert english not in texts, english
    assert "Kata Sandi" in texts
    assert "ID Pengguna" in texts


def test_xml_parse_visible(gui_app, fully_visible):
    show_tab(gui_app, "XML Parser")
    fully_visible(gui_app, gui_app.parse_btn)
    texts = " | ".join(_texts(gui_app.tabview.tab("XML Parser")))
    for english in ("Input Files", "Parse Data", "Copy Table", "Export Excel"):
        assert english not in texts, english


def test_disabled_start_buttons_look_disabled(gui_app):
    try:
        gui_app._set_browser_state("idle")
        for button in start_buttons(gui_app):
            assert button.cget("state") == "disabled"
            assert button.cget("fg_color") == "gray30"
        gui_app._set_browser_state("ready")
        for button in start_buttons(gui_app):
            assert button.cget("fg_color") != "gray30"
    finally:
        gui_app._set_browser_state("idle")


STACKTRACE = "ERROR: no such window\nStacktrace:\n" + "\n".join(f"  frame {i}" for i in range(26))


def test_multiline_progress_keeps_form_visible(gui_app):
    show_tab(gui_app, "Ekstrak Data CoreTax")
    try:
        gui_app.update_progress(STACKTRACE, 0)
        gui_app.update()
        assert "\n" not in gui_app.progress_label.cget("text")
        assert gui_app.progress_label.cget("text").startswith("ERROR: no such window")
        assert gui_app.bulan_dropdown.winfo_ismapped()
        assert "frame 25" in gui_app.log_text.get("1.0", "end")  # full text still logged
    finally:
        gui_app.update_progress("Siap untuk memulai...", 0, add_to_log=False)


def test_multiline_nik_status_keeps_form_visible(gui_app):
    show_tab(gui_app, "Cek NIK NPWP")
    try:
        gui_app.update_nik_npwp_status(STACKTRACE, "info")
        gui_app.update()
        assert "\n" not in gui_app.nik_npwp_status.cget("text")
        assert gui_app.nik_entry.winfo_ismapped()
    finally:
        gui_app.update_nik_npwp_status("Belum ada data.", "info")


def test_mode_click_during_nik_validation_keeps_nik_buttons_disabled(gui_app):
    try:
        gui_app._set_browser_state("ready")
        gui_app.running_process = "nik"
        gui_app.start_validation_button.configure(state="disabled")
        gui_app.launch_button_nik.configure(state="disabled")
        gui_app._update_ui_after_mode_change()
        assert gui_app.start_validation_button.cget("state") == "disabled"
        assert gui_app.launch_button_nik.cget("state") == "disabled"
    finally:
        gui_app.running_process = None
        gui_app._set_browser_state("idle")


def test_import_finish_during_extract_keeps_stop_button(gui_app):
    from src.gui.widgets import COLOR_RED

    try:
        gui_app._set_browser_state("ready")
        gui_app.running_process = "extract"
        gui_app.start_button.configure(text="Hentikan Proses", fg_color=COLOR_RED)
        gui_app._finish_import_process()
        assert gui_app.running_process == "extract"
        assert gui_app.start_button.cget("text") == "Hentikan Proses"
        assert gui_app.start_button.cget("fg_color") == COLOR_RED
    finally:
        gui_app.running_process = None
        gui_app.start_button.configure(text="Mulai Proses")
        gui_app._set_browser_state("idle")


def test_second_process_refused_while_one_runs(gui_app):
    try:
        gui_app.running_process = "extract"
        gui_app.start_nik_npwp_validation()
        assert "masih berjalan" in gui_app.log_panel.preview_label.cget("text")
        gui_app.add_log("-")
        gui_app.start_import_process()
        assert "masih berjalan" in gui_app.log_panel.preview_label.cget("text")
        assert gui_app.running_process == "extract"
        assert gui_app.stop_validation_button.cget("state") == "disabled"
        assert gui_app.stop_import_btn.cget("state") == "disabled"
    finally:
        gui_app.running_process = None


def test_header_shows_account_used_at_launch(gui_app, monkeypatch):
    import src.gui.app as app_module
    from src.core.config import config

    class OkBrowser:
        is_running = True

        def launch(self, **kwargs):
            return True

        def close(self):
            pass

    monkeypatch.setattr(app_module, "BrowserController", OkBrowser)
    original = config.get("coretax.selected_account")
    try:
        config.set("coretax.selected_account", "Akun A")
        gui_app.toggle_browser()
        assert pump(gui_app, lambda: gui_app.browser_status.state == "ready")
        config.set("coretax.selected_account", "Akun B")
        gui_app._set_browser_state("ready")
        assert gui_app.browser_status.cget("text") == "● Browser aktif · akun Akun A"
    finally:
        config.set("coretax.selected_account", original)
        gui_app.browser_controller = None
        gui_app.browser_running = False
        gui_app._set_browser_state("idle")


REAL_SETTINGS = Path(__file__).parent.parent / "config" / "settings.yaml"


def _fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    """Point every path a settings save could use at tmp_path (old code included),
    and fail if the real config/settings.yaml changes."""
    from src.core.config import Config, config

    before = _fingerprint(REAL_SETTINGS)
    (tmp_path / "config").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Config, "get_executable_dir", lambda self: tmp_path)
    monkeypatch.setattr(config, "settings_path", tmp_path / "config" / "settings.yaml", raising=False)
    yield tmp_path / "config" / "settings.yaml"
    assert _fingerprint(REAL_SETTINGS) == before, "the real settings.yaml was modified"


def test_settings_save_uses_config_save(gui_app, monkeypatch, isolated_settings):
    from src.core.config import config

    calls = []
    monkeypatch.setattr(config, "save", lambda: calls.append(1), raising=False)
    gui_app.save_settings()
    assert calls == [1]


def test_settings_save_refused_when_config_unreadable(gui_app, monkeypatch, isolated_settings):
    from src.core.config import ConfigSaveRefused, config

    def refuse():
        raise ConfigSaveRefused("settings.yaml tidak bisa dibaca (found character '@')")

    monkeypatch.setattr(config, "save", refuse)
    gui_app.save_settings()
    assert "tidak bisa dibaca" in gui_app.log_panel.preview_label.cget("text")
    assert not isolated_settings.exists()


def test_period_dropdowns_offer_semua(gui_app):
    assert gui_app.bulan_dropdown.cget("values")[0] == "Semua"
    assert gui_app.tahun_dropdown.cget("values")[0] == "Semua"
    assert "Semua" not in gui_app.bulan_options  # Cek Import tetap tanpa "Semua"


def test_invalid_invoice_date_blocks_start(gui_app):
    gui_app.browser_controller = MagicMock(is_running=True)
    gui_app.tanggal_dari_entry.insert(0, "31-02-2026")
    try:
        gui_app.start_process()
        assert gui_app.running_process is None
        assert "tidak valid" in gui_app.log_panel.preview_label.cget("text")
    finally:
        gui_app.tanggal_dari_entry.delete(0, "end")
        gui_app.browser_controller = None


def test_create_action_passes_invoice_filters(gui_app):
    gui_app.browser_controller = MagicMock()
    gui_app.selected_tax_type = TaxType.PAJAK_MASUKAN
    gui_app.selected_action = ActionType.GET_DATA_JSON
    gui_app.invoice_filters = InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11))
    try:
        assert gui_app.create_action().invoice_filters == gui_app.invoice_filters
    finally:
        gui_app.browser_controller = None


def test_start_warns_when_masa_limits_date_range(gui_app, monkeypatch):
    """Masa Pajak Januari with a December date range would return nothing."""
    import src.gui.app as app_module

    monkeypatch.setattr(app_module.threading, "Thread", lambda *a, **k: MagicMock())
    notifications = gui_app.notifications
    gui_app.notifications = MagicMock()
    gui_app.browser_controller = MagicMock(is_running=True)
    gui_app.masa_filter_check.toggle()  # Masa Pajak is off by default
    gui_app.bulan_var.set("Januari")
    gui_app.tahun_var.set("2026")
    gui_app.tanggal_dari_entry.insert(0, "10-12-2026")
    try:
        gui_app.start_process()
        message = gui_app.notifications.warning.call_args[0][0]
        assert "Januari 2026" in message
    finally:
        gui_app.masa_filter_check.toggle()
        gui_app.notifications = notifications
        gui_app.tanggal_dari_entry.delete(0, "end")
        gui_app.browser_controller = None
        gui_app._finish_process("")
