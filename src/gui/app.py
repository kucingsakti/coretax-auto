"""GUI Application using CustomTkinter"""

import os
import queue
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

import customtkinter as ctk
import pandas as pd

from src import __version__
from src.actions.cek_import_coretax import CekImportCoreTaxAction
from src.actions.cek_nik_npwp import CekNikNpwpAction
from src.actions.download_pdf import DownloadPDFAction
from src.actions.download_xlsx import DownloadXLSXAction
from src.actions.download_xml_monitoring import DownloadXMLMonitoringAction
from src.actions.get_data import GetDataAction
from src.actions.get_detail_data import GetDetailDataAction
from src.actions.invoice_filters import SEMUA, InvoiceFilters
from src.actions.offline_bulk_rename_pdf import OfflineBulkRenamePDFAction
from src.actions.upload_faktur import UploadFakturAction
from src.core.browser_controller import BrowserController
from src.core.config import ConfigSaveRefused, config, normalize_version_main
from src.gui.notifications import ButtonConfig, NotificationManager
from src.gui.widgets import (
    ACTION_LABELS,
    COLOR_BLUE,
    COLOR_BLUE_HOVER,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_RED,
    COLOR_MUTED,
    COLOR_RED_HOVER,
    DATA_ACTIONS,
    DOWNLOAD_ACTIONS,
    UPLOAD_ACTIONS,
    BrowserStatus,
    CollapsibleLog,
    make_action_bar,
    style_treeviews,
)
from src.models.enums import ActionType, AppState, TaxType
from src.utils.excel_io import cell_to_text, read_excel_text
from src.utils.logger import log
from src.utils.xml_parser import parse_xml_errors


class CoreTaxAutoGUI(ctk.CTk):
    """Main GUI Application"""

    UI_POLL_MS = 50
    STATUS_MAX = 110

    @property
    def process_running(self) -> bool:
        return self.running_process is not None

    def _refuse_if_busy(self) -> bool:
        """True (and tell the user) when another process is already running."""
        if self.running_process is None:
            return False
        message = "Proses lain masih berjalan. Hentikan atau tunggu sampai selesai."
        self.add_log(message)
        self.notifications.warning(message)
        return True

    @classmethod
    def _one_line(cls, message: str) -> str:
        """First line of `message`, shortened for a one-line status label."""
        line = (message or "").strip().splitlines()[0] if (message or "").strip() else ""
        if len(line) > cls.STATUS_MAX:
            line = line[: cls.STATUS_MAX - 1] + "…"
        return line

    def __init__(self):
        """Initialize GUI"""
        super().__init__()

        # Configure window with version
        self.title(f"CoreTax Auto v{__version__}")
        self.geometry("1000x720")
        self.minsize(900, 600)

        # Set theme
        ctk.set_appearance_mode(config.get("app.appearance", "dark"))
        ctk.set_default_color_theme(config.get("app.theme", "blue"))

        # Application state
        self.app_state = AppState.IDLE
        self.browser_controller: Optional[BrowserController] = None
        self.selected_tax_type: Optional[TaxType] = None
        self.selected_action: Optional[ActionType] = None
        # Masa Pajak / Tanggal Faktur of the running process, set by start_process
        self.invoice_filters = InvoiceFilters()

        # Control flags
        self.browser_running = False
        # Which process is running: None, "extract", "nik" or "import"
        self.running_process: Optional[str] = None
        self.stop_process_requested = False
        self.current_action = None
        # Account the open browser was launched with (shown in the header)
        self.browser_account: Optional[str] = None

        # NIK NPWP data storage
        self.nik_npwp_data = []

        # Widget changes requested by worker threads, applied on the main thread
        self._ui_calls: "queue.SimpleQueue[Callable[[], None]]" = queue.SimpleQueue()
        self._ui_poll_id = self.after(self.UI_POLL_MS, self._drain_ui_calls)

        # Create UI
        self.create_widgets()

        # Initialize notification system (Requirements: 4.3)
        self.notifications = NotificationManager.get_instance(self)

        log.info("GUI initialized")

        # Load settings tab content
        self.load_settings_ui()

        if config.load_error:
            message = (
                "config/settings.yaml tidak bisa dibaca, aplikasi memakai pengaturan bawaan. "
                f"Perbaiki file itu lalu buka ulang aplikasi. Detail: {config.load_error}"
            )
            self.add_log(message)
            self.notifications.warning(message)

        # Auto-check for updates after 2 seconds (silent mode)
        self.after(2000, lambda: self.check_update(silent=True))

    def create_widgets(self):
        """Create all GUI widgets with tab-based layout"""

        # Main container
        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=12, pady=(8, 12))

        # Header: title, browser state, update check
        header_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 4))

        title_label = ctk.CTkLabel(
            header_frame, text="CoreTax Auto", font=ctk.CTkFont(size=20, weight="bold")
        )
        title_label.pack(side="left")

        ctk.CTkLabel(
            header_frame,
            text=f"v{__version__}",
            font=ctk.CTkFont(size=11),
            text_color="gray60",
        ).pack(side="left", padx=(6, 20), pady=(6, 0))

        self.browser_status = BrowserStatus(header_frame)
        self.browser_status.pack(side="left")

        self.update_btn = ctk.CTkButton(
            header_frame,
            text="🔄 Cek Pembaruan",
            command=self.check_update,
            width=140,
            height=30,
            font=ctk.CTkFont(size=12),
            fg_color="gray30",
            hover_color="gray25",
        )
        self.update_btn.pack(side="right")

        # Log panel pinned to the bottom, packed before the tabs so it is never pushed off
        self.log_panel = CollapsibleLog(main_frame)
        self.log_panel.pack(side="bottom", fill="x", pady=(8, 0))
        self.log_text = self.log_panel.textbox

        # Create TabView
        self.tabview = ctk.CTkTabview(main_frame)
        self.tabview.pack(fill="both", expand=True)

        # Add tabs
        self.tabview.add("Ekstrak Data CoreTax")
        self.tabview.add("Cek NIK NPWP")
        self.tabview.add("Cek Import CoreTax")
        self.tabview.add("XML Parser")
        self.tabview.add("Settings")

        style_treeviews()

        # Create content for each tab
        self.create_coretax_tab()
        self.create_nik_npwp_tab()
        self.create_cek_import_tab()
        self.create_xml_parser_tab()
        self.create_settings_tab()

        # Start every tab from one consistent browser state
        self._set_browser_state("idle")

    def _filter_checkbox(self, parent, text: str, variable) -> ctk.CTkCheckBox:
        """A section title that turns its filter on and off."""
        check = ctk.CTkCheckBox(
            parent,
            text=text,
            variable=variable,
            command=self._update_filter_inputs,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        check.pack(anchor="w", padx=20, pady=(14, 6))
        return check

    def _update_filter_inputs(self):
        """Grey out the inputs of an unchecked filter."""
        if not hasattr(self, "tanggal_sampai_entry"):
            return
        masa = "normal" if self.masa_filter_var.get() else "disabled"
        tanggal = "normal" if self.tanggal_filter_var.get() else "disabled"
        self.bulan_dropdown.configure(state=masa)
        self.tahun_dropdown.configure(state=masa)
        self.tanggal_dari_entry.configure(state=tanggal)
        self.tanggal_sampai_entry.configure(state=tanggal)

    def _section_label(self, parent, text: str) -> ctk.CTkLabel:
        label = ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=14, weight="bold"))
        label.pack(anchor="w", padx=20, pady=(14, 6))
        return label

    def create_coretax_tab(self):
        """Create CoreTax data extraction tab"""
        tab = self.tabview.tab("Ekstrak Data CoreTax")

        # Action bar first, pinned to the bottom so it never scrolls away
        bar = make_action_bar(tab)
        bar_buttons = ctk.CTkFrame(bar, fg_color="transparent")
        bar_buttons.pack(fill="x", padx=15, pady=(12, 6))

        self.use_proxy_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            bar_buttons,
            text="Gunakan proxy",
            variable=self.use_proxy_var,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 15))

        self.launch_button = ctk.CTkButton(
            bar_buttons,
            text="Buka Browser",
            command=self.toggle_browser,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
        )
        self.launch_button.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.start_button = ctk.CTkButton(
            bar_buttons,
            text="Mulai Proses",
            command=self.toggle_process,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_BLUE,
            hover_color=COLOR_BLUE_HOVER,
            state="disabled",
        )
        self.start_button.pack(side="left", fill="x", expand=True)

        self.progress_bar = ctk.CTkProgressBar(bar)
        self.progress_bar.pack(fill="x", padx=15, pady=(4, 2))
        self.progress_bar.set(0)

        self.progress_label = ctk.CTkLabel(
            bar, text="Siap untuk memulai...", font=ctk.CTkFont(size=12), anchor="w"
        )
        self.progress_label.pack(fill="x", padx=15, pady=(0, 8))

        # Scrollable form above the bar
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=(5, 0))

        settings_frame = ctk.CTkFrame(scrollable_container)
        settings_frame.pack(fill="x", pady=(0, 10))

        # Tax type
        self._section_label(settings_frame, "Tipe Pajak")
        self.tax_type_var = ctk.StringVar(value=TaxType.PAJAK_KELUARAN.value)
        tax_type_radio_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        tax_type_radio_frame.pack(fill="x", padx=20)
        for tax_type in TaxType:
            ctk.CTkRadioButton(
                tax_type_radio_frame,
                text=tax_type.value,
                variable=self.tax_type_var,
                value=tax_type.value,
                font=ctk.CTkFont(size=12),
            ).pack(side="left", padx=(0, 20))

        # Tax period; an unchecked filter means "Semua"
        self.masa_filter_var = ctk.BooleanVar(value=False)
        self.masa_filter_check = self._filter_checkbox(settings_frame, "Masa Pajak", self.masa_filter_var)
        masa_pajak_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        masa_pajak_frame.pack(fill="x", padx=20)

        self.bulan_options = [
            "Januari", "Februari", "Maret", "April", "Mei", "Juni",
            "Juli", "Agustus", "September", "Oktober", "November", "Desember",
        ]
        # "Semua" clears CoreTax's period filter; Cek Import keeps bulan_options
        self.filter_bulan_options = [SEMUA, *self.bulan_options]
        self.bulan_var = ctk.StringVar(value=self.bulan_options[0])
        self.bulan_dropdown = ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.filter_bulan_options,
            variable=self.bulan_var,
            width=130,
            font=ctk.CTkFont(size=12),
        )
        self.bulan_dropdown.pack(side="left", padx=(0, 10))

        current_year = datetime.now().year
        self.tahun_options = [
            str(year) for year in range(current_year, current_year - 5, -1)
        ]
        self.filter_tahun_options = [SEMUA, *self.tahun_options]
        self.tahun_var = ctk.StringVar(value=str(current_year))
        self.tahun_dropdown = ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.filter_tahun_options,
            variable=self.tahun_var,
            width=90,
            font=ctk.CTkFont(size=12),
        )
        self.tahun_dropdown.pack(side="left")

        # Tax invoice date range; one filled date is a one-day range
        self.tanggal_filter_var = ctk.BooleanVar(value=True)
        self.tanggal_filter_check = self._filter_checkbox(
            settings_frame, "Tanggal Faktur Pajak", self.tanggal_filter_var
        )
        tanggal_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        tanggal_frame.pack(fill="x", padx=20)
        ctk.CTkLabel(tanggal_frame, text="Dari", font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 6)
        )
        self.tanggal_dari_entry = ctk.CTkEntry(
            tanggal_frame, width=120, placeholder_text="dd-mm-yyyy"
        )
        self.tanggal_dari_entry.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(tanggal_frame, text="Sampai", font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 6)
        )
        self.tanggal_sampai_entry = ctk.CTkEntry(
            tanggal_frame, width=120, placeholder_text="dd-mm-yyyy"
        )
        self.tanggal_sampai_entry.pack(side="left")
        self._update_filter_inputs()

        # Action, grouped. Radios store ActionType.value; only the text is translated.
        self._section_label(settings_frame, "Aksi")
        self.action_var = ctk.StringVar(value=ActionType.DOWNLOAD_PDF.value)
        self.action_radios = []
        action_columns = ctk.CTkFrame(settings_frame, fg_color="transparent")
        action_columns.pack(fill="x", padx=20)
        for title, actions in (
            ("Download dokumen", DOWNLOAD_ACTIONS),
            ("Ambil data faktur", DATA_ACTIONS),
            ("Upload faktur", UPLOAD_ACTIONS),
        ):
            column = ctk.CTkFrame(action_columns, fg_color="transparent")
            column.pack(side="left", fill="both", expand=True, anchor="n")
            ctk.CTkLabel(
                column, text=title, font=ctk.CTkFont(size=12), text_color=COLOR_MUTED
            ).pack(anchor="w", pady=(0, 4))
            for action in actions:
                radio = ctk.CTkRadioButton(
                    column,
                    text=ACTION_LABELS[action],
                    variable=self.action_var,
                    value=action.value,
                    font=ctk.CTkFont(size=12),
                    command=self._refresh_mode_visibility,
                )
                radio.pack(anchor="w", pady=3)
                self.action_radios.append(radio)

        # Download mode: only used by the download actions
        self.mode_var = ctk.StringVar(value="auto")
        self.mode_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        ctk.CTkLabel(
            self.mode_frame, text="Mode Download", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", pady=(14, 6))
        mode_radios = ctk.CTkFrame(self.mode_frame, fg_color="transparent")
        mode_radios.pack(fill="x")
        ctk.CTkRadioButton(
            mode_radios,
            text="Otomatis penuh",
            variable=self.mode_var,
            value="auto",
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 20))
        ctk.CTkRadioButton(
            mode_radios,
            text="Manual (pantau klik)",
            variable=self.mode_var,
            value="manual",
            font=ctk.CTkFont(size=12),
        ).pack(side="left")
        self._refresh_mode_visibility()

    def _refresh_mode_visibility(self) -> None:
        """Show 'Mode Download' only for actions that take a download mode."""
        selected = next(
            (a for a in ActionType if a.value == self.action_var.get()), None
        )
        if selected in DOWNLOAD_ACTIONS:
            self.mode_frame.pack(fill="x", padx=20, pady=(0, 16))
        else:
            self.mode_frame.pack_forget()

    def create_nik_npwp_tab(self):
        """Create NIK NPWP management tab"""
        tab = self.tabview.tab("Cek NIK NPWP")

        # Action bar pinned to the bottom
        bar = make_action_bar(tab)
        bar_buttons = ctk.CTkFrame(bar, fg_color="transparent")
        bar_buttons.pack(fill="x", padx=15, pady=(12, 4))

        self.use_proxy_var_nik = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            bar_buttons,
            text="Gunakan proxy",
            variable=self.use_proxy_var_nik,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 15))

        self.launch_button_nik = ctk.CTkButton(
            bar_buttons,
            text="Buka Browser",
            command=self.toggle_browser_nik,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
        )
        self.launch_button_nik.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.start_validation_button = ctk.CTkButton(
            bar_buttons,
            text="Mulai Validasi",
            command=self.start_nik_npwp_validation,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_BLUE,
            hover_color=COLOR_BLUE_HOVER,
            state="disabled",
        )
        self.start_validation_button.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.stop_validation_button = ctk.CTkButton(
            bar_buttons,
            text="Hentikan",
            command=self.stop_nik_npwp_validation,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            width=110,
            fg_color=COLOR_RED,
            hover_color=COLOR_RED_HOVER,
            state="disabled",
        )
        self.stop_validation_button.pack(side="left")

        self.nik_npwp_status = ctk.CTkLabel(
            bar,
            text="Belum ada data. Impor dari Excel atau tambah manual.",
            font=ctk.CTkFont(size=12),
            text_color="gray",
            anchor="w",
        )
        self.nik_npwp_status.pack(fill="x", padx=15, pady=(0, 8))

        # Scrollable content
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=(5, 0))

        input_frame = ctk.CTkFrame(scrollable_container)
        input_frame.pack(fill="x", pady=(0, 10))
        self._section_label(input_frame, "Input NIK dan NPWP")

        import_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        import_frame.pack(fill="x", padx=20, pady=(0, 10))
        ctk.CTkButton(
            import_frame,
            text="📁 Impor dari Excel",
            command=self.import_excel,
            font=ctk.CTkFont(size=13),
            height=34,
            fg_color=COLOR_BLUE,
            hover_color=COLOR_BLUE_HOVER,
        ).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            import_frame,
            text="Format Excel: kolom 'NIK' dan 'NPWP'",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        ).pack(side="left")

        manual_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        manual_frame.pack(fill="x", padx=20, pady=(0, 15))
        ctk.CTkLabel(manual_frame, text="NIK:", font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 5)
        )
        self.nik_entry = ctk.CTkEntry(
            manual_frame, placeholder_text="16 digit", width=200, font=ctk.CTkFont(size=12)
        )
        self.nik_entry.pack(side="left", padx=(0, 15))
        ctk.CTkLabel(manual_frame, text="NPWP:", font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 5)
        )
        self.npwp_entry = ctk.CTkEntry(
            manual_frame, placeholder_text="15 digit", width=200, font=ctk.CTkFont(size=12)
        )
        self.npwp_entry.pack(side="left", padx=(0, 15))
        ctk.CTkButton(
            manual_frame,
            text="➕ Tambah",
            command=self.add_nik_npwp,
            font=ctk.CTkFont(size=12),
            width=100,
            height=32,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
        ).pack(side="left")

        # Table with its own actions in the header
        table_frame = ctk.CTkFrame(scrollable_container)
        table_frame.pack(fill="both", expand=True, pady=(0, 10))

        table_header = ctk.CTkFrame(table_frame, fg_color="transparent")
        table_header.pack(fill="x", padx=20, pady=(15, 8))
        ctk.CTkLabel(
            table_header, text="Data NIK dan NPWP", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        ctk.CTkButton(
            table_header,
            text="🗑️ Hapus Data",
            command=self.clear_nik_npwp_data,
            width=120,
            fg_color=COLOR_RED,
            hover_color=COLOR_RED_HOVER,
        ).pack(side="right")
        self.export_button = ctk.CTkButton(
            table_header,
            text="💾 Ekspor XLSX",
            command=self.export_to_xlsx,
            width=120,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
        )
        self.export_button.pack(side="right", padx=(0, 10))

        tree_container = ctk.CTkFrame(table_frame)
        tree_container.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        self.tree = ttk.Treeview(
            tree_container,
            columns=("No", "NIK", "NPWP", "Nama", "Status WP", "Status"),
            show="headings",
            height=10,
        )
        for column, width, anchor in (
            ("No", 50, "center"),
            ("NIK", 150, "center"),
            ("NPWP", 150, "center"),
            ("Nama", 250, "w"),
            ("Status WP", 100, "center"),
            ("Status", 100, "center"),
        ):
            self.tree.heading(column, text=column)
            self.tree.column(column, width=width, anchor=anchor)

        # Row colours per status: "Invalid" = not registered in CoreTax,
        # "Error" = could not be checked (re-validated on the next run)
        self.tree.tag_configure("Invalid", foreground="#FF6B6B")
        self.tree.tag_configure("Error", foreground="#FFA726")

        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def create_xml_parser_tab(self):
        """Create XML Parser tab"""
        tab = self.tabview.tab("XML Parser")

        # Scrollable container
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=5)

        # --- File Selection Section ---
        files_frame = ctk.CTkFrame(scrollable_container)
        files_frame.pack(fill="x", pady=(0, 10))

        files_title = ctk.CTkLabel(
            files_frame, text="Berkas Masukan", font=ctk.CTkFont(size=14, weight="bold")
        )
        files_title.pack(anchor="w", padx=20, pady=(15, 10))

        # Excel File Selection
        excel_frame = ctk.CTkFrame(files_frame, fg_color="transparent")
        excel_frame.pack(fill="x", padx=20, pady=(0, 10))

        ctk.CTkLabel(excel_frame, text="Excel Error:", width=120, anchor="w").pack(
            side="left"
        )
        self.excel_path_entry = ctk.CTkEntry(excel_frame, width=400)
        self.excel_path_entry.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            excel_frame, text="Pilih Berkas…", width=110, command=self.select_excel_file
        ).pack(side="left")

        # XML File Selection
        xml_frame = ctk.CTkFrame(files_frame, fg_color="transparent")
        xml_frame.pack(fill="x", padx=20, pady=(0, 15))

        ctk.CTkLabel(xml_frame, text="XML CoreTax:", width=120, anchor="w").pack(
            side="left"
        )
        self.xml_path_entry = ctk.CTkEntry(xml_frame, width=400)
        self.xml_path_entry.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            xml_frame, text="Pilih Berkas…", width=110, command=self.select_xml_file
        ).pack(side="left")

        # --- Action Section ---
        action_frame = ctk.CTkFrame(scrollable_container)
        action_frame.pack(fill="x", pady=(0, 10))

        self.parse_btn = ctk.CTkButton(
            action_frame,
            text="🔍 Proses XML",
            command=self.run_xml_parsing,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            fg_color="#1f6aa5",
            hover_color="#144870",
        )
        self.parse_btn.pack(fill="x", padx=20, pady=20)

        # --- Result Section ---
        result_frame = ctk.CTkFrame(scrollable_container)
        result_frame.pack(fill="both", expand=True, pady=(0, 10))

        result_header = ctk.CTkFrame(result_frame, fg_color="transparent")
        result_header.pack(fill="x", padx=20, pady=(15, 10))

        ctk.CTkLabel(
            result_header,
            text="Hasil Parsing",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")

        # Export Buttons
        export_btn_frame = ctk.CTkFrame(result_header, fg_color="transparent")
        export_btn_frame.pack(side="right")

        self.copy_btn = ctk.CTkButton(
            export_btn_frame,
            text="📋 Salin Tabel",
            width=110,
            command=self.copy_xml_results,
            fg_color="gray30",
            hover_color="gray25",
            state="disabled",
        )
        self.copy_btn.pack(side="left", padx=(0, 10))

        self.export_xml_btn = ctk.CTkButton(
            export_btn_frame,
            text="💾 Ekspor Excel",
            width=110,
            command=self.export_xml_results,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
            state="disabled",
        )
        self.export_xml_btn.pack(side="left")

        # Result Treeview
        tree_container = ctk.CTkFrame(result_frame)
        tree_container.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        # Define styles if not already done in other tab (shared style mostly works)
        # Using same style as NIK tab

        self.xml_tree = ttk.Treeview(
            tree_container,
            columns=("LineNo", "BuyerIDTKU", "RefDesc", "Keterangan"),
            show="headings",
            height=15,
        )

        self.xml_tree.heading("LineNo", text="Line No")
        self.xml_tree.heading("BuyerIDTKU", text="BuyerIDTKU")
        self.xml_tree.heading("RefDesc", text="RefDesc")
        self.xml_tree.heading("Keterangan", text="Keterangan")

        self.xml_tree.column("LineNo", width=80, anchor="center")
        self.xml_tree.column("BuyerIDTKU", width=200, anchor="center")
        self.xml_tree.column("RefDesc", width=150, anchor="center")
        self.xml_tree.column("Keterangan", width=250, anchor="w")

        scrollbar = ttk.Scrollbar(
            tree_container, orient="vertical", command=self.xml_tree.yview
        )
        self.xml_tree.configure(yscrollcommand=scrollbar.set)

        self.xml_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.parsed_data = []  # Store data for export

    def select_excel_file(self):
        filename = filedialog.askopenfilename(
            title="Pilih File Excel Error", filetypes=[("Excel Files", "*.xlsx *.xls")]
        )
        if filename:
            self.excel_path_entry.delete(0, "end")
            self.excel_path_entry.insert(0, filename)

    def select_xml_file(self):
        filename = filedialog.askopenfilename(
            title="Pilih File XML CoreTax", filetypes=[("XML Files", "*.xml")]
        )
        if filename:
            self.xml_path_entry.delete(0, "end")
            self.xml_path_entry.insert(0, filename)

    def run_xml_parsing(self):
        excel_path = self.excel_path_entry.get()
        xml_path = self.xml_path_entry.get()

        if not excel_path or not xml_path:
            self.notifications.error("Harap pilih kedua file!")
            return

        self.add_log(f"Memulai parsing XML...\nExcel: {excel_path}\nXML: {xml_path}")
        self.parse_btn.configure(state="disabled", text="Memproses…")

        # Run in thread to not freeze UI
        threading.Thread(
            target=self._parsing_process, args=(excel_path, xml_path)
        ).start()

    def _parsing_process(self, excel_path, xml_path):
        try:
            results = parse_xml_errors(excel_path, xml_path)

            # Update UI in main thread
            self.after(0, lambda: self._update_xml_ui(results))

        except Exception as e:
            msg = str(e)
            self.after(0, lambda m=msg: self.notifications.error(f"Error parsing: {m}"))
            self.after(0, lambda m=msg: self.add_log(f"Error parsing: {m}"))
        finally:
            self.after(
                0,
                lambda: self.parse_btn.configure(state="normal", text="🔍 Proses XML"),
            )

    def _update_xml_ui(self, results):
        # Clear existing
        for item in self.xml_tree.get_children():
            self.xml_tree.delete(item)

        self.parsed_data = results

        if not results:
            self.notifications.warning(
                "Tidak ditemukan data yang cocok or error during parsing."
            )
            self.add_log("Parsing selesai. Tidak ada data yang ditemukan.")
            self.copy_btn.configure(state="disabled")
            self.export_xml_btn.configure(state="disabled")
            return

        for row in results:
            self.xml_tree.insert(
                "",
                "end",
                values=(
                    row.get("Line No"),
                    row.get("BuyerIDTKU"),
                    row.get("RefDesc"),
                    row.get("Keterangan"),
                ),
            )

        self.add_log(f"Parsing selesai. Ditemukan {len(results)} baris data.")
        self.notifications.success(f"Berhasil memparsing {len(results)} data!")
        self.copy_btn.configure(state="normal")
        self.export_xml_btn.configure(state="normal")

    def copy_xml_results(self):
        if not self.parsed_data:
            return

        try:
            df = pd.DataFrame(self.parsed_data)
            df.to_clipboard(index=False, sep="\t")
            self.notifications.success("Data berhasil disalin ke clipboard!")
        except Exception as e:
            self.notifications.error(f"Gagal menyalin: {str(e)}")

    def export_xml_results(self):
        if not self.parsed_data:
            return

        filename = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel file", "*.xlsx")],
            title="Simpan Hasil Parsing",
        )

        if filename:
            try:
                df = pd.DataFrame(self.parsed_data)
                df.to_excel(filename, index=False)
                self.notifications.success(f"Data berhasil diexport ke {filename}")
                self.add_log(f"Data exported to {filename}")
            except Exception as e:
                self.notifications.error(f"Gagal export: {str(e)}")

    def create_cek_import_tab(self):
        """Create Cek Import CoreTax tab"""
        tab = self.tabview.tab("Cek Import CoreTax")

        # Action bar pinned to the bottom
        bar = make_action_bar(tab)
        bar_buttons = ctk.CTkFrame(bar, fg_color="transparent")
        bar_buttons.pack(fill="x", padx=15, pady=12)

        self.use_proxy_import_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            bar_buttons,
            text="Gunakan proxy",
            variable=self.use_proxy_import_var,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 15))

        self.launch_import_btn = ctk.CTkButton(
            bar_buttons,
            text="Buka Browser",
            command=self.toggle_browser_import,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
        )
        self.launch_import_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.start_import_btn = ctk.CTkButton(
            bar_buttons,
            text="Mulai Proses",
            command=self.start_import_process,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            fg_color=COLOR_BLUE,
            hover_color=COLOR_BLUE_HOVER,
            state="disabled",
        )
        self.start_import_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.stop_import_btn = ctk.CTkButton(
            bar_buttons,
            text="Hentikan",
            command=self.stop_import_process,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=38,
            width=110,
            fg_color=COLOR_RED,
            hover_color=COLOR_RED_HOVER,
            state="disabled",
        )
        self.stop_import_btn.pack(side="left", padx=(0, 8))

        self.download_pdf_import_btn = ctk.CTkButton(
            bar_buttons,
            text="Download PDF",
            command=self.download_pdf_import,
            height=38,
            width=130,
            fg_color="gray30",
            hover_color="gray25",
        )
        self.download_pdf_import_btn.pack(side="left")

        # Scrollable content
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=(5, 0))

        config_frame = ctk.CTkFrame(scrollable_container)
        config_frame.pack(fill="x", pady=(0, 10))

        self._section_label(config_frame, "Tipe Pajak")
        self.import_tax_type_var = ctk.StringVar(value=TaxType.PAJAK_KELUARAN.value)
        tax_radios = ctk.CTkFrame(config_frame, fg_color="transparent")
        tax_radios.pack(fill="x", padx=20)
        for tax_type in TaxType:
            ctk.CTkRadioButton(
                tax_radios,
                text=tax_type.value,
                variable=self.import_tax_type_var,
                value=tax_type.value,
                font=ctk.CTkFont(size=12),
            ).pack(side="left", padx=(0, 20))

        self._section_label(config_frame, "Masa Pajak")
        masa_pajak_frame = ctk.CTkFrame(config_frame, fg_color="transparent")
        masa_pajak_frame.pack(fill="x", padx=20)
        self.import_bulan_var = ctk.StringVar(value=self.bulan_options[0])
        ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.bulan_options,
            variable=self.import_bulan_var,
            width=130,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 10))
        self.import_tahun_var = ctk.StringVar(value=self.tahun_options[0])
        ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.tahun_options,
            variable=self.import_tahun_var,
            width=90,
            font=ctk.CTkFont(size=12),
        ).pack(side="left")

        self._section_label(config_frame, "Mode")
        self.import_mode_var = ctk.StringVar(value="auto")
        mode_radios = ctk.CTkFrame(config_frame, fg_color="transparent")
        mode_radios.pack(fill="x", padx=20, pady=(0, 16))
        for text, value in (
            ("Otomatis penuh", "auto"),
            ("Manual (pantau klik)", "manual"),
            ("Rename PDF offline (massal)", "offline"),
        ):
            ctk.CTkRadioButton(
                mode_radios,
                text=text,
                variable=self.import_mode_var,
                value=value,
                font=ctk.CTkFont(size=12),
                command=self._update_ui_after_mode_change,
            ).pack(side="left", padx=(0, 20))

        file_frame = ctk.CTkFrame(scrollable_container)
        file_frame.pack(fill="x", pady=(0, 10))

        self._section_label(file_frame, "Berkas Masukan (.xlsx / .xml)")
        input_inner_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
        input_inner_frame.pack(fill="x", padx=20)
        self.import_file_path = ctk.CTkEntry(input_inner_frame, width=420)
        self.import_file_path.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            input_inner_frame, text="Pilih Berkas…", width=110, command=self.select_import_file
        ).pack(side="left")

        self._section_label(file_frame, "Folder PDF (untuk mode offline)")
        pdf_dir_inner_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
        pdf_dir_inner_frame.pack(fill="x", padx=20, pady=(0, 16))
        self.import_pdf_dir_path = ctk.CTkEntry(pdf_dir_inner_frame, width=420)
        self.import_pdf_dir_path.pack(side="left", padx=(0, 10))
        self.select_pdf_dir_btn = ctk.CTkButton(
            pdf_dir_inner_frame, text="Pilih Folder…", width=110, command=self.select_pdf_directory
        )
        self.select_pdf_dir_btn.pack(side="left")

        # Result table with its own actions in the header
        table_frame = ctk.CTkFrame(scrollable_container)
        table_frame.pack(fill="both", expand=True)

        table_header = ctk.CTkFrame(table_frame, fg_color="transparent")
        table_header.pack(fill="x", padx=20, pady=(15, 8))
        ctk.CTkLabel(
            table_header, text="Hasil Pengecekan", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")

        self.export_import_btn = ctk.CTkButton(
            table_header,
            text="Ekspor Excel",
            width=110,
            command=self.export_import_results,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
            state="disabled",
        )
        self.export_import_btn.pack(side="right")
        self.copy_import_btn = ctk.CTkButton(
            table_header,
            text="Salin Tabel",
            width=110,
            command=self.copy_import_results,
            fg_color="gray30",
            hover_color="gray25",
            state="disabled",
        )
        self.copy_import_btn.pack(side="right", padx=(0, 10))
        self.clear_import_btn = ctk.CTkButton(
            table_header,
            text="Hapus Data",
            width=110,
            command=self.clear_import_data,
            fg_color=COLOR_RED,
            hover_color=COLOR_RED_HOVER,
            state="disabled",
        )
        self.clear_import_btn.pack(side="right", padx=(0, 10))

        tree_container = ctk.CTkFrame(table_frame)
        tree_container.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        self.import_tree = ttk.Treeview(
            tree_container,
            columns=("No", "Referensi", "Status", "Validation"),
            show="headings",
            height=10,
        )
        for column, text, width, anchor in (
            ("No", "No", 50, "center"),
            ("Referensi", "Referensi", 150, "w"),
            ("Status", "Status", 100, "center"),
            ("Validation", "Hasil Validasi", 400, "w"),
        ):
            self.import_tree.heading(column, text=text)
            self.import_tree.column(column, width=width, anchor=anchor)

        scrolly = ttk.Scrollbar(tree_container, orient="vertical", command=self.import_tree.yview)
        self.import_tree.configure(yscrollcommand=scrolly.set)
        self.import_tree.pack(side="left", fill="both", expand=True)
        scrolly.pack(side="right", fill="y")

        self.import_data = []

    def select_import_file(self):
        filename = filedialog.askopenfilename(
            title="Pilih File Data",
            filetypes=[
                ("Data Files", "*.xlsx *.xml"),
                ("Excel", "*.xlsx"),
                ("XML", "*.xml"),
            ],
        )
        if filename:
            self.import_file_path.delete(0, "end")
            self.import_file_path.insert(0, filename)
            # Auto-preview
            self.load_import_file_preview(filename)

    def select_pdf_directory(self):
        """Select directory containing PDF files for offline bulk rename"""
        directory = filedialog.askdirectory(title="Pilih Direktori PDF")
        if directory:
            self.import_pdf_dir_path.delete(0, "end")
            self.import_pdf_dir_path.insert(0, directory)

    def _update_ui_after_mode_change(self):
        """Update UI elements based on selected mode (online vs offline)"""
        if self.import_mode_var.get() == "offline":
            self.use_proxy_import_var.set(False)
        self._set_browser_state(self.browser_status.state)

        # Reload preview because parsing logic depends on mode
        self.load_import_file_preview()

    def load_import_file_preview(self, filepath=None):
        """Preview loaded file in table"""
        if not filepath:
            filepath = self.import_file_path.get()
        if not filepath:
            return

        try:
            path = Path(filepath)
            ext = path.suffix.lower()
            self.import_data = []

            if ext == ".xlsx":
                mode = self.import_mode_var.get()

                if mode == "offline":
                    try:
                        # Offline mode: header is at row 1 (index 0)
                        df = read_excel_text(filepath, sheet_name="data", header=0)
                    except ValueError:
                        self.notifications.warning(
                            "Sheet 'data' tidak ditemukan, mencoba sheet pertama..."
                        )
                        df = read_excel_text(filepath, header=0)
                else:
                    try:
                        # User specified header is at row 3 (index 2)
                        df = read_excel_text(filepath, sheet_name="Faktur", header=2)
                    except ValueError:
                        self.notifications.warning(
                            "Sheet 'Faktur' tidak ditemukan, mencoba sheet pertama..."
                        )
                        df = read_excel_text(filepath, header=2)

                ref_col = next(
                    (col for col in df.columns if "referensi" in str(col).lower()), None
                )

                if ref_col:
                    for _, row in df.iterrows():
                        ref_val = cell_to_text(row[ref_col])
                        if ref_val:
                            self.import_data.append(
                                {
                                    "referensi": ref_val,
                                    "status": "Pending",
                                    "validation_result": "-",
                                }
                            )
                else:
                    self.notifications.error(
                        "Kolom 'Referensi' tidak ditemukan di Excel"
                    )
                    return

            elif ext == ".xml":
                tree = ET.parse(filepath)
                root = tree.getroot()
                for elem in root.iter():
                    if "RefDesc" in elem.tag and elem.text:
                        self.import_data.append(
                            {
                                "referensi": elem.text.strip(),
                                "status": "Pending",
                                "validation_result": "-",
                            }
                        )

            self.refresh_import_table()
            if self.import_data:
                self.notifications.success(
                    f"Berhasil load {len(self.import_data)} baris data"
                )

        except Exception as e:
            self.notifications.error(f"Gagal load preview: {str(e)}")

    def toggle_browser_import(self):
        if not self.browser_running:
            self._launch_browser_generic(
                use_proxy=self.use_proxy_import_var.get(),
                status_callback=lambda msg, type: self.add_log(msg),
            )
        else:
            self._stop_browser_generic(
                status_callback=lambda msg, type: self.add_log(msg)
            )

    def start_import_process(self):
        if self._refuse_if_busy():
            return
        file_path = self.import_file_path.get()
        if not file_path:
            self.notifications.error("Pilih file terlebih dahulu!")
            return

        mode = self.import_mode_var.get()

        # For offline mode, check PDF directory instead of browser
        if mode == "offline":
            pdf_dir = self.import_pdf_dir_path.get()
            if not pdf_dir:
                self.notifications.error("Pilih direktori PDF terlebih dahulu!")
                return
            self._start_offline_rename_process(file_path, pdf_dir)
            return

        if not self.browser_controller or not self.browser_controller.is_running:
            self.notifications.error("Browser belum running!")
            return

        self.running_process = "import"
        self.stop_process_requested = False

        self._set_start_enabled(self.start_import_btn, False)
        self.launch_import_btn.configure(state="disabled")
        self.stop_import_btn.configure(state="normal")

        def process_thread():
            try:
                self.app_state = AppState.PROCESSING
                page = self.browser_controller.get_page()

                # Get selections
                tax_type_val = self.import_tax_type_var.get()
                tax_type = next(
                    (t for t in TaxType if t.value == tax_type_val),
                    TaxType.PAJAK_MASUKAN,
                )
                mode = self.import_mode_var.get()

                self.add_log(
                    f"Starting Import Check - Tax: {tax_type.value}, Mode: {mode}"
                )

                self.add_log(
                    f"Starting Import Check - Tax: {tax_type.value}, Mode: {mode}"
                )

                # Get Month and Year from LOCAL selection
                masa_pajak_bulan = self.import_bulan_var.get()
                masa_pajak_tahun = self.import_tahun_var.get()

                action = CekImportCoreTaxAction(
                    tax_type,
                    page,
                    file_path,
                    masa_pajak_bulan=masa_pajak_bulan,
                    masa_pajak_tahun=masa_pajak_tahun,
                )
                self.current_action = action
                self.current_action = action

                action.set_progress_callback(lambda msg, pct: self.add_log(msg))

                success = action.execute()

                if success:
                    self.import_data = action.data
                    self.run_on_ui(self.refresh_import_table)
                    self.notifications.success("Proses selesai!")
                else:
                    self.notifications.error("Proses gagal atau dihentikan.")

            except Exception as e:
                log.error(f"Import process error: {e}")
                self.notifications.error(f"Error: {e}")
            finally:
                self.run_on_ui(self._finish_import_process)

        threading.Thread(target=process_thread, daemon=True).start()

    def stop_import_process(self):
        if self.current_action:
            if hasattr(self.current_action, "set_stop_flag"):
                self.current_action.set_stop_flag(True)
            elif hasattr(self.current_action, "request_stop"):
                self.current_action.request_stop()
            self.add_log("Stopping process...")

    def _start_offline_rename_process(self, file_path: str, pdf_dir: str):
        """Start offline bulk rename PDF process"""
        self.running_process = "import"
        self.stop_process_requested = False

        self._set_start_enabled(self.start_import_btn, False)
        self.stop_import_btn.configure(state="normal")

        def process_thread():
            try:
                self.app_state = AppState.PROCESSING

                # Get selections
                tax_type_val = self.import_tax_type_var.get()
                tax_type = next(
                    (t for t in TaxType if t.value == tax_type_val),
                    TaxType.PAJAK_MASUKAN,
                )

                self.add_log(f"Starting Offline Bulk Rename - Tax: {tax_type.value}")

                action = OfflineBulkRenamePDFAction(
                    tax_type,
                    file_path,
                    pdf_dir,
                    progress_callback=lambda msg, pct: self.add_log(msg),
                )
                self.current_action = action

                success = action.execute()

                if success:
                    # Convert results to import_data format for display
                    self.import_data = []
                    for idx, result in enumerate(action.results, 1):
                        self.import_data.append(
                            {
                                "referensi": result.get("original_filename", ""),
                                "status": result.get("status", ""),
                                "validation_result": result.get("message", ""),
                            }
                        )

                    self.run_on_ui(self.refresh_import_table)
                    self.notifications.success(
                        f"Proses selesai! Renamed: {action.renamed_count}, "
                        f"Not Found: {action.not_found_count}, Errors: {action.error_count}"
                    )
                else:
                    self.notifications.error("Proses gagal atau dihentikan.")

            except Exception as e:
                log.error(f"Offline rename process error: {e}")
                self.notifications.error(f"Error: {e}")
            finally:
                self.run_on_ui(self._finish_import_process)

        threading.Thread(target=process_thread, daemon=True).start()

    def _finish_import_process(self) -> None:
        """Reset the Cek Import tab after a run ends. UI thread only."""
        if self.running_process == "import":
            self.running_process = None
            self.current_action = None
        self.stop_import_btn.configure(state="disabled")
        self._set_browser_state(self.browser_status.state)

    def download_pdf_import(self):
        """Download PDF action - only for online modes"""
        mode = self.import_mode_var.get()
        if mode == "offline":
            self.notifications.warning("Download PDF tidak tersedia di mode offline.")
            return
        # Placeholder for PDF download action
        self.notifications.info(
            "Fitur Download PDF belum diimplementasikan sepenuhnya."
        )

    def refresh_import_table(self):
        for item in self.import_tree.get_children():
            self.import_tree.delete(item)

        for i, row in enumerate(self.import_data, 1):
            ref = row.get("referensi", "")
            status = row.get("status", "")
            res = row.get("validation_result", "")
            self.import_tree.insert("", "end", values=(i, ref, status, res))

        if self.import_data:
            self.copy_import_btn.configure(state="normal")
            self.export_import_btn.configure(state="normal")
            self.clear_import_btn.configure(state="normal")
        else:
            self.copy_import_btn.configure(state="disabled")
            self.export_import_btn.configure(state="disabled")
            self.clear_import_btn.configure(state="disabled")

    def clear_import_data(self):
        """Clear all imported data"""
        if messagebox.askyesno(
            "Konfirmasi", "Apakah Anda yakin ingin menghapus semua data?"
        ):
            self.import_data = []
            self.import_file_path.delete(0, "end")
            self.refresh_import_table()
            self.notifications.success("Data berhasil dihapus")

    def copy_import_results(self):
        if not self.import_data:
            return
        try:
            df = pd.DataFrame(self.import_data)
            df.to_clipboard(index=False)
            self.notifications.success("Copied to clipboard")
        except Exception as e:
            self.notifications.error(f"Copy failed: {e}")

    def export_import_results(self):
        if not self.import_data:
            return
        filename = filedialog.asksaveasfilename(
            defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")]
        )
        if filename:
            pd.DataFrame(self.import_data).to_excel(filename, index=False)
            self.notifications.success("Export berhasil")

    def create_settings_tab(self):
        """Create Settings tab for managing CoreTax accounts and browser settings"""
        tab = self.tabview.tab("Settings")

        # Save bar pinned to the bottom
        bar = make_action_bar(tab)
        self.save_settings_btn = ctk.CTkButton(
            bar,
            text="💾 Simpan & Aktifkan",
            command=self.save_settings,
            width=180,
            height=38,
            fg_color=COLOR_GREEN,
            hover_color=COLOR_GREEN_HOVER,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.save_settings_btn.pack(side="left", padx=15, pady=12)
        ctk.CTkLabel(
            bar,
            text="Akun yang dipilih menjadi akun AKTIF untuk proses otomatisasi.",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        ).pack(side="left", padx=(0, 15))

        container = ctk.CTkScrollableFrame(tab)
        container.pack(fill="both", expand=True, padx=5, pady=(5, 0))

        self._section_label(container, "Akun CoreTax")

        account_frame = ctk.CTkFrame(container, fg_color="transparent")
        account_frame.pack(fill="x", padx=20, pady=(0, 10))
        ctk.CTkLabel(account_frame, text="Pilih Akun", font=ctk.CTkFont(size=12)).pack(
            anchor="w", pady=(0, 5)
        )
        self.account_var = ctk.StringVar()
        self.account_menu = ctk.CTkOptionMenu(
            account_frame,
            variable=self.account_var,
            values=["Default"],
            command=self.on_account_change,
            width=260,
        )
        self.account_menu.pack(side="left", padx=(0, 10))
        self.add_account_btn = ctk.CTkButton(
            account_frame,
            text="➕ Akun Baru",
            command=self.add_new_account,
            width=110,
            fg_color=COLOR_BLUE,
            hover_color=COLOR_BLUE_HOVER,
        )
        self.add_account_btn.pack(side="left")

        form_frame = ctk.CTkFrame(container, fg_color="transparent")
        form_frame.pack(fill="x", padx=20, pady=(5, 10))

        ctk.CTkLabel(
            form_frame, text="ID Pengguna (NIK/NPWP)", font=ctk.CTkFont(size=12)
        ).pack(anchor="w", pady=(0, 5))
        self.username_entry = ctk.CTkEntry(
            form_frame, width=300, placeholder_text="ID pengguna CoreTax"
        )
        self.username_entry.pack(anchor="w", pady=(0, 12))

        ctk.CTkLabel(form_frame, text="Kata Sandi", font=ctk.CTkFont(size=12)).pack(
            anchor="w", pady=(0, 5)
        )
        self.password_entry = ctk.CTkEntry(
            form_frame, width=300, placeholder_text="Kata sandi CoreTax", show="*"
        )
        self.password_entry.pack(anchor="w", pady=(0, 12))

        ctk.CTkLabel(
            form_frame, text="Kata Sandi Penanda Tangan", font=ctk.CTkFont(size=12)
        ).pack(anchor="w", pady=(0, 5))
        self.sign_pass_entry = ctk.CTkEntry(
            form_frame, width=300, placeholder_text="Untuk Upload Faktur", show="*"
        )
        self.sign_pass_entry.pack(anchor="w", pady=(0, 12))

        # Auto submit login (global, not per account)
        self.auto_submit_login_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            form_frame,
            text="Login otomatis",
            variable=self.auto_submit_login_var,
        ).pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(
            form_frame,
            text="Centang 'Saya bukan robot' lalu klik 'Masuk' otomatis setelah terverifikasi",
            font=ctk.CTkFont(size=10),
            text_color="gray",
        ).pack(anchor="w")

        # Impersonate the represented company after login (global, not per account)
        self.auto_impersonate_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            form_frame,
            text="Impersonate otomatis",
            variable=self.auto_impersonate_var,
        ).pack(anchor="w", pady=(12, 4))
        ctk.CTkLabel(
            form_frame,
            text="Setelah login, pilih akun kedua (akun perwakilan) di menu profil kanan atas",
            font=ctk.CTkFont(size=10),
            text_color="gray",
        ).pack(anchor="w")

        self._section_label(container, "Pengaturan Browser")
        browser_frame = ctk.CTkFrame(container, fg_color="transparent")
        browser_frame.pack(fill="x", padx=20, pady=(0, 15))
        ctk.CTkLabel(
            browser_frame, text="Versi Chrome (angka mayor)", font=ctk.CTkFont(size=12)
        ).pack(anchor="w", pady=(0, 5))
        self.browser_version_main_entry = ctk.CTkEntry(
            browser_frame, width=300, placeholder_text="otomatis"
        )
        self.browser_version_main_entry.pack(anchor="w", pady=(0, 4))
        ctk.CTkLabel(
            browser_frame,
            text="Kosongkan untuk mengikuti versi Chrome yang terpasang",
            font=ctk.CTkFont(size=10),
            text_color="gray",
        ).pack(anchor="w")

    def load_settings_ui(self):
        """Load credentials into UI fields"""
        try:
            accounts = config.get("coretax.accounts", [])
            selected_account = config.get("coretax.selected_account", "Default")

            if not accounts:
                # Fallback if structure is missing or empty
                accounts = [{"name": "Default", "username": "", "password": ""}]

            # Populate menu values
            account_names = [acc.get("name", "Unknown") for acc in accounts]
            self.account_menu.configure(values=account_names)

            # Select current account in menu
            if selected_account in account_names:
                self.account_menu.set(selected_account)
                self.load_account_details(selected_account)
            elif account_names:
                # Fallback to first available
                self.account_menu.set(account_names[0])
                self.load_account_details(account_names[0])

            self.auto_submit_login_var.set(
                bool(config.get("coretax.auto_submit_login", False))
            )
            self.auto_impersonate_var.set(
                bool(config.get("coretax.auto_impersonate", True))
            )

            version_main = normalize_version_main(config.get("browser.version_main"))

            self.browser_version_main_entry.delete(0, "end")
            if version_main is not None:
                self.browser_version_main_entry.insert(0, str(version_main))

            self.add_log("Pengaturan akun dimuat")
        except Exception as e:
            log.error(f"Error loading settings UI: {e}")

    def on_account_change(self, choice):
        """Handle account selection change"""
        self.load_account_details(choice)

    def add_new_account(self):
        """Add a new account via dialog"""
        dialog = ctk.CTkInputDialog(
            text="Masukkan Nama Akun Baru (contoh: PT ABC):", title="Tambah Akun"
        )
        new_name = dialog.get_input()

        if new_name and new_name.strip():
            new_name = new_name.strip()

            # Update memory
            accounts = config.get("coretax.accounts", [])

            # Check for duplicate
            if any(acc.get("name") == new_name for acc in accounts):
                self.notifications.error(f"Akun '{new_name}' sudah ada!")
                return

            accounts.append({"name": new_name, "username": "", "password": ""})
            config.set("coretax.accounts", accounts)
            config.set("coretax.selected_account", new_name)

            # Save immediately (structure only)
            try:
                config.save()
            except ConfigSaveRefused as e:
                log.error(f"New account not saved: {e}")
                self.add_log(f"Akun baru TIDAK disimpan ke file: {e}")
                self.notifications.error(f"Akun baru tidak disimpan: {e}")

            # Refresh UI
            self.load_settings_ui()
            self.notifications.success(f"Akun '{new_name}' berhasil ditambahkan!")

    def load_account_details(self, account_name):
        """Load details for a specific account into entries"""
        try:
            accounts = config.get("coretax.accounts", [])
            target_acc = next(
                (acc for acc in accounts if acc.get("name") == account_name), None
            )

            if target_acc:
                self.username_entry.delete(0, "end")
                self.username_entry.insert(0, str(target_acc.get("username", "")))

                self.password_entry.delete(0, "end")
                self.password_entry.insert(0, str(target_acc.get("password", "")))

                sign_pass = target_acc.get("sign_pass")
                self.sign_pass_entry.delete(0, "end")
                self.sign_pass_entry.insert(0, "" if sign_pass is None else str(sign_pass))
        except Exception as e:
            log.error(f"Error loading account details: {e}")

    def save_settings(self):
        """Save credentials and update active account"""
        try:
            current_account_name = self.account_menu.get()
            username = self.username_entry.get().strip()
            password = self.password_entry.get().strip()
            sign_pass = self.sign_pass_entry.get()  # a password is kept exactly as typed
            version_main_raw = self.browser_version_main_entry.get().strip()
            if not version_main_raw:
                version_main_value = None
            elif version_main_raw.isascii() and version_main_raw.isdigit():
                version_main_value = int(version_main_raw)
            else:
                self.notifications.error("Versi Chrome harus angka atau kosong (auto)")
                return

            # Update memory config
            config.set("coretax.selected_account", current_account_name)
            config.set("coretax.auto_submit_login", bool(self.auto_submit_login_var.get()))
            config.set("coretax.auto_impersonate", bool(self.auto_impersonate_var.get()))
            config.set("browser.version_main", version_main_value)

            accounts = config.get("coretax.accounts", [])
            # Find and update the specific account
            updated = False
            new_accounts = []
            for acc in accounts:
                if acc.get("name") == current_account_name:
                    acc["username"] = username
                    acc["password"] = password
                    acc["sign_pass"] = sign_pass
                    updated = True
                new_accounts.append(acc)

            if not updated:
                # Should not happen normally if populated from valid list
                new_accounts.append(
                    {
                        "name": current_account_name,
                        "username": username,
                        "password": password,
                        "sign_pass": sign_pass,
                    }
                )

            config.set("coretax.accounts", new_accounts)

            # Persist to disk (refused when settings.yaml could not be read)
            try:
                config.save()
            except ConfigSaveRefused as e:
                log.error(f"Settings not saved: {e}")
                self.add_log(f"Pengaturan TIDAK disimpan: {e}")
                self.notifications.error(f"Pengaturan tidak disimpan: {e}")
                return

            self.notifications.success(
                f"Akun '{current_account_name}' disimpan dan diaktifkan"
            )
            self.add_log(
                f"Akun '{current_account_name}' disimpan dan diaktifkan. Versi Chrome: {version_main_value or 'otomatis'}"
            )

        except Exception as e:
            log.error(f"Error saving settings: {e}")
            self.notifications.error(f"Gagal menyimpan pengaturan: {e}")

    def import_excel(self):
        """Import NIK and NPWP data from Excel file (Optimized for large datasets)"""
        try:
            file_path = filedialog.askopenfilename(
                title="Pilih File Excel",
                filetypes=[("Excel files", "*.xlsx *.xls"), ("All files", "*.*")],
            )

            if not file_path:
                return

            self.update_nik_npwp_status("Membaca file Excel...", "info")
            self.add_log(f"Membaca file Excel: {file_path}")

            def import_thread():
                try:
                    # Read Excel file with proper data type handling
                    # Read with object dtype to preserve original formatting
                    df = pd.read_excel(
                        file_path, dtype={"NIK": "object", "NPWP": "object"}
                    )

                    total_rows = len(df)
                    if total_rows == 0:
                        self.after(
                            0,
                            lambda: self.update_nik_npwp_status(
                                "Warning: File Excel kosong", "warning"
                            ),
                        )
                        return

                    # Check if required columns exist
                    if "NIK" not in df.columns or "NPWP" not in df.columns:
                        available_cols = ", ".join(str(c) for c in df.columns)
                        self.after(
                            0,
                            lambda: self.update_nik_npwp_status(
                                f"Error: File harus memiliki kolom 'NIK' and 'NPWP'. Kolom tersedia: {available_cols}",
                                "error",
                            ),
                        )
                        return

                    # Import data
                    imported_count = 0
                    cleaned_count = 0
                    error_count = 0
                    already_valid_count = 0  # Track entries already marked as valid
                    invalid_count = 0  # Rows imported with invalid ID format

                    new_data = []

                    # Resolve optional columns once (headers may be numeric)
                    status_col = next(
                        (c for c in df.columns if str(c).upper() == "STATUS"), None
                    )
                    nama_col = next(
                        (c for c in df.columns if str(c).upper() == "NAMA"), None
                    )
                    status_wp_col = next(
                        (c for c in df.columns if str(c).upper() == "STATUS WP"), None
                    )

                    for idx, row in df.iterrows():
                        try:
                            nik_raw = row["NIK"] if pd.notna(row["NIK"]) else None
                            npwp_raw = row["NPWP"] if pd.notna(row["NPWP"]) else None

                            entry = CekNikNpwpAction.build_entry(nik_raw, npwp_raw)

                            if entry is not None:
                                nik, npwp = entry["nik"], entry["npwp"]
                                # Log cleaning actions if data was modified
                                if nik_raw is not None and str(nik_raw).strip() != nik:
                                    cleaned_count += 1
                                if npwp_raw is not None and str(npwp_raw).strip() != npwp:
                                    cleaned_count += 1

                            # Rows with neither NIK nor NPWP are errors (not silently dropped)
                            if entry is None:
                                log.warning(
                                    f"Baris {idx + 2}: NIK dan NPWP kosong, dilewati"
                                )
                                error_count += 1
                            else:
                                existing_status = ""
                                existing_nama = ""

                                if status_col is not None:
                                    existing_status = (
                                        str(row.get(status_col, "")).strip().upper()
                                    )

                                if nama_col is not None and pd.notna(row.get(nama_col)):
                                    existing_nama = str(row.get(nama_col, "")).strip()

                                if existing_status == "VALID":
                                    # Preserve VALID status and nama from Excel
                                    entry["status"] = "Valid"
                                    entry["nama"] = existing_nama
                                    if status_wp_col is not None and pd.notna(
                                        row.get(status_wp_col)
                                    ):
                                        entry["status_wp"] = str(
                                            row.get(status_wp_col, "")
                                        ).strip()
                                    already_valid_count += 1
                                elif entry["status"] == "Invalid":
                                    invalid_count += 1

                                new_data.append(entry)
                                imported_count += 1

                            # Update progress every 100 rows for large datasets
                            if idx % 100 == 0 or idx == total_rows - 1:
                                progress = int((idx / total_rows) * 100)
                                self.after(
                                    0,
                                    lambda p=progress, i=idx + 1: self.update_progress(
                                        f"Memproses data: {i}/{total_rows} ({p}%)",
                                        p,
                                        add_to_log=False,
                                    ),
                                )

                        except Exception as e:
                            log.error(f"Error processing row {idx + 1}: {e}")
                            error_count += 1
                            continue

                    # Update main data list
                    self.nik_npwp_data.extend(new_data)

                    # Refresh display in main thread
                    self.after(0, self.refresh_nik_npwp_table)

                    # Final status message with more details
                    status_msg = f"Berhasil import {imported_count} data dari Excel"
                    if already_valid_count > 0:
                        status_msg += f" ({already_valid_count} sudah Valid)"
                    if cleaned_count > 0:
                        status_msg += f" (dibersihkan {cleaned_count} field)"
                    if invalid_count > 0:
                        status_msg += f" ({invalid_count} baris format tidak valid)"
                    if error_count > 0:
                        status_msg += f" ({error_count} error)"

                    status_type = "success" if error_count == 0 else "warning"
                    self.after(
                        0,
                        lambda m=status_msg, t=status_type: self.update_nik_npwp_status(
                            m, t
                        ),
                    )
                    self.after(0, lambda m=status_msg: self.add_log(m))

                except Exception as e:
                    log.error(f"Error in import thread: {e}")
                    msg = str(e)
                    self.after(
                        0,
                        lambda m=msg: self.update_nik_npwp_status(
                            f"Error: {m}", "error"
                        ),
                    )

            # Start import in background thread
            threading.Thread(target=import_thread, daemon=True).start()

        except Exception as e:
            log.error(f"Error importing Excel: {e}")
            self.update_nik_npwp_status(f"Error: {str(e)}", "error")

    def add_nik_npwp(self):
        """Add NIK and NPWP manually"""
        nik_raw = self.nik_entry.get().strip()
        npwp_raw = self.npwp_entry.get().strip()

        if not nik_raw and not npwp_raw:
            self.update_nik_npwp_status("Masukkan NIK dan/atau NPWP", "warning")
            return

        entry = CekNikNpwpAction.build_entry(nik_raw, npwp_raw)
        if entry is None:
            self.update_nik_npwp_status("Masukkan NIK dan/atau NPWP", "warning")
            return

        nik, npwp = entry["nik"], entry["npwp"]
        if nik_raw and nik_raw != nik:
            log.info(f"Cleaned manual NIK: '{nik_raw}' -> '{nik}'")
        if npwp_raw and npwp_raw != npwp:
            log.info(f"Cleaned manual NPWP: '{npwp_raw}' -> '{npwp}'")

        self.nik_npwp_data.append(entry)

        # Clear inputs
        self.nik_entry.delete(0, "end")
        self.npwp_entry.delete(0, "end")

        # Refresh display
        self.refresh_nik_npwp_table()

        log.info(f"Added NIK: {nik}, NPWP: {npwp}")
        self.update_nik_npwp_status(
            f"Data ditambahkan. Total: {len(self.nik_npwp_data)}", "success"
        )

    def refresh_nik_npwp_table(self):
        """Refresh the NIK NPWP data table display (Optimized with Treeview)"""
        # Clear existing items
        for item in self.tree.get_children():
            self.tree.delete(item)

        # Add data rows
        for idx, data in enumerate(self.nik_npwp_data, 1):
            nik = data.get("nik", "")
            npwp = data.get("npwp", "")
            npwp_formatted = CekNikNpwpAction.format_npwp(npwp)
            nama = data.get("nama", "")
            status_wp = data.get("status_wp", "")
            status = data.get("status", "Unknown")

            tags = (status,) if status in ("Invalid", "Error") else ()
            self.tree.insert("", "end", values=(idx, nik, npwp_formatted, nama, status_wp, status), tags=tags)

        # Auto-scroll to bottom if new data added
        if self.nik_npwp_data:
            last_item = self.tree.get_children()[-1]
            self.tree.see(last_item)

    def export_to_xlsx(self):
        """Export NIK NPWP data to XLSX"""
        if not self.nik_npwp_data:
            self.update_nik_npwp_status("Tidak ada data untuk di-export", "warning")
            return

        try:
            # Ask for save location
            file_path = filedialog.asksaveasfilename(
                title="Simpan File Excel",
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx"), ("All files", "*.*")],
                initialfile=f"NIK_NPWP_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            )

            if not file_path:
                return

            # Create DataFrame from cleaned data with explicit string types
            df = CekNikNpwpAction.to_export_frame(self.nik_npwp_data)

            # Ensure NIK and NPWP remain as strings to prevent decimal artifacts
            df["nik"] = df["nik"].astype(str)
            df["npwp"] = df["npwp"].astype(str)

            # Add validation results columns
            df["nik_valid"] = df["nik"].apply(
                lambda x: CekNikNpwpAction.validate_nik(x) if x else False
            )
            # Set NPWP as valid if NIK is valid (pemadanan NIK as NPWP)
            # or if it passes its own format check
            df["npwp_valid"] = df.apply(
                lambda row: row["nik_valid"]
                or (
                    CekNikNpwpAction.validate_npwp(row["npwp"])
                    if row["npwp"]
                    else False
                ),
                axis=1,
            )

            # Format NPWP column for display
            df["npwp_formatted"] = df["npwp"].apply(CekNikNpwpAction.format_npwp)

            # Reorder columns for export
            df = df[
                [
                    "nik",
                    "nik_valid",
                    "npwp",
                    "npwp_formatted",
                    "npwp_valid",
                    "nama",
                    "status_wp",
                    "status",
                ]
            ]
            df.columns = [
                "NIK",
                "NIK Valid",
                "NPWP",
                "NPWP (Formatted)",
                "NPWP Valid",
                "Nama",
                "Status WP",
                "Status",
            ]

            # Log export validation
            total_rows = len(df)
            valid_nik_count = df["NIK Valid"].sum()
            valid_npwp_count = df["NPWP Valid"].sum()
            log.info(
                f"Export validation: {valid_nik_count}/{total_rows} valid NIK, {valid_npwp_count}/{total_rows} valid NPWP"
            )

            # Save to Excel with explicit string formatting to prevent decimal artifacts
            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name="NIK NPWP Data", index=False)

                # Get the workbook and worksheet
                workbook = writer.book
                worksheet = writer.sheets["NIK NPWP Data"]

                # Format NIK and NPWP columns as text to prevent Excel from converting to numbers
                from openpyxl.styles import NamedStyle

                text_style = NamedStyle(name="text_style", number_format="@")

                # Apply text format to NIK column (column A)
                for row in range(2, len(df) + 2):  # Start from row 2 (after header)
                    worksheet[f"A{row}"].style = text_style
                    worksheet[f"C{row}"].style = text_style  # NPWP column (column C)

            log.info(
                f"Excel file saved with string formatting to prevent decimal artifacts"
            )

            log.info(f"Exported {len(self.nik_npwp_data)} records to {file_path}")
            self.update_nik_npwp_status(
                f"Berhasil export {len(self.nik_npwp_data)} data ke {Path(file_path).name}",
                "success",
            )

        except Exception as e:
            log.error(f"Error exporting to XLSX: {e}")
            self.update_nik_npwp_status(f"Error: {str(e)}", "error")

    def clear_nik_npwp_data(self):
        """Clear all NIK NPWP data with confirmation dialog"""
        if not self.nik_npwp_data:
            self.notifications.warning("Tidak ada data untuk dihapus")
            return

        # Show confirmation alert (Requirements: 2.1)
        def on_confirm(result: str):
            if result == "yes":
                # Clear data
                self.nik_npwp_data.clear()

                # Refresh display
                self.refresh_nik_npwp_table()

                log.info("Cleared all NIK NPWP data")
                self.nik_npwp_status.configure(
                    text="Data telah dihapus", text_color="gray"
                )
                self.notifications.success("Data berhasil dihapus")

        from src.gui.notifications import NotificationType

        self.notifications.alert(
            title="Konfirmasi Hapus Data",
            message=f"Apakah Anda yakin ingin menghapus {len(self.nik_npwp_data)} data NIK/NPWP?",
            type=NotificationType.WARNING,
            buttons=[
                ButtonConfig(text="Ya, Hapus", value="yes", style="danger"),
                ButtonConfig(text="Batal", value="no", style="secondary"),
            ],
            callback=on_confirm,
        )

    def update_nik_npwp_status(self, message: str, status_type: str = "info"):
        """Update NIK NPWP status label and show toast notification

        Args:
            message: Status message
            status_type: Type of status (success, error, warning, info)
        """
        colors = {
            "success": "#2B7A0B",
            "error": "#B71C1C",
            "warning": "#FF9800",
            "info": "gray",
        }

        self.nik_npwp_status.configure(
            text=self._one_line(message), text_color=colors.get(status_type, "gray")
        )

        # Also show toast notification for important status updates (Requirements: 1.1)
        if status_type == "success":
            self.notifications.success(message)
        elif status_type == "error":
            self.notifications.error(message)
        elif status_type == "warning":
            self.notifications.warning(message)

    def toggle_browser(self):
        """Toggle browser launch/stop for CoreTax tab"""
        if not self.browser_running:
            self._launch_browser_generic(
                use_proxy=self.use_proxy_var.get(),
                status_callback=lambda msg, type: self.add_log(msg),
            )
        else:
            self._stop_browser_generic(
                status_callback=lambda msg, type: self.add_log(msg)
            )

    def toggle_browser_nik(self):
        """Toggle browser launch/stop for NIK NPWP tab"""
        if not self.browser_running:
            self._launch_browser_generic(
                use_proxy=self.use_proxy_var_nik.get(),
                status_callback=lambda msg, type: self.update_nik_npwp_status(
                    msg, type
                ),
            )
        else:
            self._stop_browser_generic(
                status_callback=lambda msg, type: self.update_nik_npwp_status(msg, type)
            )

    def start_nik_npwp_validation(self):
        """Start NIK NPWP validation process"""
        if self._refuse_if_busy():
            return
        if not self.browser_controller or not self.browser_controller.is_running:
            self.update_nik_npwp_status("ERROR: Browser belum diluncurkan!", "error")
            self.add_log("ERROR: Browser belum diluncurkan!")
            return

        if not self.nik_npwp_data:
            self.update_nik_npwp_status(
                "ERROR: Tidak ada data untuk divalidasi!", "error"
            )
            self.add_log("ERROR: Tidak ada data untuk divalidasi!")
            return

        self.update_nik_npwp_status(
            f"Memulai validasi {len(self.nik_npwp_data)} data...", "info"
        )
        self.add_log(f"Memulai validasi {len(self.nik_npwp_data)} data...")
        self.running_process = "nik"
        self.stop_process_requested = False

        # Disable buttons during validation, enable stop button
        self._set_start_enabled(self.start_validation_button, False)
        self.launch_button_nik.configure(state="disabled")
        self.stop_validation_button.configure(state="normal")

        def validation_thread():
            message, kind, refresh = "Validasi gagal!", "error", False
            try:
                self.app_state = AppState.PROCESSING

                page = self.browser_controller.get_page()
                action = CekNikNpwpAction(
                    tax_type=None,  # Not used for this action
                    driver=page,
                    nik_npwp_data=self.nik_npwp_data,
                )
                self.current_action = action

                def progress_callback(msg, percentage):
                    self.run_on_ui(lambda: self.update_nik_npwp_status(msg, "info"))
                    self.add_log(msg)

                action.set_progress_callback(progress_callback)
                success = action.execute()

                if self.stop_process_requested:
                    self.app_state = AppState.IDLE
                    message, kind = "Proses dihentikan oleh user", "warning"
                elif success:
                    self.app_state = AppState.COMPLETED
                    message, kind, refresh = "Validasi selesai!", "success", True
                else:
                    self.app_state = AppState.ERROR

            except Exception as e:
                log.error(f"Error in validation process: {e}")
                message, kind = f"ERROR: {str(e)}", "error"
                self.app_state = AppState.ERROR

            finally:
                def finish():
                    if refresh:
                        self.refresh_nik_npwp_table()
                    self._finish_validation(message, kind)

                self.run_on_ui(finish)

        thread = threading.Thread(target=validation_thread, daemon=True)
        thread.start()

    def _finish_validation(self, message: str, kind: str) -> None:
        """Reset the NIK tab after validation ends. UI thread only."""
        if self.running_process == "nik":
            self.running_process = None
            self.current_action = None
        self.update_nik_npwp_status(message, kind)
        self.add_log(message)
        self.stop_validation_button.configure(state="disabled")
        self._set_browser_state(self.browser_status.state)

    def stop_nik_npwp_validation(self):
        """Stop the NIK NPWP validation process"""
        if self.running_process != "nik" or not self.current_action:
            return

        self.update_nik_npwp_status("Menghentikan proses...", "warning")
        self.add_log("Menghentikan proses...")
        self.stop_process_requested = True

        # Set stop flag on the action
        if self.current_action:
            self.current_action.set_stop_flag(True)

        self.stop_validation_button.configure(state="disabled")

    def _launch_browser_generic(self, use_proxy: bool, status_callback: Callable):
        """
        Generic browser launch handler

        Args:
            use_proxy: Whether to use proxy
            status_callback: Callback for status updates (msg, type); always run on the UI thread
        """
        status_callback("Meluncurkan browser...", "info")
        launch_account = config.get("coretax.selected_account")
        self._set_browser_state("launching")

        def report(msg, kind):
            self.run_on_ui(lambda: status_callback(msg, kind))

        def launch_thread():
            try:
                self.app_state = AppState.BROWSER_LAUNCHING

                self.browser_controller = BrowserController()
                success = self.browser_controller.launch(
                    use_proxy=use_proxy, on_ready=None
                )

                if success:
                    self.browser_running = True
                    self.app_state = AppState.BROWSER_READY
                    self.browser_account = launch_account
                    report("Browser siap! Silakan login ke CoreTax.", "success")
                    if status_callback != self.add_log:
                        self.add_log("Browser siap! Silakan login ke CoreTax.")
                    self.run_on_ui(lambda: self._set_browser_state("ready"))
                else:
                    self.browser_controller = None
                    self.app_state = AppState.IDLE
                    report("ERROR: Gagal meluncurkan browser", "error")
                    self.add_log("ERROR: Gagal meluncurkan browser")
                    self.run_on_ui(lambda: self._set_browser_state("idle"))

            except Exception as e:
                log.error(f"Error launching browser: {e}")
                self.browser_controller = None
                self.app_state = AppState.IDLE
                report(f"ERROR: {str(e)}", "error")
                self.add_log(f"ERROR: {str(e)}")
                self.run_on_ui(lambda: self._set_browser_state("idle"))

        thread = threading.Thread(target=launch_thread, daemon=True)
        thread.start()

    def _stop_browser_generic(self, status_callback: Callable):
        """
        Generic browser stop handler

        Args:
            status_callback: Callback for status updates (msg, type)
        """
        status_callback("Menutup browser...", "info")

        try:
            if self.browser_controller:
                self.browser_controller.close()
                self.browser_controller = None

            self.browser_running = False
            self.app_state = AppState.IDLE

            self._set_browser_state("idle")
            status_callback("Browser ditutup", "info")

        except Exception as e:
            log.error(f"Error stopping browser: {e}")
            status_callback(f"ERROR: {str(e)}", "error")
            self._set_browser_state("ready" if self.browser_running else "idle")

    def _update_ui_after_browser_change(self, running: bool):
        """Update all UI elements after browser state change"""
        self._set_browser_state("ready" if running else "idle")

    def _set_browser_state(self, state: str) -> None:
        """Apply browser state ("idle", "launching", "ready") to the header and all tabs.

        The only place that changes browser buttons. Call on the UI thread.
        """
        self.browser_status.set_state(state, self.browser_account if state == "ready" else None)
        if self.running_process is not None:
            # The running tab owns its buttons; its finish handler re-applies this state
            return

        if state == "ready":
            launch = dict(
                text="Tutup Browser", state="normal",
                fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER,
            )
        else:
            launch = dict(
                text="Buka Browser",
                state="disabled" if state == "launching" else "normal",
                fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER,
            )
        ready = state == "ready"

        self.launch_button.configure(**launch)
        self.launch_button_nik.configure(**launch)
        self._set_start_enabled(self.start_validation_button, ready)
        self._set_start_enabled(self.start_button, ready)

        if hasattr(self, "launch_import_btn"):
            offline = self.import_mode_var.get() == "offline"
            self.launch_import_btn.configure(**launch)
            if offline:
                # Offline rename needs no browser
                self.launch_import_btn.configure(state="disabled")
            self._set_start_enabled(self.start_import_btn, offline or ready)

    @staticmethod
    def _set_start_enabled(button, enabled: bool) -> None:
        """Enable a start button; a disabled one is drawn grey so it does not look clickable."""
        button.configure(
            state="normal" if enabled else "disabled",
            fg_color=COLOR_BLUE if enabled else "gray30",
            hover_color=COLOR_BLUE_HOVER if enabled else "gray30",
        )

    def toggle_process(self):
        """Toggle process start/stop"""
        if self.running_process == "extract":
            self.stop_process()
        elif not self._refuse_if_busy():
            self.start_process()

    def _read_invoice_filters(self) -> Optional[InvoiceFilters]:
        """Masa Pajak and Tanggal Faktur from the CoreTax tab; None (and an error shown) if invalid.

        An unchecked filter is "Semua", whatever its inputs hold.
        """
        masa_on = self.masa_filter_var.get()
        tanggal_on = self.tanggal_filter_var.get()
        dari = self.tanggal_dari_entry.get() if tanggal_on else ""
        sampai = self.tanggal_sampai_entry.get() if tanggal_on else ""
        try:
            if tanggal_on and not dari.strip() and not sampai.strip():
                raise ValueError("Isi Tanggal Faktur Dari/Sampai, atau matikan filternya")
            return InvoiceFilters.from_inputs(
                self.bulan_var.get() if masa_on else SEMUA,
                self.tahun_var.get() if masa_on else SEMUA,
                dari,
                sampai,
            )
        except ValueError as e:
            self.notifications.error(str(e))
            self.add_log(f"ERROR: {e}")
            return None

    def start_process(self):
        """Start automation process"""
        if not self.browser_controller or not self.browser_controller.is_running:
            self.add_log("ERROR: Browser belum diluncurkan!")
            return

        # Get selections
        filters = self._read_invoice_filters()
        if filters is None:
            return
        self.invoice_filters = filters

        tax_type_value = self.tax_type_var.get()
        action_value = self.action_var.get()

        self.selected_tax_type = next(
            (t for t in TaxType if t.value == tax_type_value), None
        )
        self.selected_action = next(
            (a for a in ActionType if a.value == action_value), None
        )

        if self.selected_action in UPLOAD_ACTIONS:
            refusal = None
            if self.selected_tax_type != TaxType.PAJAK_KELUARAN:
                refusal = "Upload Faktur hanya untuk Pajak Keluaran"
            elif not filters.bulan or not filters.tahun:
                refusal = "Upload Faktur memerlukan Masa Pajak (bulan dan tahun)"
            if refusal:
                self.notifications.error(refusal)
                self.add_log(f"ERROR: {refusal}")
                return

        self.add_log(f"Memulai proses: {self.selected_action.value}")
        self.add_log(f"Tipe Pajak: {self.selected_tax_type.value}")
        self.add_log(self.invoice_filters.describe())
        masa_warning = self.invoice_filters.masa_warning()
        if masa_warning:
            self.add_log(f"PERHATIAN: {masa_warning}")
            self.notifications.warning(masa_warning)

        self.running_process = "extract"
        self.stop_process_requested = False

        self.start_button.configure(
            text="Hentikan Proses", fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER
        )

        def process_thread():
            final_message = ""
            try:
                self.app_state = AppState.PROCESSING

                action = self.create_action()
                self.current_action = action

                if action:
                    action.set_progress_callback(self.update_progress)
                    success = action.execute()

                    if self.stop_process_requested:
                        self.app_state = AppState.IDLE
                        final_message = "Proses dihentikan oleh user"
                    elif success:
                        self.app_state = AppState.COMPLETED
                        final_message = "Proses selesai dengan sukses!"
                    else:
                        self.app_state = AppState.ERROR
                        final_message = "Proses gagal!"
                else:
                    final_message = "ERROR: Action tidak valid"

            except Exception as e:
                log.error(f"Error in process: {e}")
                final_message = f"ERROR: {str(e)}"
                self.app_state = AppState.ERROR

            finally:
                self.run_on_ui(lambda: self._finish_process(final_message))

        thread = threading.Thread(target=process_thread, daemon=True)
        thread.start()

    def _finish_process(self, message: str) -> None:
        """Reset the extract tab after a process ends. UI thread only."""
        if self.running_process == "extract":
            self.running_process = None
            self.current_action = None
        if message:
            self.add_log(message)
        self.start_button.configure(text="Mulai Proses")
        self._set_start_enabled(self.start_button, self.browser_running)

    def stop_process(self):
        """Stop current process"""
        self.add_log("Menghentikan proses...")
        self.stop_process_requested = True

        # Set stop flag on current action if it exists
        if self.current_action:
            self.current_action.set_stop_flag(True)
            self.add_log("Stop signal dikirim ke proses...")

    def create_action(self):
        """Create action instance based on selection"""
        page = self.browser_controller.get_page()

        # Filters read and checked by start_process; None means "Semua"
        filters = self.invoice_filters
        filter_kwargs = dict(
            masa_pajak_bulan=filters.bulan,
            masa_pajak_tahun=filters.tahun,
            tanggal_faktur_dari=filters.tanggal_dari,
            tanggal_faktur_sampai=filters.tanggal_sampai,
        )

        if self.selected_action == ActionType.DOWNLOAD_PDF:
            return DownloadPDFAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                **filter_kwargs,
                mode=self.mode_var.get(),
            )

        elif self.selected_action == ActionType.GET_DATA_JSON:
            return GetDataAction(
                self.selected_tax_type,
                page,
                output_format="json",
                browser_controller=self.browser_controller,
                **filter_kwargs,
            )

        elif self.selected_action == ActionType.GET_DATA_XLSX:
            return GetDataAction(
                self.selected_tax_type,
                page,
                output_format="xlsx",
                browser_controller=self.browser_controller,
                **filter_kwargs,
            )

        elif self.selected_action == ActionType.GET_DETAIL_DATA_JSON:
            return GetDetailDataAction(
                self.selected_tax_type,
                page,
                output_format="json",
                browser_controller=self.browser_controller,
                **filter_kwargs,
            )

        elif self.selected_action == ActionType.GET_DETAIL_DATA_XLSX:
            return GetDetailDataAction(
                self.selected_tax_type,
                page,
                output_format="xlsx",
                browser_controller=self.browser_controller,
                **filter_kwargs,
            )

        elif self.selected_action == ActionType.DOWNLOAD_XLSX:
            return DownloadXLSXAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                **filter_kwargs,
                mode=self.mode_var.get(),
            )

        elif self.selected_action in UPLOAD_ACTIONS:
            # The password of the account the browser logged in with, not the one Settings shows
            account = self.browser_account or ""
            target = next(
                (a for a in config.get("coretax.accounts", []) if a.get("name") == account), {}
            )
            sign_pass = target.get("sign_pass")
            return UploadFakturAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                **filter_kwargs,
                preview=self.selected_action == ActionType.UPLOAD_FAKTUR_PREVIEW,
                sign_password="" if sign_pass is None else str(sign_pass),
                account_name=account,
                confirm=self._confirm_from_worker,
            )

        elif self.selected_action == ActionType.DOWNLOAD_XML_MONITORING:
            return DownloadXMLMonitoringAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                **filter_kwargs,
                mode=self.mode_var.get(),
            )

        return None

    def _confirm_from_worker(self, message: str) -> bool:
        """Ask Ya/Tidak on the UI thread from a worker thread; False after Stop. Defaults to Tidak."""
        if self.stop_process_requested:
            return False
        answer = {"yes": False}
        done = threading.Event()

        def ask():
            try:
                # The browser is usually in front: bring the app up so the dialog is seen
                self.deiconify()
                self.lift()
                self.focus_force()
                answer["yes"] = bool(
                    messagebox.askyesno(
                        "Konfirmasi Upload Faktur", message,
                        icon="warning", default="no", parent=self,
                    )
                )
            finally:
                done.set()

        self.run_on_ui(ask)
        while not done.wait(0.2):
            if self.stop_process_requested:
                return False
        return answer["yes"] and not self.stop_process_requested

    def update_progress(self, message: str, percentage: int, add_to_log: bool = True):
        """Update progress bar and label

        Args:
            message: Progress message
            percentage: Progress percentage (0-100)
            add_to_log: Whether to add message to log (default True)
        """
        def apply():
            self.progress_bar.set(percentage / 100)
            self.progress_label.configure(text=self._one_line(message))
            if add_to_log:
                self.add_log(message)

        self.run_on_ui(apply)

    def add_log(self, message: str):
        """Add message to log (avoids duplicates). Safe to call from any thread."""
        self.run_on_ui(lambda: self.log_panel.append(message))

    def run_on_ui(self, fn: Callable[[], None]) -> None:
        """Run `fn` on the Tk main thread: now if already there, else on the next UI poll."""
        if threading.current_thread() is threading.main_thread():
            fn()
        else:
            self._ui_calls.put(fn)

    def _drain_ui_calls(self) -> None:
        while True:
            try:
                fn = self._ui_calls.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as e:
                log.error(f"UI update failed: {e}")
        self._ui_poll_id = self.after(self.UI_POLL_MS, self._drain_ui_calls)

    def destroy(self):
        poll_id = getattr(self, "_ui_poll_id", None)
        if poll_id is not None:
            try:
                self.after_cancel(poll_id)
            except Exception:
                pass
            self._ui_poll_id = None
        super().destroy()

    def check_update(self, silent=False):
        """Check for application updates"""
        from tkinter import messagebox

        from src.core.updater import Updater

        update_path = config.get("update.path", "")

        # Allow check even without update path configured (will show current version)
        if not silent:
            self.update_btn.configure(state="disabled", text="⏳ Memeriksa…")

        if update_path:
            self.add_log(f"Checking for updates in: {update_path}")
        elif not silent:
            self.add_log(f"Current version: {__version__} (no update path configured)")

        def check_thread():
            try:
                updater = Updater(update_path)
                found, new_version, file_path = updater.check_for_updates()

                if found:
                    msg = f"New version {new_version} available!\n\nDo you want to update now?\nThe application will download the update and restart."
                    # Use after method to show message box in main thread to avoid issues
                    self.after(
                        0, lambda m=msg: self._handle_update_response(updater, file_path, m)
                    )

                    if silent:
                        self.after(
                            0,
                            lambda: self.update_btn.configure(
                                text="Pembaruan Tersedia!",
                                fg_color="#F39C12",
                                hover_color="#E67E22",
                            ),
                        )

                elif not silent:
                    # Show current version info
                    current_ver = __version__
                    if update_path:
                        info_msg = f"You are using the latest version (v{current_ver})."
                    else:
                        info_msg = f"Current version: v{current_ver}\n\nNo update path configured.\nConfigure 'update.path' in settings.yaml to enable auto-updates."

                    self.after(
                        0,
                        lambda: messagebox.showinfo("Version Info", info_msg),
                    )
                    self.after(
                        0,
                        lambda: self.add_log(f"Current version: v{current_ver}"),
                    )
                    self.after(
                        0,
                        lambda: self.update_btn.configure(
                            state="normal", text="🔄 Cek Pembaruan"
                        ),
                    )
            except Exception as e:
                log.error(f"Update check failed: {e}")
                err_msg = str(e)
                if not silent:
                    self.after(
                        0,
                        lambda m=err_msg: messagebox.showerror(
                            "Error", f"Update check failed: {m}"
                        ),
                    )
                    self.after(0, lambda m=err_msg: self.add_log(f"Update check failed: {m}"))
                    self.after(
                        0,
                        lambda: self.update_btn.configure(
                            state="normal", text="🔄 Cek Pembaruan"
                        ),
                    )
                else:
                    self.after(
                        0, lambda m=err_msg: self.add_log(f"Silent update check failed: {m}")
                    )

        threading.Thread(target=check_thread, daemon=True).start()

    def _handle_update_response(self, updater, file_path, msg):
        """Handle the user response to update dialog"""
        from tkinter import messagebox

        if messagebox.askyesno("Update Available", msg):
            self.start_update_process(updater, file_path)
        else:
            self.update_btn.configure(state="normal", text="🔄 Cek Pembaruan")

    def start_update_process(self, updater, file_path):
        """
        Starts the download and update process with progress visualization.
        """
        self.add_log("Starting update process...")
        self.update_btn.configure(state="disabled", text="⬇ Mengunduh…")

        # Repurpose the progress bar
        self.progress_bar.set(0)
        self.progress_label.configure(text="Mengunduh pembaruan...")

        def update_thread():
            try:

                def progress_callback(current, total):
                    percentage = current / total
                    # Update UI in main thread
                    self.after(0, lambda: self.progress_bar.set(percentage))
                    self.after(
                        0,
                        lambda: self.progress_label.configure(
                            text=f"Mengunduh pembaruan: {int(percentage * 100)}%"
                        ),
                    )

                # Download to local temp
                self.after(
                    0, lambda: self.add_log(f"Downloading update from {file_path}...")
                )
                local_path = updater.download_update(
                    file_path, progress_callback=progress_callback
                )

                self.after(0, lambda: self.add_log("Download complete. Installing..."))
                self.after(
                    0,
                    lambda: self.progress_label.configure(text="Memasang pembaruan..."),
                )

                # Perform update (installer script restarts the app)
                if updater.perform_update(local_path):
                    self.after(0, self._shutdown_for_update)
                    return
                raise RuntimeError("Gagal menjalankan installer update")

            except Exception as e:
                log.error(f"Update failed: {e}")
                msg = str(e)
                self.after(0, lambda m=msg: self.add_log(f"Update failed: {m}"))
                from tkinter import messagebox

                self.after(
                    0,
                    lambda m=msg: messagebox.showerror(
                        "Update Failed", f"Failed to perform update: {m}"
                    ),
                )
                self.after(
                    0,
                    lambda: self.update_btn.configure(
                        state="normal", text="🔄 Cek Pembaruan"
                    ),
                )
                self.after(
                    0, lambda: self.progress_label.configure(text="Pembaruan gagal.")
                )
                self.after(0, lambda: self.progress_bar.set(0))

        threading.Thread(target=update_thread, daemon=True).start()

    def _shutdown_for_update(self) -> None:
        """Close the app so the update script can replace files (UI thread)."""
        log.info("Shutting down for update...")
        try:
            if self.browser_controller:
                self.browser_controller.close()
        except Exception as e:
            log.warning(f"Failed closing browser before update: {e}")
        self.destroy()
        os._exit(0)

    def on_closing(self):
        """Handle window closing"""
        log.info("Closing application...")
        if self.browser_controller:
            self.browser_controller.close()
        self.destroy()


def run_app():
    """Run the GUI application"""
    app = CoreTaxAutoGUI()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()
