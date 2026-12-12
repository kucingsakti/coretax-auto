"""Main window layout at its minimum size (900x600): key controls reachable without scrolling."""
import threading
import time

from src import __version__


def pump(app, until, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.update()
        if until():
            return True
        time.sleep(0.02)
    return until()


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
