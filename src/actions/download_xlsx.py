"""Download XLSX action handler"""

import time
from datetime import datetime
from pathlib import Path
from typing import List

from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from src.actions.base_action import BaseAction
from src.models.enums import TaxType
from src.utils.data_handler import DataHandler
from src.utils.logger import log


class DownloadXLSXAction(BaseAction):
    """
    Handles XLSX download automation with pagination and merging.

    Flow:
    1. Navigate & Filter (Auto mode)
    2. For each page:
       - Click Export (Excel icon)
       - Wait for download
       - Rename file
       - Next page
    3. Merge all downloaded files
    """

    def __init__(
        self,
        tax_type,
        driver,
        browser_controller=None,
        masa_pajak_bulan=None,
        masa_pajak_tahun=None,
        mode="auto",
    ):
        """Initialize XLSX download action"""
        super().__init__(tax_type, driver, browser_controller)
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun
        self.mode = mode
        self.data_handler = DataHandler()
        self.downloaded_files: List[str] = []
        self.xlsx_dir = self.data_handler.xlsx_dir

    def execute(self) -> bool:
        """
        Execute XLSX download action

        Returns:
            bool: True if successful
        """
        try:
            # Ensure download directory exists
            self.xlsx_dir.mkdir(parents=True, exist_ok=True)

            # FORCE download behavior using CDP to ensure no save dialog appears
            try:
                params = {
                    "behavior": "allow",
                    "downloadPath": str(self.xlsx_dir.absolute()),
                }
                # Check if driver supports execute_cdp_cmd (Chrome/Edge)
                if hasattr(self.driver, "execute_cdp_cmd"):
                    self.driver.execute_cdp_cmd("Page.setDownloadBehavior", params)
                    log.info(
                        f"CDP download behavior set to: {self.xlsx_dir.absolute()}"
                    )
            except Exception as e:
                log.warning(f"Failed to set CDP download behavior: {e}")

            success = False
            if self.mode == "manual":
                success = self._execute_manual()
            else:
                success = self._execute_auto()

            # Merge files if we have downloaded any
            if self.downloaded_files:
                self.update_progress("Menggabungkan file Excel...", 90)
                self._merge_files()

            return success

        except Exception as e:
            log.error(f"Error executing Download XLSX: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _execute_auto(self) -> bool:
        """Execute automated download mode"""
        try:
            self.update_progress("Navigasi ke Dashboard...", 5)

            # Navigate and Apply Filters
            if not self._navigate_and_filter():
                return False

            self.update_progress("Memulai download Excel...", 20)
            page_number = 1

            while True:
                # Check stop request
                if self.is_stop_requested():
                    log.info("Stop requested")
                    self.update_progress("Proses dihentikan oleh user", 0)
                    return False

                log.info(f"Processing page {page_number}...")
                self.update_progress(
                    f"Memproses halaman {page_number}...", 20 + (page_number * 5)
                )

                # Wait for database/table to load
                if not self.wait_for_element("table tbody", timeout=10000):
                    log.error("Tabel tidak ditemukan")
                    if page_number == 1:
                        self.update_progress(
                            "ERROR: Tabel tidak ditemukan/Data kosong", 0
                        )
                        return False
                    break  # Assume end of data if table gone? Or error.

                # 1. Capture initial file state
                initial_count = len(
                    [
                        f
                        for f in self.xlsx_dir.glob("*.xlsx")
                        if not f.name.startswith("~$")
                    ]
                )

                # 2. Find and Click Export Button
                # The button has icon="pi pi-file-excel"
                export_btn = self._find_export_button()
                if not export_btn:
                    log.error(f"Export button not found on page {page_number}")
                    # If we can't find export button, maybe no data?
                    # But we saw table.
                    return False

                # Click Export
                self.update_progress(
                    f"Mengunduh Excel halaman {page_number}...", 25 + (page_number * 5)
                )
                try:
                    export_btn.click()
                except Exception as e:
                    # Try JS click
                    self.driver.execute_script("arguments[0].click();", export_btn)

                # 3. Wait for new file
                new_file = self._wait_for_new_file(initial_count)
                if not new_file:
                    log.error(f"Timeout waiting for download on page {page_number}")
                    return False

                # 4. Rename file
                renamed_path = self._rename_downloaded_file(new_file)
                if renamed_path:
                    self.downloaded_files.append(str(renamed_path))
                    log.info(f"File downloaded and renamed to: {renamed_path.name}")

                # 5. Check Pagination
                has_next = self.navigate_next_page()
                if not has_next:
                    log.info("No more pages")
                    break

                page_number += 1
                time.sleep(2)  # Wait for reload

            self.update_progress(
                f"Selesai download ({len(self.downloaded_files)} file).", 90
            )
            return True

        except Exception as e:
            log.error(f"Error in auto mode: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _execute_manual(self) -> bool:
        """
        Execute manual download mode.
        Monitors for new files and renames them until stopped.
        """
        try:
            self.update_progress("Mode Manual: Silakan klik tombol Excel...", 10)

            # Navigate if needed, or assume user is there?
            # PDF action navigates in manual mode too, so let's do it for convenience
            if not self._navigate_and_filter():
                return False

            self.update_progress(
                "Menunggu download file (klik Stop untuk selesai)...", 30
            )

            # Monitoring loop
            initial_files = {f: f.stat().st_mtime for f in self.xlsx_dir.glob("*.xlsx")}

            while True:
                if self.is_stop_requested():
                    break

                # Check for new files
                current_files = list(self.xlsx_dir.glob("*.xlsx"))
                new_file = None

                for f in current_files:
                    if f.name.startswith("~$"):
                        continue  # Skip temp office files

                    if f not in initial_files or f.stat().st_mtime > initial_files.get(
                        f, 0
                    ):
                        # Ensure it's not a browser temp file
                        if not f.name.endswith((".crdownload", ".tmp", ".part")):
                            new_file = f
                            break

                if new_file:
                    # Wait a bit for file close
                    time.sleep(1)
                    renamed_path = self._rename_downloaded_file(new_file)
                    if renamed_path:
                        self.downloaded_files.append(str(renamed_path))
                        self.update_progress(
                            f"File terdeteksi: {renamed_path.name}", 50
                        )

                    # Update initial state
                    initial_files = {
                        f: f.stat().st_mtime for f in self.xlsx_dir.glob("*.xlsx")
                    }

                time.sleep(1)

            return True

        except Exception as e:
            log.error(f"Error in manual mode: {e}")
            return False

    def _navigate_and_filter(self):
        """Helper to handle common navigation and filtering (Same as PDF Action)"""
        try:
            # 1. Navigation Step 1: Dashboard
            try:
                dashboard_link = self.driver.find_element(
                    By.CSS_SELECTOR,
                    'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]',
                )
                dashboard_li = dashboard_link.find_element(By.XPATH, "./..")
                dashboard_li.click()
                self.update_progress("Menunggu loading Dashboard...", 10)
                time.sleep(5)
            except Exception as e:
                log.error(f"Failed navigation to Dashboard: {e}")

            # 2. Navigation Step 2: Target Page
            try:
                if self.tax_type == TaxType.PAJAK_KELUARAN:
                    target_href = "output-tax"
                elif self.tax_type == TaxType.PAJAK_MASUKAN:
                    target_href = "input-tax"
                elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                    target_href = "output-return"
                elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                    target_href = "input-return"
                else:
                    target_href = "output-tax"

                target_link = self.driver.find_element(
                    By.CSS_SELECTOR,
                    f'li a[href*="/e-invoice-portal/id-ID/{target_href}"]',
                )
                target_li = target_link.find_element(By.XPATH, "./..")
                target_li.click()

                self.update_progress(f"Menunggu loading halaman...", 15)
                time.sleep(5)
            except Exception as e:
                log.error(f"Failed navigation to Target Page: {e}")

            time.sleep(3)

            # 4. Apply Filters
            if self.masa_pajak_tahun or self.masa_pajak_bulan:
                self.update_progress("Menerapkan filter...", 20)
                try:
                    # Year Filter
                    if self.masa_pajak_tahun:
                        year_input = self.driver.find_element(
                            By.CSS_SELECTOR, "#filterTaxInvoiceYear input"
                        )
                        year_input.click()
                        year_input.clear()
                        year_input.send_keys(self.masa_pajak_tahun)

                    # Month Filter
                    if self.masa_pajak_bulan:
                        # Clear existing
                        try:
                            clear_icon = self.driver.find_element(
                                By.CSS_SELECTOR,
                                "#filterTaxInvoicePeriod .p-dropdown-clear-icon.pi.pi-times",
                            )
                            clear_icon.click()
                        except NoSuchElementException:
                            pass

                        period_dropdown = self.driver.find_element(
                            By.ID, "filterTaxInvoicePeriod"
                        )
                        period_dropdown.click()

                        period_input = self.driver.switch_to.active_element
                        period_input.send_keys(self.masa_pajak_bulan)
                        time.sleep(1)
                        period_input.send_keys(Keys.ARROW_DOWN)
                        period_input.send_keys(Keys.ENTER)

                except Exception as e:
                    log.error(f"Failed to apply filters: {e}")
                    self.update_progress(
                        "Gagal menerapkan filter, mencoba lanjut...", 25
                    )

            # 5. Always Refresh to load data
            self.update_progress("Merefresh data...", 25)
            try:
                refresh_btn = self.driver.find_element(
                    By.CSS_SELECTOR, 'button[icon="pi pi-refresh"]'
                )
                refresh_btn.click()
            except Exception as e:
                log.warning(f"Failed to click refresh: {e}")

            self.update_progress("Menunggu data table...", 28)
            time.sleep(3)

            # Wait for table
            if not self.wait_for_element("table tbody", timeout=10000):
                log.warning("Table not found after refresh")

            return True
        except Exception as e:
            log.error(f"Navigation/Filter failed: {e}")
            return False

    def _find_export_button(self):
        """Find the Excel export button"""
        selectors = [
            'button[icon="pi pi-file-excel"]',
            "button.p-button-icon-only:has(span.pi.pi-file-excel)",
            ".pi-file-excel",
        ]

        for sel in selectors:
            try:
                btns = self.driver.find_elements(By.CSS_SELECTOR, sel)
                for btn in btns:
                    if btn.is_displayed() and btn.is_enabled():
                        # Sometimes the icon is inside the button, sometimes it IS the element
                        # If we found the icon 'pi-file-excel', the clickable is usually the parent button
                        if "pi-file-excel" in btn.get_attribute("class"):
                            # If this element is the icon span, get parent button
                            if btn.tag_name == "span":
                                return btn.find_element(By.XPATH, "./..")
                        return btn
            except:
                continue
        return None

    def _wait_for_new_file(self, initial_count, timeout=60):
        """Wait for new file to appear in download directory"""
        start = time.time()
        while time.time() - start < timeout:
            current = [
                f for f in self.xlsx_dir.glob("*.xlsx") if not f.name.startswith("~$")
            ]
            if len(current) > initial_count:
                # Get the newest file
                file = max(current, key=lambda f: f.stat().st_mtime)

                # Check temp files
                temps = list(self.xlsx_dir.glob("*.crdownload")) + list(
                    self.xlsx_dir.glob("*.tmp")
                )
                if not temps:
                    return file

            time.sleep(1)
        return None

    def _rename_downloaded_file(self, original_path: Path) -> Path:
        """
        Rename file to format: tipe-pajak_tanggal-hari-ini.xlsx
        """
        try:
            today_str = datetime.now().strftime("%Y-%m-%d")

            # Determine prefix
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                prefix = "pk"
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                prefix = "pm"
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                prefix = "rpk"
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                prefix = "rpm"
            else:
                prefix = "pk"

            new_name = f"{prefix}_{today_str}.xlsx"
            new_path = self.xlsx_dir / new_name

            # Handle collision
            counter = 1
            while new_path.exists():
                new_name = f"{prefix}_{today_str}_{counter}.xlsx"
                new_path = self.xlsx_dir / new_name
                counter += 1

            original_path.rename(new_path)
            return new_path

        except Exception as e:
            log.error(f"Error renaming {original_path}: {e}")
            return original_path

    def _merge_files(self):
        """Merge all downloaded files into one"""
        try:
            today_str = datetime.now().strftime("%Y-%m-%d")

            # Determine prefix
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                prefix = "pk"
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                prefix = "pm"
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                prefix = "rpk"
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                prefix = "rpm"
            else:
                prefix = "pk"

            output_filename = f"{prefix}_{today_str}_merged.xlsx"

            self.data_handler.merge_xlsx_files(self.downloaded_files, output_filename)
            self.update_progress(f"File berhasil digabungkan: {output_filename}", 100)

        except Exception as e:
            log.error(f"Error merging files: {e}")
            self.update_progress(f"Gagal menggabungkan file: {e}", 100)
