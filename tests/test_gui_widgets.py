"""Shared GUI widgets: browser status, collapsible log, action labels."""
import pytest

from src.models.enums import ActionType

ctk = pytest.importorskip("customtkinter")

from src.gui.widgets import (  # noqa: E402
    ACTION_LABELS,
    DATA_ACTIONS,
    DOWNLOAD_ACTIONS,
    UPLOAD_ACTIONS,
    BrowserStatus,
    CollapsibleLog,
)

EXTRACT_ACTIONS = set(ActionType) - {ActionType.CEK_NIK_NPWP, ActionType.CEK_IMPORT_CORETAX}


@pytest.fixture
def root(gui_app):
    """A throwaway frame inside the shared app window."""
    frame = ctk.CTkFrame(gui_app)
    yield frame
    frame.destroy()


def test_action_groups_cover_all_actions():
    assert set(DOWNLOAD_ACTIONS) | set(DATA_ACTIONS) | set(UPLOAD_ACTIONS) == EXTRACT_ACTIONS
    assert not set(DOWNLOAD_ACTIONS) & set(DATA_ACTIONS)
    assert not (set(DOWNLOAD_ACTIONS) | set(DATA_ACTIONS)) & set(UPLOAD_ACTIONS)
    assert set(ACTION_LABELS) == EXTRACT_ACTIONS


def test_browser_status_texts(root):
    status = BrowserStatus(root)
    status.set_state("idle")
    assert status.cget("text") == "● Browser tidak aktif"
    status.set_state("launching")
    assert status.cget("text") == "● Meluncurkan browser…"
    assert status.state == "launching"
    status.set_state("ready", "Default")
    assert status.cget("text") == "● Browser aktif · akun Default"
    status.set_state("ready")
    assert status.cget("text") == "● Browser aktif"


def test_log_append_skips_consecutive_duplicates(root):
    log_panel = CollapsibleLog(root)
    for msg in ("a", "a", "b"):
        log_panel.append(msg)
    assert log_panel.textbox.get("1.0", "end-1c") == "a\nb\n"


def test_log_preview_truncates_long_line(root):
    log_panel = CollapsibleLog(root)
    log_panel.append("x" * 500)
    preview = log_panel.preview_label.cget("text")
    assert len(preview) <= 120
    assert preview.endswith("…")


def test_log_toggle(root):
    log_panel = CollapsibleLog(root)
    root.place(x=0, y=0, relwidth=1, relheight=1)
    log_panel.pack(fill="both", expand=True)
    root.update()
    assert log_panel.expanded is False
    assert not log_panel.textbox.winfo_ismapped()
    assert log_panel.toggle_button.cget("text") == "Tampilkan Log"

    log_panel.toggle()
    root.update()
    assert log_panel.expanded is True
    assert log_panel.textbox.winfo_ismapped()
    assert log_panel.toggle_button.cget("text") == "Sembunyikan Log"
    log_panel.destroy()
