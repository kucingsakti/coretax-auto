"""Action handler for Cek Import CoreTax feature"""

import time
import re
from typing import Optional, List, Dict
from pathlib import Path
import pandas as pd
import xml.etree.ElementTree as ET
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from src.actions.base_action import BaseAction
from src.models.enums import TaxType
from src.utils.logger import log
from src.utils.paths import get_app_dir
from src.utils.excel_io import read_excel_text, cell_to_text


class CekImportCoreTaxAction(BaseAction):
    """Action for managing Import CoreTax verification"""

    def __init__(self, tax_type: TaxType, driver, file_path: str, browser_controller=None, masa_pajak_bulan=None, masa_pajak_tahun=None):
        """
        Initialize Cek Import CoreTax action

        Args:
            tax_type: Type of tax
            driver: Selenium WebDriver instance
            file_path: Path to the input file (.xlsx or .xml)
            browser_controller: Browser controller instance
            masa_pajak_bulan: Month for tax period
            masa_pajak_tahun: Year for tax period
        """
        super().__init__(tax_type, driver, browser_controller)
        self.file_path = file_path
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun
        self.data = []  # List of dicts: {referensi, status, validation_result, ...}
        self.target_referensi_set = set() # For O(1) lookup
        self.found_referensi_set = set() # Keep track of what we found

    def execute(self) -> bool:
        """
        Execute the validation process:
        1. Parse File
        2. Navigate & Filter
        3. Iterate Pages & Validate
        """
        try:
            # 1. Parse File
            if not self._parse_file():
                return False

            if not self.data:
                self.update_progress("Tidak ada data valid dari file import.", 100)
                return False

            total_items = len(self.data)
            self.update_progress(f"File terload: {total_items} item. Memulai navigasi...", 5)

            # 2. Navigate and Filter
            if not self._navigate_and_filter():
                return False

            # 3. Iterate Pages
            page_number = 1
            while True:
                if self.is_stop_requested():
                    self.update_progress("Proses dihentikan oleh user.", 0)
                    return False

                self.update_progress(f"Memproses halaman {page_number}...", 10 + (page_number % 80)) # Simple progress calc
                log.info(f"Processing page {page_number}")

                # Wait for table
                if not self.wait_for_element("table tbody", timeout=10000):
                    log.error("Tabel tidak ditemukan")
                    self.update_progress("ERROR: Tabel tidak ditemukan", 0)
                    return False

                # Scan rows
                table_rows = self._scan_table_rows()
                
                if not table_rows:
                    log.warning(f"Tidak ada data di halaman {page_number}")
                    # If first page and empty, maybe filters match nothing
                    if page_number == 1:
                        self.update_progress("Tidak ada data ditemukan di website (Tabel kosong).", 100)
                        return True # Technically execution finished
                    break

                # Validate rows against imported data
                self._validate_rows(table_rows)

                # Check if we found everything? (Optional optimization)
                if len(self.found_referensi_set) == len(self.target_referensi_set):
                    self.update_progress("Semua data telah ditemukan!", 100)
                    log.info("All target references found. Stopping early.")
                    break

                # Next Page
                has_next = self.navigate_next_page()
                if not has_next:
                    log.info("Reached last page.")
                    break
                
                page_number += 1
                time.sleep(3) # Wait for page load

            # Final Summary
            found_count = len(self.found_referensi_set)
            self.update_progress(f"Selesai. Ditemukan: {found_count}/{total_items}", 100)
            
            # Post-processing: Make sure 'status' is set for Not Found items
            for item in self.data:
                if item['referensi'] not in self.found_referensi_set:
                    item['status'] = 'Not Found'
                    item['validation_result'] = 'Tidak ditemukan di CoreTax'

            return True

        except Exception as e:
            log.error(f"Error executing Cek Import: {e}")
            self.update_progress(f"Error: {e}", 0)
            return False

    def _parse_file(self) -> bool:
        """Parse input file (.xlsx or .xml)"""
        try:
            ext = Path(self.file_path).suffix.lower()
            
            if ext == '.xlsx':
                try:
                    # User specified header is at row 3 (index 2)
                    df = read_excel_text(self.file_path, sheet_name='Faktur', header=2)
                except ValueError:
                    log.warning("Sheet 'Faktur' not found, defaulting to first sheet")
                    df = read_excel_text(self.file_path, header=2)

                # Ensure 'Referensi' column exists
                # We try to be flexible with column names
                ref_col = next((col for col in df.columns if 'referensi' in str(col).lower()), None)
                
                if not ref_col:
                    self.update_progress("Error: Kolom 'Referensi' tidak ditemukan di Excel", 0)
                    return False
                
                # Convert to list of dicts
                self.data = []
                for _, row in df.iterrows():
                    ref_val = cell_to_text(row[ref_col])
                    if ref_val:
                        self.data.append({
                            'referensi': ref_val,
                            'status': 'Pending',
                            'validation_result': '-',
                            'original_row': row.to_dict()
                        })
                        self.target_referensi_set.add(ref_val)
                        
            elif ext == '.xml':
                tree = ET.parse(self.file_path)
                root = tree.getroot()
                
                # Namespace handling might be needed depending on the XML
                # Assuming simple structure for now or try to find RefDesc
                self.data = []
                # Finding RefDesc recursively
                for elem in root.iter():
                    if 'RefDesc' in elem.tag:
                        if elem.text:
                            ref_val = elem.text.strip()
                            self.data.append({
                                'referensi': ref_val,
                                'status': 'Pending',
                                'validation_result': '-'
                            })
                            self.target_referensi_set.add(ref_val)
                            
            else:
                self.update_progress("Format file tidak didukung", 0)
                return False
                
            log.info(f"Parsed {len(self.data)} items from {self.file_path}")
            return True

        except Exception as e:
            log.error(f"Error parsing file: {e}")
            self.update_progress(f"Gagal baca file: {str(e)}", 0)
            return False

    def _navigate_and_filter(self):
        """Navigate to Tax Page and apply filters (Copied logic from DownloadPDFAction)"""
        try:
            # 1. Navigation Step 1: Dashboard
            try:
                dashboard_link = self.driver.find_element(By.CSS_SELECTOR, 'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]')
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
                    label = "Output Tax"
                elif self.tax_type == TaxType.PAJAK_MASUKAN:
                    target_href = "input-tax"
                    label = "Input Tax"
                elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                    target_href = "output-return"
                    label = "Retur Output Tax"
                elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                    target_href = "input-return"
                    label = "Retur Input Tax"
                else:
                    target_href = "input-tax" # Default based on init in app.py
                    label = "Input Tax"

                log.info(f"Navigating to {label} ({target_href})...")
                target_link = self.driver.find_element(By.CSS_SELECTOR, f'li a[href*="/e-invoice-portal/id-ID/{target_href}"]')
                target_li = target_link.find_element(By.XPATH, "./..")
                target_li.click()
                self.update_progress(f"Menunggu loading {label}...", 15)
                time.sleep(5)
            except Exception as e:
                log.error(f"Failed navigation to Target Page: {e}")
                return False

            time.sleep(3)

            # 3. Apply Filters
            if self.masa_pajak_tahun or self.masa_pajak_bulan:
                self.update_progress("Menerapkan filter...", 20)
                try:
                    if self.masa_pajak_tahun:
                        year_input = self.driver.find_element(By.CSS_SELECTOR, '#filterTaxInvoiceYear input')
                        year_input.click()
                        year_input.clear()
                        year_input.send_keys(self.masa_pajak_tahun)
                        log.info(f"Applied year filter: {self.masa_pajak_tahun}")

                    if self.masa_pajak_bulan:
                        try: # Clear existing (probe: icon is absent when no period is set)
                            with self.no_implicit_wait():
                                clear_icon = self.driver.find_element(By.CSS_SELECTOR, '#filterTaxInvoicePeriod .p-dropdown-clear-icon.pi.pi-times')
                            clear_icon.click()
                        except Exception:
                            pass

                        period_dropdown = self.driver.find_element(By.ID, "filterTaxInvoicePeriod")
                        period_dropdown.click()
                        period_input = self.driver.switch_to.active_element
                        period_input.send_keys(self.masa_pajak_bulan)
                        time.sleep(1)
                        period_input.send_keys(Keys.ARROW_DOWN)
                        period_input.send_keys(Keys.ENTER)
                        log.info(f"Applied month filter: {self.masa_pajak_bulan}")

                    # Refresh button
                    refresh_btn = self.driver.find_element(By.CSS_SELECTOR, 'button[icon="pi pi-refresh"]')
                    refresh_btn.click()
                    self.update_progress("Menunggu data setelah filter...", 25)
                    time.sleep(5)
                except Exception as e:
                    log.error(f"Failed to apply filters: {e}")
                    self.update_progress("Gagal menerapkan filter, mencoba lanjut...", 25)
            
            return True
        except Exception as e:
            log.error(f"Navigation error: {e}")
            return False

    def _scan_table_rows(self):
        """Scan table rows using JS"""
        script = """
            var headers = Array.from(document.querySelectorAll('table thead th')).map(h => h.textContent.trim().toLowerCase());
            var referensiIdx = headers.findIndex(h => h.includes('referensi'));
            var tanggalIdx = headers.findIndex(h => h.includes('tanggal faktur'));
            var npwpLawanIdx = headers.findIndex(h => h.includes('npwp')); 
            var namaLawanIdx = headers.findIndex(h => h.includes('nama')); 
            var fakturIdx = headers.findIndex(h => h.includes('nomor faktur'));

            var rows = document.querySelectorAll('table tbody tr');
            var data = [];
            rows.forEach((row, idx) => {
                var cells = row.querySelectorAll('td');
                if (cells.length > 0) {
                    data.push({
                        referensi: referensiIdx !== -1 && cells[referensiIdx] ? cells[referensiIdx].textContent.trim() : '',
                        tanggal: tanggalIdx !== -1 && cells[tanggalIdx] ? cells[tanggalIdx].textContent.trim() : '',
                        nomor_faktur: fakturIdx !== -1 && cells[fakturIdx] ? cells[fakturIdx].textContent.trim() : '',
                        nama_lawan: namaLawanIdx !== -1 && cells[namaLawanIdx] ? cells[namaLawanIdx].textContent.trim() : '',
                    });
                }
            });
            return data;
        """
        try:
            return self.driver.execute_script(script)
        except Exception as e:
            log.error(f"JS Scan error: {e}")
            return []

    def _validate_rows(self, table_rows):
        """Compare scanned rows with imported data"""
        for row_data in table_rows:
            web_ref = row_data.get('referensi', '')
            
            # Simple check: Does this web_ref match any of our target references?
            # Note: CoreTax might have prefixes/formatting.
            # Imported data is strictly what's in the file.
            # We'll do exact match for now, or loose containment.
            
            # Logic from user prompt: "cek kolom 'Referensi' apakah sesuai dengan Referensi yang user input"
            
            if web_ref in self.target_referensi_set:
                # Found a match!
                self.found_referensi_set.add(web_ref)
                
                # Update the data structure
                for item in self.data:
                    # Update all items with this referensi (in case of duplicates in file)
                    if item['referensi'] == web_ref:
                        item['status'] = 'Found'
                        item['validation_result'] = f"Valid: {row_data['nomor_faktur']} | {row_data['tanggal']} | {row_data['nama_lawan']}"
                        
            # Improve matching? (e.g. if file has "REF123" but web has "Ref: REF123")
            # For now strictly following prompt "sesuai dengan referensi yang user input"
            
    def _sanitize_filename(self, text):
        return re.sub(r'[<>:"/\\|?*]', '_', text).strip() if text else "unknown"

    def download_pdf(self):
        """Placeholder for PDF download"""
        log.info("Download PDF triggered")
        pdf_dir = get_app_dir() / "data" / "pdf"
        if self.browser_controller:
            self.browser_controller.set_download_dir(pdf_dir)
        else:
            log.warning("browser_controller tidak tersedia, folder download tidak diatur")
        # Implement actual PDF download logic here
        pass
