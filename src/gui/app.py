"""GUI Application using CustomTkinter"""

import os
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
from src.actions.offline_bulk_rename_pdf import OfflineBulkRenamePDFAction
from src.core.browser_controller import BrowserController
from src.core.config import config, normalize_version_main
from src.gui.notifications import ButtonConfig, NotificationManager
from src.models.enums import ActionType, AppState, TaxType
from src.utils.excel_io import cell_to_text, read_excel_text
from src.utils.logger import log
from src.utils.xml_parser import parse_xml_errors


class CoreTaxAutoGUI(ctk.CTk):
    """Main GUI Application"""

    def __init__(self):
        """Initialize GUI"""
        super().__init__()

        # Configure window with version
        self.title(f"CoreTax Auto v{__version__} - Data Extraction Tool")
        self.geometry("900x700")

        # Set theme
        ctk.set_appearance_mode(config.get("app.appearance", "dark"))
        ctk.set_default_color_theme(config.get("app.theme", "blue"))

        # Application state
        self.app_state = AppState.IDLE
        self.browser_controller: Optional[BrowserController] = None
        self.selected_tax_type: Optional[TaxType] = None
        self.selected_action: Optional[ActionType] = None

        # Control flags
        self.browser_running = False
        self.process_running = False
        self.stop_process_requested = False
        self.current_action = None

        # NIK NPWP data storage
        self.nik_npwp_data = []

        # Create UI
        self.create_widgets()

        # Initialize notification system (Requirements: 4.3)
        self.notifications = NotificationManager.get_instance(self)

        log.info("GUI initialized")

        # Load settings tab content
        self.load_settings_ui()

        # Auto-check for updates after 2 seconds (silent mode)
        self.after(2000, lambda: self.check_update(silent=True))

    def create_widgets(self):
        """Create all GUI widgets with tab-based layout"""

        # Main container
        main_frame = ctk.CTkFrame(self)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)

        # Header Frame
        header_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 20))

        # Title
        title_label = ctk.CTkLabel(
            header_frame, text="CoreTax Auto", font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(side="left")

        # Update Button
        self.update_btn = ctk.CTkButton(
            header_frame,
            text="🔄 Check Update",
            command=self.check_update,
            width=120,
            height=32,
            font=ctk.CTkFont(size=12),
            fg_color="#444444",
            hover_color="#333333",
        )
        self.update_btn.pack(side="right")

        # Create TabView
        self.tabview = ctk.CTkTabview(main_frame, width=860, height=600)
        self.tabview.pack(fill="both", expand=True)

        # Add tabs
        self.tabview.add("Ekstrak Data CoreTax")
        self.tabview.add("Cek NIK NPWP")
        self.tabview.add("Cek Import CoreTax")
        self.tabview.add("XML Parser")
        self.tabview.add("Settings")

        # Create content for each tab
        self.create_coretax_tab()
        self.create_nik_npwp_tab()
        self.create_cek_import_tab()
        self.create_xml_parser_tab()
        self.create_settings_tab()

        # Shared Log Frame (below tabs, for all operations)
        shared_log_frame = ctk.CTkFrame(main_frame)
        shared_log_frame.pack(fill="both", expand=True, pady=(10, 0))

        log_title = ctk.CTkLabel(
            shared_log_frame, text="Log:", font=ctk.CTkFont(size=14, weight="bold")
        )
        log_title.pack(anchor="w", padx=20, pady=(15, 5))

        self.log_text = ctk.CTkTextbox(
            shared_log_frame, font=ctk.CTkFont(family="Consolas", size=11), height=120
        )
        self.log_text.pack(fill="both", expand=True, padx=20, pady=(0, 15))

    def create_coretax_tab(self):
        """Create CoreTax data extraction tab"""
        tab = self.tabview.tab("Ekstrak Data CoreTax")

        # Create scrollable container for entire tab content
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=5)

        # Settings Frame
        settings_frame = ctk.CTkFrame(scrollable_container)
        settings_frame.pack(fill="x", pady=(0, 10))

        # Tax Type Selection
        tax_type_label = ctk.CTkLabel(
            settings_frame,
            text="Pilih Tipe Pajak:",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        tax_type_label.pack(anchor="w", padx=20, pady=(20, 5))

        self.tax_type_var = ctk.StringVar(value=TaxType.PAJAK_KELUARAN.value)
        tax_type_radio_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        tax_type_radio_frame.pack(fill="x", padx=20, pady=(0, 15))

        for tax_type in TaxType:
            radio = ctk.CTkRadioButton(
                tax_type_radio_frame,
                text=tax_type.value,
                variable=self.tax_type_var,
                value=tax_type.value,
                font=ctk.CTkFont(size=12),
            )
            radio.pack(side="left", padx=(0, 20))

        # Masa Pajak (Tax Period) Selection
        masa_pajak_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        masa_pajak_frame.pack(fill="x", padx=20, pady=(0, 15))

        masa_pajak_label = ctk.CTkLabel(
            masa_pajak_frame,
            text="Masa Pajak:",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        masa_pajak_label.pack(side="left", padx=(0, 10))

        # Month dropdown
        self.bulan_options = [
            "Januari",
            "Februari",
            "Maret",
            "April",
            "Mei",
            "Juni",
            "Juli",
            "Agustus",
            "September",
            "Oktober",
            "November",
            "Desember",
        ]
        self.bulan_var = ctk.StringVar(value=self.bulan_options[0])
        self.bulan_dropdown = ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.bulan_options,
            variable=self.bulan_var,
            width=120,
            font=ctk.CTkFont(size=12),
        )
        self.bulan_dropdown.pack(side="left", padx=(0, 10))

        # Year dropdown
        import datetime

        current_year = datetime.datetime.now().year
        self.tahun_options = [
            str(year) for year in range(current_year, current_year - 5, -1)
        ]
        self.tahun_var = ctk.StringVar(value=str(current_year))
        self.tahun_dropdown = ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.tahun_options,
            variable=self.tahun_var,
            width=80,
            font=ctk.CTkFont(size=12),
        )
        self.tahun_dropdown.pack(side="left")

        # Action Type Selection
        action_label = ctk.CTkLabel(
            settings_frame,
            text="Pilih Action:",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        action_label.pack(anchor="w", padx=20, pady=(0, 5))

        self.action_var = ctk.StringVar(value=ActionType.DOWNLOAD_PDF.value)

        # Download Mode Selection (Auto/Manual)
        mode_label = ctk.CTkLabel(
            settings_frame,
            text="Mode Download:",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        mode_label.pack(anchor="w", padx=20, pady=(0, 5))

        self.mode_var = ctk.StringVar(value="auto")
        mode_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        mode_frame.pack(fill="x", padx=20, pady=(0, 15))

        mode_auto = ctk.CTkRadioButton(
            mode_frame,
            text="Auto (Full Automation)",
            variable=self.mode_var,
            value="auto",
            font=ctk.CTkFont(size=12),
        )
        mode_auto.pack(side="left", padx=(0, 20))

        mode_manual = ctk.CTkRadioButton(
            mode_frame,
            text="Manual (Click Tracking)",
            variable=self.mode_var,
            value="manual",
            font=ctk.CTkFont(size=12),
        )
        mode_manual.pack(side="left")

        action_radio_frame = ctk.CTkFrame(settings_frame, fg_color="transparent")
        action_radio_frame.pack(fill="x", padx=20, pady=(0, 20))

        # First column of actions
        col1 = ctk.CTkFrame(action_radio_frame, fg_color="transparent")
        col1.pack(side="left", fill="both", expand=True)

        for action in [
            ActionType.DOWNLOAD_PDF,
            ActionType.DOWNLOAD_XLSX,
            ActionType.DOWNLOAD_XML_MONITORING,
        ]:
            radio = ctk.CTkRadioButton(
                col1,
                text=action.value,
                variable=self.action_var,
                value=action.value,
                font=ctk.CTkFont(size=12),
            )
            radio.pack(anchor="w", pady=2)

        # Second column of actions
        col2 = ctk.CTkFrame(action_radio_frame, fg_color="transparent")
        col2.pack(side="left", fill="both", expand=True)

        for action in [
            ActionType.GET_DATA_XLSX,
            ActionType.GET_DETAIL_DATA_XLSX,
            ActionType.GET_DATA_JSON,
            ActionType.GET_DETAIL_DATA_JSON,
        ]:
            radio = ctk.CTkRadioButton(
                col2,
                text=action.value,
                variable=self.action_var,
                value=action.value,
                font=ctk.CTkFont(size=12),
            )
            radio.pack(anchor="w", pady=2)

        # Control Buttons Frame
        control_frame = ctk.CTkFrame(scrollable_container)
        control_frame.pack(fill="x", pady=(0, 10))

        # Proxy checkbox
        self.use_proxy_var = ctk.BooleanVar(value=True)
        proxy_checkbox = ctk.CTkCheckBox(
            control_frame,
            text="Gunakan Proxy (dengan validasi otomatis)",
            variable=self.use_proxy_var,
            font=ctk.CTkFont(size=12),
        )
        proxy_checkbox.pack(anchor="w", padx=20, pady=(20, 10))

        # Buttons
        button_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        button_frame.pack(fill="x", padx=20, pady=(0, 20))

        self.launch_button = ctk.CTkButton(
            button_frame,
            text="Launch Browser",
            command=self.toggle_browser,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
        )
        self.launch_button.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.start_button = ctk.CTkButton(
            button_frame,
            text="Start Process",
            command=self.toggle_process,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            state="disabled",
        )
        self.start_button.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # Progress Frame
        progress_frame = ctk.CTkFrame(scrollable_container)
        progress_frame.pack(fill="x", pady=(0, 10))

        progress_title = ctk.CTkLabel(
            progress_frame, text="Progress:", font=ctk.CTkFont(size=14, weight="bold")
        )
        progress_title.pack(anchor="w", padx=20, pady=(20, 5))

        self.progress_bar = ctk.CTkProgressBar(progress_frame)
        self.progress_bar.pack(fill="x", padx=20, pady=(0, 10))
        self.progress_bar.set(0)

        self.progress_label = ctk.CTkLabel(
            progress_frame, text="Siap untuk memulai...", font=ctk.CTkFont(size=12)
        )
        self.progress_label.pack(anchor="w", padx=20, pady=(0, 20))

    def create_nik_npwp_tab(self):
        """Create NIK NPWP management tab"""
        tab = self.tabview.tab("Cek NIK NPWP")

        # Create scrollable container for entire tab content
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=5)

        # Input Frame
        input_frame = ctk.CTkFrame(scrollable_container)
        input_frame.pack(fill="x", pady=(0, 10))

        # Title
        input_title = ctk.CTkLabel(
            input_frame,
            text="Input NIK dan NPWP",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        input_title.pack(anchor="w", padx=20, pady=(20, 10))

        # Import Excel Button
        import_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        import_frame.pack(fill="x", padx=20, pady=(0, 15))

        import_button = ctk.CTkButton(
            import_frame,
            text="📁 Import dari Excel",
            command=self.import_excel,
            font=ctk.CTkFont(size=13),
            height=35,
            fg_color="#1f6aa5",
            hover_color="#144870",
        )
        import_button.pack(side="left", padx=(0, 10))

        import_info = ctk.CTkLabel(
            import_frame,
            text="Format Excel: kolom 'NIK' dan 'NPWP'",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        )
        import_info.pack(side="left")

        # Manual Input Section
        manual_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        manual_frame.pack(fill="x", padx=20, pady=(0, 15))

        # NIK Input
        nik_label = ctk.CTkLabel(manual_frame, text="NIK:", font=ctk.CTkFont(size=12))
        nik_label.pack(side="left", padx=(0, 5))

        self.nik_entry = ctk.CTkEntry(
            manual_frame,
            placeholder_text="16 digit",
            width=200,
            font=ctk.CTkFont(size=12),
        )
        self.nik_entry.pack(side="left", padx=(0, 15))

        # NPWP Input
        npwp_label = ctk.CTkLabel(manual_frame, text="NPWP:", font=ctk.CTkFont(size=12))
        npwp_label.pack(side="left", padx=(0, 5))

        self.npwp_entry = ctk.CTkEntry(
            manual_frame,
            placeholder_text="15 digit",
            width=200,
            font=ctk.CTkFont(size=12),
        )
        self.npwp_entry.pack(side="left", padx=(0, 15))

        # Add Button
        add_button = ctk.CTkButton(
            manual_frame,
            text="➕ Tambah",
            command=self.add_nik_npwp,
            font=ctk.CTkFont(size=12),
            width=100,
            height=32,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
        )
        add_button.pack(side="left")

        # Data Table Frame
        table_frame = ctk.CTkFrame(scrollable_container)
        table_frame.pack(fill="both", expand=True, pady=(0, 10))

        table_title = ctk.CTkLabel(
            table_frame,
            text="Data NIK dan NPWP",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        table_title.pack(anchor="w", padx=20, pady=(20, 5))

        # Create Treeview for data (Requirements: Performance optimization for 10k rows)
        tree_container = ctk.CTkFrame(table_frame)
        tree_container.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # Configure Treeview style
        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Treeview",
            background="#2b2b2b",
            foreground="white",
            fieldbackground="#2b2b2b",
            borderwidth=0,
        )
        style.map("Treeview", background=[("selected", "#1f6aa5")])
        style.configure(
            "Treeview.Heading", background="#1f6aa5", foreground="white", relief="flat"
        )
        style.map("Treeview.Heading", background=[("active", "#144870")])

        self.tree = ttk.Treeview(
            tree_container,
            columns=("No", "NIK", "NPWP", "Nama", "Status"),
            show="headings",
            height=10,
        )

        # Define headings
        self.tree.heading("No", text="No")
        self.tree.heading("NIK", text="NIK")
        self.tree.heading("NPWP", text="NPWP")
        self.tree.heading("Nama", text="Nama")
        self.tree.heading("Status", text="Status")

        # Define columns
        self.tree.column("No", width=50, anchor="center")
        self.tree.column("NIK", width=150, anchor="center")
        self.tree.column("NPWP", width=150, anchor="center")
        self.tree.column("Nama", width=250, anchor="w")
        self.tree.column("Status", width=100, anchor="center")

        # Row colours per status: "Invalid" = not registered in CoreTax,
        # "Error" = could not be checked (re-validated on the next run)
        self.tree.tag_configure("Invalid", foreground="#FF6B6B")
        self.tree.tag_configure("Error", foreground="#FFA726")

        # Add scrollbar
        scrollbar = ttk.Scrollbar(
            tree_container, orient="vertical", command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Browser Control Frame (for NIK NPWP validation)
        browser_control_frame = ctk.CTkFrame(scrollable_container)
        browser_control_frame.pack(fill="x", pady=(0, 10))

        browser_title = ctk.CTkLabel(
            browser_control_frame,
            text="Browser Control",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        browser_title.pack(anchor="w", padx=20, pady=(20, 5))

        # Proxy checkbox for NIK NPWP tab
        self.use_proxy_var_nik = ctk.BooleanVar(value=True)
        proxy_checkbox_nik = ctk.CTkCheckBox(
            browser_control_frame,
            text="Gunakan Proxy (dengan validasi otomatis)",
            variable=self.use_proxy_var_nik,
            font=ctk.CTkFont(size=12),
        )
        proxy_checkbox_nik.pack(anchor="w", padx=20, pady=(0, 10))

        # Browser control buttons
        browser_button_frame = ctk.CTkFrame(
            browser_control_frame, fg_color="transparent"
        )
        browser_button_frame.pack(fill="x", padx=20, pady=(0, 15))

        self.launch_button_nik = ctk.CTkButton(
            browser_button_frame,
            text="Launch Browser",
            command=self.toggle_browser_nik,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
        )
        self.launch_button_nik.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.start_validation_button = ctk.CTkButton(
            browser_button_frame,
            text="Start Validation",
            command=self.start_nik_npwp_validation,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            state="disabled",
        )
        self.start_validation_button.pack(
            side="left", fill="x", expand=True, padx=(10, 10)
        )

        self.stop_validation_button = ctk.CTkButton(
            browser_button_frame,
            text="Stop Validation",
            command=self.stop_nik_npwp_validation,
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
            fg_color="#A52A2A",
            hover_color="#800000",
            state="disabled",
        )
        self.stop_validation_button.pack(
            side="left", fill="x", expand=True, padx=(0, 0)
        )

        # Action Buttons Frame
        action_frame = ctk.CTkFrame(scrollable_container)
        action_frame.pack(fill="x", pady=(0, 10))

        button_container = ctk.CTkFrame(action_frame, fg_color="transparent")
        button_container.pack(fill="x", padx=20, pady=(15, 15))

        # Export Button
        self.export_button = ctk.CTkButton(
            button_container,
            text="💾 Export ke XLSX",
            command=self.export_to_xlsx,
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
        )
        self.export_button.pack(side="left", fill="x", expand=True, padx=(0, 10))

        # Clear Button
        clear_button = ctk.CTkButton(
            button_container,
            text="🗑️ Clear Data",
            command=self.clear_nik_npwp_data,
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40,
            fg_color="#B71C1C",
            hover_color="#8B0000",
        )
        clear_button.pack(side="left", fill="x", expand=True, padx=(10, 0))

        # Status Label
        self.nik_npwp_status = ctk.CTkLabel(
            action_frame,
            text="Belum ada data. Import dari Excel atau tambah manual.",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        )
        self.nik_npwp_status.pack(padx=20, pady=(0, 15))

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
            files_frame, text="Input Files", font=ctk.CTkFont(size=14, weight="bold")
        )
        files_title.pack(anchor="w", padx=20, pady=(15, 10))

        # Excel File Selection
        excel_frame = ctk.CTkFrame(files_frame, fg_color="transparent")
        excel_frame.pack(fill="x", padx=20, pady=(0, 10))

        ctk.CTkLabel(excel_frame, text="File Excel Error:", width=120, anchor="w").pack(
            side="left"
        )
        self.excel_path_entry = ctk.CTkEntry(excel_frame, width=400)
        self.excel_path_entry.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            excel_frame, text="Pilih File...", width=100, command=self.select_excel_file
        ).pack(side="left")

        # XML File Selection
        xml_frame = ctk.CTkFrame(files_frame, fg_color="transparent")
        xml_frame.pack(fill="x", padx=20, pady=(0, 15))

        ctk.CTkLabel(xml_frame, text="File XML CoreTax:", width=120, anchor="w").pack(
            side="left"
        )
        self.xml_path_entry = ctk.CTkEntry(xml_frame, width=400)
        self.xml_path_entry.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            xml_frame, text="Pilih File...", width=100, command=self.select_xml_file
        ).pack(side="left")

        # --- Action Section ---
        action_frame = ctk.CTkFrame(scrollable_container)
        action_frame.pack(fill="x", pady=(0, 10))

        self.parse_btn = ctk.CTkButton(
            action_frame,
            text="🔍 Parse Data",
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
            text="📋 Copy Table",
            width=100,
            command=self.copy_xml_results,
            fg_color="gray",
            state="disabled",
        )
        self.copy_btn.pack(side="left", padx=(0, 10))

        self.export_xml_btn = ctk.CTkButton(
            export_btn_frame,
            text="💾 Export Excel",
            width=100,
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
        self.parse_btn.configure(state="disabled", text="Processing...")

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
                lambda: self.parse_btn.configure(state="normal", text="🔍 Parse Data"),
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

        # Scrollable container
        scrollable_container = ctk.CTkScrollableFrame(tab)
        scrollable_container.pack(fill="both", expand=True, padx=5, pady=5)

        # --- Configuration Frame ---
        config_frame = ctk.CTkFrame(scrollable_container)
        config_frame.pack(fill="x", pady=(0, 10))

        # Tax Type Selection
        ctk.CTkLabel(
            config_frame,
            text="Pilih Tipe Pajak:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(15, 5))

        self.import_tax_type_var = ctk.StringVar(value=TaxType.PAJAK_KELUARAN.value)
        tax_radios = ctk.CTkFrame(config_frame, fg_color="transparent")
        tax_radios.pack(fill="x", padx=20, pady=(0, 15))

        for tax_type in TaxType:
            ctk.CTkRadioButton(
                tax_radios,
                text=tax_type.value,
                variable=self.import_tax_type_var,
                value=tax_type.value,
                font=ctk.CTkFont(size=12),
            ).pack(side="left", padx=(0, 20))

        # Masa Pajak (Tax Period) Selection
        masa_pajak_frame = ctk.CTkFrame(config_frame, fg_color="transparent")
        masa_pajak_frame.pack(fill="x", padx=20, pady=(0, 15))

        ctk.CTkLabel(
            masa_pajak_frame,
            text="Masa Pajak:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left", padx=(0, 10))

        # Month dropdown
        self.bulan_options = [
            "Januari",
            "Februari",
            "Maret",
            "April",
            "Mei",
            "Juni",
            "Juli",
            "Agustus",
            "September",
            "Oktober",
            "November",
            "Desember",
        ]
        self.import_bulan_var = ctk.StringVar(value=self.bulan_options[0])
        ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.bulan_options,
            variable=self.import_bulan_var,
            width=120,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 10))

        # Year dropdown
        current_year = datetime.now().year
        self.tahun_options = [
            str(year) for year in range(current_year, current_year - 5, -1)
        ]
        self.import_tahun_var = ctk.StringVar(value=str(current_year))
        ctk.CTkComboBox(
            masa_pajak_frame,
            values=self.tahun_options,
            variable=self.import_tahun_var,
            width=80,
            font=ctk.CTkFont(size=12),
        ).pack(side="left")

        # Download Mode Selection
        ctk.CTkLabel(
            config_frame,
            text="Mode Download:",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(0, 5))

        self.import_mode_var = ctk.StringVar(value="auto")
        mode_radios = ctk.CTkFrame(config_frame, fg_color="transparent")
        mode_radios.pack(fill="x", padx=20, pady=(0, 15))

        ctk.CTkRadioButton(
            mode_radios,
            text="Auto (Full Automation)",
            variable=self.import_mode_var,
            value="auto",
            font=ctk.CTkFont(size=12),
            command=self._update_ui_after_mode_change,
        ).pack(side="left", padx=(0, 20))

        ctk.CTkRadioButton(
            mode_radios,
            text="Manual (Click Tracking)",
            variable=self.import_mode_var,
            value="manual",
            font=ctk.CTkFont(size=12),
            command=self._update_ui_after_mode_change,
        ).pack(side="left", padx=(0, 20))

        ctk.CTkRadioButton(
            mode_radios,
            text="Offline Bulk Rename PDF",
            variable=self.import_mode_var,
            value="offline",
            font=ctk.CTkFont(size=12),
            command=self._update_ui_after_mode_change,
        ).pack(side="left")

        # --- File Input Section ---
        file_frame = ctk.CTkFrame(scrollable_container)
        file_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            file_frame,
            text="Input File (.xlsx / .xml)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(15, 10))

        input_inner_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
        input_inner_frame.pack(fill="x", padx=20, pady=(0, 15))

        self.import_file_path = ctk.CTkEntry(input_inner_frame, width=400)
        self.import_file_path.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            input_inner_frame,
            text="Pilih File...",
            width=100,
            command=self.select_import_file,
        ).pack(side="left")

        # PDF Directory Selection (for offline mode)
        ctk.CTkLabel(
            file_frame,
            text="Direktori PDF (untuk Offline Mode)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(10, 10))

        pdf_dir_inner_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
        pdf_dir_inner_frame.pack(fill="x", padx=20, pady=(0, 15))

        self.import_pdf_dir_path = ctk.CTkEntry(pdf_dir_inner_frame, width=400)
        self.import_pdf_dir_path.pack(side="left", padx=(0, 10))

        self.select_pdf_dir_btn = ctk.CTkButton(
            pdf_dir_inner_frame,
            text="Pilih Folder...",
            width=100,
            command=self.select_pdf_directory,
        )
        self.select_pdf_dir_btn.pack(side="left")

        # --- Browser Control ---
        browser_frame = ctk.CTkFrame(scrollable_container)
        browser_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            browser_frame,
            text="Browser Control",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=20, pady=(15, 5))

        self.use_proxy_import_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            browser_frame, text="Gunakan Proxy", variable=self.use_proxy_import_var
        ).pack(anchor="w", padx=20, pady=(0, 10))

        browser_btn_frame = ctk.CTkFrame(browser_frame, fg_color="transparent")
        browser_btn_frame.pack(fill="x", padx=20, pady=(0, 15))

        self.launch_import_btn = ctk.CTkButton(
            browser_btn_frame,
            text="Launch Browser",
            command=self.toggle_browser_import,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
        )
        self.launch_import_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        # --- Process Control ---
        process_frame = ctk.CTkFrame(scrollable_container)
        process_frame.pack(fill="x", pady=(0, 10))

        ctrl_btn_frame = ctk.CTkFrame(process_frame, fg_color="transparent")
        ctrl_btn_frame.pack(fill="x", padx=20, pady=20)

        self.start_import_btn = ctk.CTkButton(
            ctrl_btn_frame,
            text="Start Process",
            command=self.start_import_process,
            state="disabled",
        )
        self.start_import_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.stop_import_btn = ctk.CTkButton(
            ctrl_btn_frame,
            text="Stop Process",
            command=self.stop_import_process,
            fg_color="#A52A2A",
            hover_color="#800000",
            state="disabled",
        )
        self.stop_import_btn.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.download_pdf_import_btn = ctk.CTkButton(
            ctrl_btn_frame,
            text="Download PDF",
            command=self.download_pdf_import,
            fg_color="#1F6AA5",
            hover_color="#144870",
            state="normal",
        )
        self.download_pdf_import_btn.pack(side="left", fill="x", expand=True)

        # --- Result Table ---
        table_frame = ctk.CTkFrame(scrollable_container)
        table_frame.pack(fill="both", expand=True)

        table_header = ctk.CTkFrame(table_frame, fg_color="transparent")
        table_header.pack(fill="x", padx=20, pady=(15, 10))

        ctk.CTkLabel(
            table_header,
            text="Hasil Pengecekan",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")

        res_btn_frame = ctk.CTkFrame(table_header, fg_color="transparent")
        res_btn_frame.pack(side="right")

        self.clear_import_btn = ctk.CTkButton(
            res_btn_frame,
            text="Clear Data",
            width=100,
            command=self.clear_import_data,
            fg_color="#B71C1C",
            hover_color="#8B0000",
            state="disabled",
        )
        self.clear_import_btn.pack(side="left", padx=(0, 10))

        self.copy_import_btn = ctk.CTkButton(
            res_btn_frame,
            text="Copy Table",
            width=100,
            command=self.copy_import_results,
            fg_color="gray",
            state="disabled",
        )
        self.copy_import_btn.pack(side="left", padx=(0, 10))

        self.export_import_btn = ctk.CTkButton(
            res_btn_frame,
            text="Export Excel",
            width=100,
            command=self.export_import_results,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
            state="disabled",
        )
        self.export_import_btn.pack(side="left")

        # Treeview
        tree_container = ctk.CTkFrame(table_frame)
        tree_container.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        self.import_tree = ttk.Treeview(
            tree_container,
            columns=("No", "Referensi", "Status", "Validation"),
            show="headings",
            height=10,
        )

        self.import_tree.heading("No", text="No")
        self.import_tree.heading("Referensi", text="Referensi")
        self.import_tree.heading("Status", text="Status")
        self.import_tree.heading("Validation", text="Hasil Validasi")

        self.import_tree.column("No", width=50, anchor="center")
        self.import_tree.column("Referensi", width=150, anchor="w")
        self.import_tree.column("Status", width=100, anchor="center")
        self.import_tree.column("Validation", width=400, anchor="w")

        scrolly = ttk.Scrollbar(
            tree_container, orient="vertical", command=self.import_tree.yview
        )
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
        mode = self.import_mode_var.get()

        # Disable browser controls for offline mode
        if mode == "offline":
            self.launch_import_btn.configure(state="disabled")
            self.use_proxy_import_var.set(False)
            # Enable start button for offline mode (no browser needed)
            self.start_import_btn.configure(state="normal")
        else:
            # Enable browser controls for online modes
            if self.browser_running:
                self.launch_import_btn.configure(state="normal")
                self.start_import_btn.configure(state="normal")
            else:
                self.launch_import_btn.configure(state="normal")
                self.start_import_btn.configure(state="disabled")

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

    def _update_ui_after_browser_change(self, running: bool):
        # Override Base method to include our buttons
        super()._update_ui_after_browser_change(running)

        text = "Stop Browser" if running else "Launch Browser"
        fg_color = "#B71C1C" if running else "#2B7A0B"
        hover_color = "#8B0000" if running else "#1F5A08"

        self.launch_import_btn.configure(
            text=text, state="normal", fg_color=fg_color, hover_color=hover_color
        )
        self.start_import_btn.configure(state="normal" if running else "disabled")

    """ # Override _update_ui_after_browser_change is tricky because it's already defined.
    # I should instead update the existing method to handle new buttons.
    # But for now, I'll update them manually in toggle_browser_import or hook into the generic update.
    # The existing _update_ui_after_browser_change calls specific buttons.
    # I will MODIFY the existing _update_ui_after_browser_change later.
    # For now, let's keep the helper methods here.
    """

    def start_import_process(self):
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

        self.process_running = True
        self.stop_process_requested = False

        self.start_import_btn.configure(state="disabled")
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
                    self.after(0, self.refresh_import_table)
                    self.notifications.success("Proses selesai!")
                else:
                    self.notifications.error("Proses gagal atau dihentikan.")

            except Exception as e:
                log.error(f"Import process error: {e}")
                self.notifications.error(f"Error: {e}")
            finally:
                self.process_running = False
                self.current_action = None
                self.start_import_btn.configure(state="normal")
                self.launch_import_btn.configure(state="normal")
                self.stop_import_btn.configure(state="disabled")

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
        self.process_running = True
        self.stop_process_requested = False

        self.start_import_btn.configure(state="disabled")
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

                    self.after(0, self.refresh_import_table)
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
                self.process_running = False
                self.current_action = None
                self.start_import_btn.configure(state="normal")
                self.stop_import_btn.configure(state="disabled")

        threading.Thread(target=process_thread, daemon=True).start()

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
        """Create Settings tab for managing Coretax Credentials"""
        tab = self.tabview.tab("Settings")

        # Container
        container = ctk.CTkFrame(tab)
        container.pack(fill="both", expand=True, padx=20, pady=20)

        # Title
        title_label = ctk.CTkLabel(
            container,
            text="Coretax Credentials Manager",
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        title_label.pack(anchor="w", padx=20, pady=(10, 20))

        # Account Selection
        account_frame = ctk.CTkFrame(container, fg_color="transparent")
        account_frame.pack(fill="x", padx=20, pady=(0, 10))

        account_label = ctk.CTkLabel(
            account_frame, text="Select Account:", font=ctk.CTkFont(size=12)
        )
        account_label.pack(anchor="w", pady=(0, 5))

        self.account_var = ctk.StringVar()
        self.account_menu = ctk.CTkOptionMenu(
            account_frame,
            variable=self.account_var,
            values=["Default"],
            command=self.on_account_change,
            width=260,  # Reduced width to fit button
        )
        self.account_menu.pack(side="left", padx=(0, 10))

        self.add_account_btn = ctk.CTkButton(
            account_frame,
            text="➕ New",
            command=self.add_new_account,
            width=60,
            fg_color="#1f6aa5",
            hover_color="#144870",
        )
        self.add_account_btn.pack(side="left")

        # Credentials Form
        form_frame = ctk.CTkFrame(container, fg_color="transparent")
        form_frame.pack(fill="x", padx=20, pady=10)

        # Username
        username_label = ctk.CTkLabel(
            form_frame, text="Username:", font=ctk.CTkFont(size=12)
        )
        username_label.pack(anchor="w", pady=(0, 5))

        self.username_entry = ctk.CTkEntry(
            form_frame, width=300, placeholder_text="Enter Coretax Username"
        )
        self.username_entry.pack(anchor="w", pady=(0, 15))

        # Password
        password_label = ctk.CTkLabel(
            form_frame, text="Password:", font=ctk.CTkFont(size=12)
        )
        password_label.pack(anchor="w", pady=(0, 5))

        self.password_entry = ctk.CTkEntry(
            form_frame, width=300, placeholder_text="Enter Coretax Password", show="*"
        )
        self.password_entry.pack(anchor="w", pady=(0, 20))

        # Browser Settings Section
        browser_section_label = ctk.CTkLabel(
            form_frame, text="Browser Settings", font=ctk.CTkFont(size=13, weight="bold")
        )
        browser_section_label.pack(anchor="w", pady=(5, 10))

        version_main_label = ctk.CTkLabel(
            form_frame, text="Version Main:", font=ctk.CTkFont(size=12)
        )
        version_main_label.pack(anchor="w", pady=(0, 5))

        self.browser_version_main_entry = ctk.CTkEntry(
            form_frame,
            width=300,
            placeholder_text="auto",
        )
        self.browser_version_main_entry.pack(anchor="w", pady=(0, 5))

        version_main_hint = ctk.CTkLabel(
            form_frame,
            text="Kosongkan untuk deteksi otomatis (auto)",
            font=ctk.CTkFont(size=10),
            text_color="gray",
        )
        version_main_hint.pack(anchor="w", pady=(0, 15))

        # Save Button
        self.save_settings_btn = ctk.CTkButton(
            form_frame,
            text="💾 Save & Activate",
            command=self.save_settings,
            width=150,
            height=35,
            fg_color="#2B7A0B",
            hover_color="#1F5A08",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.save_settings_btn.pack(anchor="w", pady=(10, 0))

        # Info Label
        info_label_1 = ctk.CTkLabel(
            container,
            text="Akun yang dipilih akan menjadi akun AKTIF untuk proses otomatisasi.",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="gray",
        )
        info_label_1.pack(anchor="w", padx=20, pady=(20, 0))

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

            version_main = normalize_version_main(config.get("browser.version_main"))

            self.browser_version_main_entry.delete(0, "end")
            if version_main is not None:
                self.browser_version_main_entry.insert(0, str(version_main))

            self.add_log("Settings UI loaded with account data")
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
            import yaml

            config_path = Path("config/settings.yaml")
            with open(config_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(config.all, f, default_flow_style=False, sort_keys=False)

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
        except Exception as e:
            log.error(f"Error loading account details: {e}")

    def save_settings(self):
        """Save credentials and update active account"""
        try:
            current_account_name = self.account_menu.get()
            username = self.username_entry.get().strip()
            password = self.password_entry.get().strip()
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
            config.set("browser.version_main", version_main_value)

            accounts = config.get("coretax.accounts", [])
            # Find and update the specific account
            updated = False
            new_accounts = []
            for acc in accounts:
                if acc.get("name") == current_account_name:
                    acc["username"] = username
                    acc["password"] = password
                    updated = True
                new_accounts.append(acc)

            if not updated:
                # Should not happen normally if populated from valid list
                new_accounts.append(
                    {
                        "name": current_account_name,
                        "username": username,
                        "password": password,
                    }
                )

            config.set("coretax.accounts", new_accounts)

            # Persist to disk
            import yaml

            config_path = Path("config/settings.yaml")
            if not config_path.exists():
                base_dir = config.get_executable_dir()
                config_path = base_dir / "config/settings.yaml"

            config_path.parent.mkdir(parents=True, exist_ok=True)

            # Save entire config
            final_config = config.all

            with open(config_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(
                    final_config, f, default_flow_style=False, sort_keys=False
                )

            self.notifications.success(
                f"Account '{current_account_name}' updated and activated!"
            )
            self.add_log(
                f"Credentials for '{current_account_name}' saved and set as active. Browser version_main: {version_main_value}"
            )

        except Exception as e:
            log.error(f"Error saving settings: {e}")
            self.notifications.error(f"Failed to save credentials: {e}")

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
                        available_cols = ", ".join(df.columns)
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

                    for idx, row in df.iterrows():
                        try:
                            # Use new cleaning functions to handle decimal artifacts
                            nik_raw = row["NIK"] if pd.notna(row["NIK"]) else None
                            npwp_raw = row["NPWP"] if pd.notna(row["NPWP"]) else None

                            # Clean the data using our new functions (includes TRIM)
                            nik = CekNikNpwpAction.clean_nik_data(nik_raw)
                            npwp = CekNikNpwpAction.clean_npwp_data(npwp_raw)

                            # Log cleaning actions if data was modified
                            if nik_raw is not None and str(nik_raw).strip() != nik:
                                cleaned_count += 1
                            if npwp_raw is not None and str(npwp_raw).strip() != npwp:
                                cleaned_count += 1

                            # Rows with neither NIK nor NPWP are errors (not silently dropped)
                            if not nik and not npwp:
                                log.warning(
                                    f"Baris {idx + 2}: NIK dan NPWP kosong, dilewati"
                                )
                                error_count += 1
                            else:
                                # Check if status column exists (case-insensitive)
                                status_col = None
                                for col in df.columns:
                                    if col.upper() == "STATUS":
                                        status_col = col
                                        break

                                # Check if Nama column exists (case-insensitive)
                                nama_col = None
                                for col in df.columns:
                                    if col.upper() == "NAMA":
                                        nama_col = col
                                        break

                                # Preserve VALID status and Nama from Excel if present
                                existing_status = ""
                                existing_nama = ""

                                if status_col:
                                    existing_status = (
                                        str(row.get(status_col, "")).strip().upper()
                                    )

                                if nama_col and pd.notna(row.get(nama_col)):
                                    existing_nama = str(row.get(nama_col, "")).strip()

                                # Determine final status
                                if existing_status == "VALID":
                                    # Preserve VALID status from Excel
                                    status = "Valid"
                                    nama = (
                                        existing_nama  # Preserve nama for valid entries
                                    )
                                    already_valid_count += 1
                                else:
                                    # Format check on every non-empty ID:
                                    # NIK must be 16 digits, NPWP 15 or 16 digits
                                    nik_format_ok = (
                                        not nik or CekNikNpwpAction.validate_nik(nik)
                                    )
                                    npwp_format_ok = (
                                        not npwp
                                        or CekNikNpwpAction.validate_npwp(npwp)
                                    )

                                    if not (nik_format_ok and npwp_format_ok):
                                        status = "Invalid"
                                        nama = ""
                                        invalid_count += 1
                                    else:
                                        status = "Pending"
                                        nama = ""

                                new_data.append(
                                    {
                                        "nik": nik,
                                        "npwp": npwp,
                                        "status": status,
                                        "nama": nama,
                                    }
                                )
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

        # Clean the input data
        nik = CekNikNpwpAction.clean_nik_data(nik_raw) if nik_raw else ""
        npwp = CekNikNpwpAction.clean_npwp_data(npwp_raw) if npwp_raw else ""

        # Log cleaning if data was modified
        if nik_raw and nik_raw != nik:
            log.info(f"Cleaned manual NIK: '{nik_raw}' -> '{nik}'")
        if npwp_raw and npwp_raw != npwp:
            log.info(f"Cleaned manual NPWP: '{npwp_raw}' -> '{npwp}'")

        # Validate cleaned data
        nik_valid = CekNikNpwpAction.validate_nik(nik) if nik else False
        npwp_valid = CekNikNpwpAction.validate_npwp(npwp) if npwp else False

        status = "Valid" if (nik_valid and npwp_valid) else "Invalid"

        # Add to data
        self.nik_npwp_data.append({"nik": nik, "npwp": npwp, "status": status})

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
            status = data.get("status", "Unknown")

            tags = (status,) if status in ("Invalid", "Error") else ()
            self.tree.insert("", "end", values=(idx, nik, npwp_formatted, nama, status), tags=tags)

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
            df = pd.DataFrame(self.nik_npwp_data)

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
            text=message, text_color=colors.get(status_type, "gray")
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
        self.process_running = True
        self.stop_process_requested = False

        # Disable buttons during validation, enable stop button
        self.start_validation_button.configure(state="disabled")
        self.launch_button_nik.configure(state="disabled")
        self.stop_validation_button.configure(state="normal")

        def validation_thread():
            try:
                self.app_state = AppState.PROCESSING

                # Create NIK NPWP action
                page = self.browser_controller.get_page()
                action = CekNikNpwpAction(
                    tax_type=None,  # Not used for this action
                    driver=page,
                    nik_npwp_data=self.nik_npwp_data,
                )
                self.current_action = action

                # Set progress callback
                def progress_callback(message, percentage):
                    self.update_nik_npwp_status(message, "info")
                    self.add_log(message)

                action.set_progress_callback(progress_callback)

                # Execute validation
                success = action.execute()

                if self.stop_process_requested:
                    self.app_state = AppState.IDLE
                    self.update_nik_npwp_status(
                        "Proses dihentikan oleh user", "warning"
                    )
                    self.add_log("Proses dihentikan oleh user")
                elif success:
                    self.app_state = AppState.COMPLETED
                    self.update_nik_npwp_status(
                        "Validasi selesai! Refresh tabel untuk melihat hasil.",
                        "success",
                    )
                    self.add_log("Validasi selesai! Refresh tabel untuk melihat hasil.")
                    # Refresh table to show validation results
                    self.refresh_nik_npwp_table()
                else:
                    self.app_state = AppState.ERROR
                    self.update_nik_npwp_status("Validasi gagal!", "error")
                    self.add_log("Validasi gagal!")

            except Exception as e:
                log.error(f"Error in validation process: {e}")
                self.update_nik_npwp_status(f"ERROR: {str(e)}", "error")
                self.add_log(f"ERROR: {str(e)}")
                self.app_state = AppState.ERROR

            finally:
                self.process_running = False
                self.current_action = None

                # Re-enable buttons
                self.start_validation_button.configure(state="normal")
                self.launch_button_nik.configure(state="normal")
                self.stop_validation_button.configure(state="disabled")

        thread = threading.Thread(target=validation_thread, daemon=True)
        thread.start()

    def stop_nik_npwp_validation(self):
        """Stop the NIK NPWP validation process"""
        if not self.process_running or not self.current_action:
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
            status_callback: Callback for status updates (msg, type)
        """
        status_callback("Meluncurkan browser...", "info")
        self._set_browser_buttons_state("disabled")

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

                    status_callback(
                        "Browser siap! Silakan login ke CoreTax.", "success"
                    )
                    if (
                        status_callback != self.add_log
                    ):  # Don't duplicate if callback is add_log
                        self.add_log("Browser siap! Silakan login ke CoreTax.")

                    self._update_ui_after_browser_change(running=True)
                else:
                    status_callback("ERROR: Gagal meluncurkan browser", "error")
                    self.add_log("ERROR: Gagal meluncurkan browser")
                    self._set_browser_buttons_state("normal")

            except Exception as e:
                log.error(f"Error launching browser: {e}")
                status_callback(f"ERROR: {str(e)}", "error")
                self.add_log(f"ERROR: {str(e)}")
                self._set_browser_buttons_state("normal")

        thread = threading.Thread(target=launch_thread, daemon=True)
        thread.start()

    def _stop_browser_generic(self, status_callback: Callable):
        """
        Generic browser stop handler

        Args:
            status_callback: Callback for status updates (msg, type)
        """
        status_callback("Menutup browser...", "info")
        self._set_browser_buttons_state("disabled")

        try:
            if self.browser_controller:
                self.browser_controller.close()
                self.browser_controller = None

            self.browser_running = False
            self.app_state = AppState.IDLE

            self._update_ui_after_browser_change(running=False)
            status_callback("Browser ditutup", "info")

        except Exception as e:
            log.error(f"Error stopping browser: {e}")
            status_callback(f"ERROR: {str(e)}", "error")
            self._set_browser_buttons_state("normal")

    def _set_browser_buttons_state(self, state: str):
        """Set state of all browser launch buttons"""
        self.launch_button.configure(state=state)
        self.launch_button_nik.configure(state=state)

    def _update_ui_after_browser_change(self, running: bool):
        """
        Update all UI elements after browser state change

        Args:
            running: Whether browser is running
        """
        # Button text and color
        text = "Stop Browser" if running else "Launch Browser"
        fg_color = "#B71C1C" if running else "#2B7A0B"
        hover_color = "#8B0000" if running else "#1F5A08"

        # Update CoreTax tab button
        self.launch_button.configure(
            text=text, state="normal", fg_color=fg_color, hover_color=hover_color
        )
        self.start_button.configure(state="normal" if running else "disabled")

        # Update NIK NPWP tab button
        self.launch_button_nik.configure(
            text=text, state="normal", fg_color=fg_color, hover_color=hover_color
        )
        self.start_validation_button.configure(
            state="normal" if running else "disabled"
        )

        # Update Import tab button
        if hasattr(self, "launch_import_btn"):
            self.launch_import_btn.configure(
                text=text, state="normal", fg_color=fg_color, hover_color=hover_color
            )
            self.start_import_btn.configure(state="normal" if running else "disabled")

    def toggle_process(self):
        """Toggle process start/stop"""
        if not self.process_running:
            self.start_process()
        else:
            self.stop_process()

    def start_process(self):
        """Start automation process"""
        if not self.browser_controller or not self.browser_controller.is_running:
            self.add_log("ERROR: Browser belum diluncurkan!")
            return

        # Get selections
        tax_type_value = self.tax_type_var.get()
        action_value = self.action_var.get()

        self.selected_tax_type = next(
            (t for t in TaxType if t.value == tax_type_value), None
        )
        self.selected_action = next(
            (a for a in ActionType if a.value == action_value), None
        )

        self.add_log(f"Memulai proses: {self.selected_action.value}")
        self.add_log(f"Tipe Pajak: {self.selected_tax_type.value}")
        self.add_log(f"Masa Pajak: {self.bulan_var.get()} {self.tahun_var.get()}")

        self.process_running = True
        self.stop_process_requested = False

        # Update button to Stop Process
        self.start_button.configure(
            text="Stop Process", fg_color="#B71C1C", hover_color="#8B0000"
        )

        def process_thread():
            try:
                self.app_state = AppState.PROCESSING

                # Create appropriate action
                action = self.create_action()
                self.current_action = action

                if action:
                    # Set progress callback
                    action.set_progress_callback(self.update_progress)

                    # Execute action
                    success = action.execute()

                    if self.stop_process_requested:
                        self.app_state = AppState.IDLE
                        self.add_log("Proses dihentikan oleh user")
                    elif success:
                        self.app_state = AppState.COMPLETED
                        self.add_log("Proses selesai dengan sukses!")
                    else:
                        self.app_state = AppState.ERROR
                        self.add_log("Proses gagal!")
                else:
                    self.add_log("ERROR: Action tidak valid")

            except Exception as e:
                log.error(f"Error in process: {e}")
                self.add_log(f"ERROR: {str(e)}")
                self.app_state = AppState.ERROR

            finally:
                self.process_running = False
                self.current_action = None

                # Reset button to Start Process
                self.start_button.configure(
                    text="Start Process", fg_color="#1f6aa5", hover_color="#144870"
                )

        thread = threading.Thread(target=process_thread, daemon=True)
        thread.start()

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

        # Get selected masa pajak
        selected_bulan = self.bulan_var.get()
        selected_tahun = self.tahun_var.get()

        if self.selected_action == ActionType.DOWNLOAD_PDF:
            return DownloadPDFAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                masa_pajak_bulan=selected_bulan,
                masa_pajak_tahun=selected_tahun,
                mode=self.mode_var.get(),
            )

        elif self.selected_action == ActionType.GET_DATA_JSON:
            return GetDataAction(
                self.selected_tax_type,
                page,
                output_format="json",
                browser_controller=self.browser_controller,
                masa_pajak_bulan=selected_bulan,
                masa_pajak_tahun=selected_tahun,
            )

        elif self.selected_action == ActionType.GET_DATA_XLSX:
            return GetDataAction(
                self.selected_tax_type,
                page,
                output_format="xlsx",
                browser_controller=self.browser_controller,
                masa_pajak_bulan=selected_bulan,
                masa_pajak_tahun=selected_tahun,
            )

        elif self.selected_action == ActionType.GET_DETAIL_DATA_JSON:
            return GetDetailDataAction(
                self.selected_tax_type,
                page,
                output_format="json",
                browser_controller=self.browser_controller,
            )

        elif self.selected_action == ActionType.GET_DETAIL_DATA_XLSX:
            return GetDetailDataAction(
                self.selected_tax_type,
                page,
                output_format="xlsx",
                browser_controller=self.browser_controller,
            )

        elif self.selected_action == ActionType.DOWNLOAD_XLSX:
            return DownloadXLSXAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                masa_pajak_bulan=selected_bulan,
                masa_pajak_tahun=selected_tahun,
                mode=self.mode_var.get(),
            )

        elif self.selected_action == ActionType.DOWNLOAD_XML_MONITORING:
            return DownloadXMLMonitoringAction(
                self.selected_tax_type,
                page,
                browser_controller=self.browser_controller,
                masa_pajak_bulan=selected_bulan,
                masa_pajak_tahun=selected_tahun,
                mode=self.mode_var.get(),
            )

        return None

    def update_progress(self, message: str, percentage: int, add_to_log: bool = True):
        """Update progress bar and label

        Args:
            message: Progress message
            percentage: Progress percentage (0-100)
            add_to_log: Whether to add message to log (default True)
        """
        self.progress_bar.set(percentage / 100)
        self.progress_label.configure(text=message)
        if add_to_log:
            self.add_log(message)

    def add_log(self, message: str):
        """Add message to log (avoids duplicates)"""
        # Avoid duplicate consecutive messages
        current_text = self.log_text.get("end-2l", "end-1l").strip()
        if current_text != message:
            self.log_text.insert("end", f"{message}\n")
            self.log_text.see("end")

    def check_update(self, silent=False):
        """Check for application updates"""
        from tkinter import messagebox

        from src.core.updater import Updater

        update_path = config.get("update.path", "")

        # Allow check even without update path configured (will show current version)
        if not silent:
            self.update_btn.configure(state="disabled", text="⏳ Checking...")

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
                                text="Update Available!",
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
                            state="normal", text="🔄 Check Update"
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
                            state="normal", text="🔄 Check Update"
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
            self.update_btn.configure(state="normal", text="🔄 Check Update")

    def start_update_process(self, updater, file_path):
        """
        Starts the download and update process with progress visualization.
        """
        self.add_log("Starting update process...")
        self.update_btn.configure(state="disabled", text="⬇ Downloading...")

        # Repurpose the progress bar
        self.progress_bar.set(0)
        self.progress_label.configure(text="Downloading update...")

        def update_thread():
            try:

                def progress_callback(current, total):
                    percentage = current / total
                    # Update UI in main thread
                    self.after(0, lambda: self.progress_bar.set(percentage))
                    self.after(
                        0,
                        lambda: self.progress_label.configure(
                            text=f"Downloading update: {int(percentage * 100)}%"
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
                    lambda: self.progress_label.configure(text="Installing update..."),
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
                        state="normal", text="🔄 Check Update"
                    ),
                )
                self.after(
                    0, lambda: self.progress_label.configure(text="Update failed.")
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
