"""Main window layout at its minimum size (900x600): key controls reachable without scrolling."""
import threading
import time

from src import __version__
from src.models.enums import ActionType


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
        gui_app._set_browser_state("ready")
        assert [b.cget("text") for b in launch_buttons(gui_app)] == ["Tutup Browser"] * 3
        assert [b.cget("state") for b in launch_buttons(gui_app)] == ["normal"] * 3
        assert [b.cget("state") for b in start_buttons(gui_app)] == ["normal"] * 3
        assert "· akun" in gui_app.browser_status.cget("text")
    finally:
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
    from src.gui.widgets import DATA_ACTIONS, DOWNLOAD_ACTIONS

    try:
        for action in DOWNLOAD_ACTIONS + DATA_ACTIONS:
            gui_app.action_var.set(action.value)
            gui_app._refresh_mode_visibility()
            chosen = next(a for a in ActionType if a.value == gui_app.action_var.get())
            assert chosen is action
        # every radio stores an ActionType value, never its display label
        values = {r.cget("value") for r in gui_app.action_radios}
        assert values == {a.value for a in DOWNLOAD_ACTIONS + DATA_ACTIONS}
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
    gui_app.process_running = True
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
        gui_app.process_running = True
        gui_app._finish_import_process()
        assert gui_app.process_running is False
        assert gui_app.stop_import_btn.cget("state") == "disabled"
        assert gui_app.start_import_btn.cget("state") == "disabled"

        gui_app.import_mode_var.set("offline")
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
        gui_app.process_running = True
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
