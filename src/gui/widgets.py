"""Reusable widgets for the CoreTax Auto window."""
from tkinter import ttk
from typing import Optional

import customtkinter as ctk

from src.models.enums import ActionType

# Extract-tab actions. The radio buttons store ActionType.value (create_action()
# matches on it); these are only the texts shown to the user.
DOWNLOAD_ACTIONS = (
    ActionType.DOWNLOAD_PDF,
    ActionType.DOWNLOAD_XLSX,
    ActionType.DOWNLOAD_XML_MONITORING,
)
DATA_ACTIONS = (
    ActionType.GET_DATA_XLSX,
    ActionType.GET_DETAIL_DATA_XLSX,
    ActionType.GET_DATA_JSON,
    ActionType.GET_DETAIL_DATA_JSON,
)
UPLOAD_ACTIONS = (
    ActionType.UPLOAD_FAKTUR_PREVIEW,
    ActionType.UPLOAD_FAKTUR,
)
ACTION_LABELS = {
    ActionType.DOWNLOAD_PDF: "Download PDF",
    ActionType.DOWNLOAD_XLSX: "Download XLSX (Ekspor Excel)",
    ActionType.DOWNLOAD_XML_MONITORING: "Download XML Monitoring",
    ActionType.GET_DATA_XLSX: "Ambil Data (XLSX)",
    ActionType.GET_DETAIL_DATA_XLSX: "Ambil Detail Data (XLSX)",
    ActionType.GET_DATA_JSON: "Ambil Data (JSON)",
    ActionType.GET_DETAIL_DATA_JSON: "Ambil Detail Data (JSON)",
    ActionType.UPLOAD_FAKTUR_PREVIEW: "Pratinjau Upload Faktur",
    ActionType.UPLOAD_FAKTUR: "Upload Faktur (tanda tangan)",
}

COLOR_GREEN = "#2B7A0B"
COLOR_GREEN_HOVER = "#1F5A08"
COLOR_RED = "#B71C1C"
COLOR_RED_HOVER = "#8B0000"
COLOR_BLUE = "#1F6AA5"
COLOR_BLUE_HOVER = "#144870"
COLOR_MUTED = "gray60"


class BrowserStatus(ctk.CTkLabel):
    """One-line browser state shown in the header."""

    _STATES = {
        "idle": ("● Browser tidak aktif", "gray60"),
        "launching": ("● Meluncurkan browser…", "#E0A100"),
        "ready": ("● Browser aktif", "#3FB950"),
    }

    def __init__(self, master, **kwargs):
        super().__init__(master, font=ctk.CTkFont(size=12, weight="bold"), **kwargs)
        self.state = "idle"
        self.set_state("idle")

    def set_state(self, state: str, account: Optional[str] = None) -> None:
        text, color = self._STATES[state]
        if state == "ready" and account:
            text = f"{text} · akun {account}"
        self.state = state
        self.configure(text=text, text_color=color)


class CollapsibleLog(ctk.CTkFrame):
    """Log panel: a one-line preview of the latest message, expandable to the full log."""

    PREVIEW_MAX = 120

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.expanded = False

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(header, text="Log", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=(0, 10)
        )
        self.toggle_button = ctk.CTkButton(
            header,
            text="Tampilkan Log",
            width=130,
            height=26,
            fg_color="gray30",
            hover_color="gray25",
            command=self.toggle,
        )
        self.toggle_button.pack(side="right")
        self.preview_label = ctk.CTkLabel(
            header, text="", anchor="w", text_color=COLOR_MUTED, font=ctk.CTkFont(size=11)
        )
        self.preview_label.pack(side="left", fill="x", expand=True)

        self.textbox = ctk.CTkTextbox(
            self, font=ctk.CTkFont(family="Consolas", size=11), height=140
        )

    def append(self, message: str) -> None:
        last = self.textbox.get("end-2l", "end-1l").strip()
        if last == message:
            return
        self.textbox.insert("end", f"{message}\n")
        self.textbox.see("end")
        preview = message.splitlines()[0] if message else ""
        if len(preview) > self.PREVIEW_MAX:
            preview = preview[: self.PREVIEW_MAX - 1] + "…"
        self.preview_label.configure(text=preview)

    def toggle(self) -> None:
        self.expanded = not self.expanded
        if self.expanded:
            self.textbox.pack(fill="both", expand=True, padx=12, pady=(0, 10))
            self.toggle_button.configure(text="Sembunyikan Log")
        else:
            self.textbox.pack_forget()
            self.toggle_button.configure(text="Tampilkan Log")


def make_action_bar(parent) -> ctk.CTkFrame:
    """Frame pinned to the bottom of `parent`. Pack it before the scrollable content."""
    bar = ctk.CTkFrame(parent)
    bar.pack(side="bottom", fill="x", padx=5, pady=(5, 5))
    return bar


def style_treeviews() -> None:
    """Dark ttk styling shared by every Treeview and its scrollbar."""
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(
        "Treeview",
        background="#2b2b2b",
        foreground="#e6e6e6",
        fieldbackground="#2b2b2b",
        bordercolor="#2b2b2b",
        borderwidth=0,
        rowheight=26,
    )
    style.map("Treeview", background=[("selected", COLOR_BLUE)], foreground=[("selected", "white")])
    # Drop clam's light field border around the rows
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure(
        "Treeview.Heading",
        background="#3a3f47",
        foreground="white",
        bordercolor="#2b2b2b",
        relief="flat",
        padding=(6, 4),
    )
    style.map("Treeview.Heading", background=[("active", "#4a5059")])
    style.configure(
        "Vertical.TScrollbar",
        background="#4a4a4a",
        troughcolor="#242424",
        bordercolor="#242424",
        arrowcolor="#cccccc",
        lightcolor="#4a4a4a",
        darkcolor="#4a4a4a",
    )
    style.map("Vertical.TScrollbar", background=[("active", "#5a5a5a")])
