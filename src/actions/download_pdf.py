"Download PDF action handler"

import os
import re
import time
from pathlib import Path

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    StaleElementReferenceException,
)
from selenium.webdriver.common.by import By

from selenium.webdriver.common.keys import Keys
from src.actions.base_action import BaseAction
from src.utils.data_handler import DataHandler
from src.models.enums import TaxType
from src.utils.logger import log


class DownloadPDFAction(BaseAction):
    """Handles PDF download automation with pagination"""

    def __init__(self, tax_type, driver, browser_controller=None, masa_pajak_bulan=None, masa_pajak_tahun=None, mode="auto"):
        """Initialize PDF download action"""
        super().__init__(tax_type, driver, browser_controller)
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun
        self.mode = mode
        self.data_handler = DataHandler()
        self.total_downloaded = 0
        self.pdf_dir = Path("./data/pdf")
        self.pdf_dir.mkdir(parents=True, exist_ok=True)

    def execute(self) -> bool:
        """
        Execute PDF download action with pagination

        Returns:
            bool: True if successful
        """
        try:
            # FORCE download behavior using CDP to ensure no save dialog appears
            # This is critical for incognito mode where prefs might be ignored
            try:
                params = {
                    "behavior": "allow",
                    "downloadPath": str(self.pdf_dir.absolute())
                }
                self.driver.execute_cdp_cmd("Page.setDownloadBehavior", params)
                log.info(f"CDP download behavior set to: {self.pdf_dir.absolute()}")
            except Exception as e:
                log.warning(f"Failed to set CDP download behavior: {e}")

            # Split execution based on mode
            if self.mode == "manual":
                return self._execute_manual()
            else:
                return self._execute_auto()

        except Exception as e:
            log.error(f"Error downloading PDF: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _execute_manual(self) -> bool:
        """Execute manual download mode"""
        try:
            # Navigate and Apply Filters (Shared logic)
            if not self._navigate_and_filter():
                return False

            self.update_progress("Mode Manual: Silakan klik tombol download di browser...", 30)
            log.info("Starting manual download monitoring...")

            # Inject click listener script
            self._inject_click_listener()

            while True:
                if self.is_stop_requested():
                    log.info("Stop requested")
                    self.update_progress("Proses dihentikan oleh user", 0)
                    return False

                # Check for detected click
                click_data = self.driver.execute_script("return window._lastMethodClickData;")
                
                if click_data:
                    # Clear the data immediately
                    self.driver.execute_script("window._lastMethodClickData = null;")
                    
                    referensi = click_data.get('referensi', 'unknown')
                    tanggal = click_data.get('tanggal', 'unknown')
                    
                    log.info(f"Detected click for Referensi: {referensi}, Tanggal: {tanggal}")
                    self.update_progress(f"Mendeteksi klik: {referensi}...", 50)

                    # Wait for the file
                    # We need to know the initial count BEFORE the click, but we only catch it after.
                    # Best effort: check for NEWEST file in the directory that appeared recently.
                    # Since we can't capture initial count exactly before click, we rely on "wait for change".
                    # However, since the user already clicked, the file might already be downloading or done.
                    
                    # Better approach: The polling loop is fast. We monitor the directory continuously?
                    # Or simpler: Just wait for A NEW file to appear/stabilize now.
                    
                    downloaded_file = self.wait_for_new_file_manual(timeout=30)
                    
                    if downloaded_file:
                        # Extract data from click listener
                        nama_lawan_transaksi = click_data.get('nama_lawan_transaksi', 'unknown')
                        nomor_faktur_pajak = click_data.get('nomor_faktur_pajak', 'unknown')
                        
                        self._rename_file(downloaded_file, referensi, tanggal, nama_lawan_transaksi, nomor_faktur_pajak)
                        self.total_downloaded += 1
                        self.update_progress(f"Berhasil download: {referensi} (Total: {self.total_downloaded})", 80)
                        
                        # Re-inject listener in case page navigation happened or DOM update
                        # But wait, we need to be careful not to double-inject or lose listeners.
                        # The JS ensures listener is attached to "document" or specific elements.
                        # If we use event delegation on 'table', subsequent clicks work fine.
                        # BUT if table is replaced (pagination), we need to re-attach.
                        # We can just re-run injection periodically or after every click.
                        self._inject_click_listener()
                    else:
                        self.update_progress("Timeout menunggu file, silakan coba lagi", 50)

                # Periodically re-inject listener (every 2 seconds) to handle pagination/DOM changes
                if int(time.time()) % 2 == 0:
                    self._inject_click_listener()

                time.sleep(0.5)

        except Exception as e:
            log.error(f"Error in manual mode: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _execute_auto(self) -> bool:
        """Execute automated download mode"""
        try:
            self.update_progress("Navigasi ke Dashboard...", 5)
            
            # Navigate and Apply Filters
            if not self._navigate_and_filter():
                return False

            self.update_progress("Memulai download PDF...", 30)
            page_number = 1

            while True:
                # Check if stop was requested
                if self.is_stop_requested():
                    log.info("Stop requested, terminating process...")
                    self.update_progress("Proses dihentikan oleh user", 0)
                    return False

                log.info(f"Processing page {page_number}...")
                self.update_progress(
                    f"Memproses halaman {page_number}...", 10 + (page_number * 5)
                )

                # Wait for table to load
                if not self.wait_for_element("table tbody", timeout=10000):
                    log.error("Tabel tidak ditemukan")
                    self.update_progress("ERROR: Tabel tidak ditemukan", 0)
                    return False

                # Process all rows in current page
                rows_processed = self.process_table_rows(page_number)

                if rows_processed == 0:
                    log.warning(f"Tidak ada row yang diproses di halaman {page_number}")
                    # Check if this is the first page
                    if page_number == 1:
                        self.update_progress(
                            "ERROR: Tidak ada data untuk didownload", 0
                        )
                        return False
                    else:
                        # No rows on this page, might be end of pagination
                        break

                self.total_downloaded += rows_processed
                log.info(
                    f"Completed page {page_number}. Total downloaded so far: {self.total_downloaded}"
                )

                # Check for next page button
                has_next = self.navigate_next_page()

                if not has_next:
                    log.info("No more pages to process")
                    break

                page_number += 1

                # Wait for next page to load
                time.sleep(2)

            # Wait for all downloads to complete
            self.update_progress("Menunggu semua download selesai...", 95)
            self.wait_for_downloads_complete()

            self.update_progress(
                f"Selesai! Total {self.total_downloaded} PDF diunduh dari {page_number} halaman",
                100,
            )
            log.info(
                f"PDF download completed: {self.total_downloaded} files from {page_number} pages"
            )

            return True
        except Exception as e:
            raise e

    def _get_column_headers(self):
        """Get strict column header names based on tax type"""
        # Logic:
        # PK/RPK -> Nama Pembeli
        # PM/RPM -> Nama Penjual
        if self.tax_type in [TaxType.PAJAK_KELUARAN, TaxType.RETUR_PAJAK_KELUARAN]:
            nama_col = "nama pembeli"
        else:
            nama_col = "nama penjual"
            
        # Logic:
        # PK/PM -> Nomor Faktur Pajak
        # RPK/RPM -> Nomor Faktur
        if self.tax_type in [TaxType.PAJAK_KELUARAN, TaxType.PAJAK_MASUKAN]:
            faktur_col = "nomor faktur pajak"
        else:
            faktur_col = "nomor faktur"
            
        return nama_col, faktur_col

    def _navigate_and_filter(self):
        """Helper to handle common navigation and filtering"""
        try:
            # 1. Navigation Step 1: Dashboard
            try:
                dashboard_link = self.driver.find_element(
                    By.CSS_SELECTOR, 'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]'
                )
                dashboard_li = dashboard_link.find_element(By.XPATH, "./..")
                dashboard_li.click()
                self.update_progress("Menunggu loading Dashboard...", 10)
                time.sleep(5)  # Wait for load
            except Exception as e:
                log.error(f"Failed navigation to Dashboard: {e}")
                
            # 2. Navigation Step 2: Target Page (Output Tax or Input Tax)
            try:
                # Determine target based on tax_type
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
                    target_href = "output-tax" # Default
                    label = "Output Tax"
                    
                log.info(f"Navigating to {label} ({target_href})...")
                
                target_link = self.driver.find_element(
                    By.CSS_SELECTOR, f'li a[href*="/e-invoice-portal/id-ID/{target_href}"]'
                )
                target_li = target_link.find_element(By.XPATH, "./..")
                target_li.click()
                
                self.update_progress(f"Menunggu loading {label}...", 15)
                time.sleep(5)  # Wait for load
            except Exception as e:
                log.error(f"Failed navigation to Target Page: {e}")

            # 3. Wait 3 seconds
            time.sleep(3)

            # 4. Apply Filters if provided
            if self.masa_pajak_tahun or self.masa_pajak_bulan:
                self.update_progress("Menerapkan filter...", 20)
                try:
                    # 3.1 Year Filter
                    if self.masa_pajak_tahun:
                        year_input = self.driver.find_element(
                            By.CSS_SELECTOR, '#filterTaxInvoiceYear input'
                        )
                        year_input.click()
                        year_input.clear()
                        year_input.send_keys(self.masa_pajak_tahun)
                        log.info(f"Applied year filter: {self.masa_pajak_tahun}")

                    # 3.2 Month Filter
                    if self.masa_pajak_bulan:
                        # Clear existing selection
                        try:
                            clear_icon = self.driver.find_element(
                                By.CSS_SELECTOR,
                                '#filterTaxInvoicePeriod .p-dropdown-clear-icon.pi.pi-times.ng-star-inserted'
                            )
                            clear_icon.click()
                        except NoSuchElementException:
                            pass # No clear icon or not selected yet

                        # Select new month
                        period_dropdown = self.driver.find_element(
                            By.ID, "filterTaxInvoicePeriod"
                        )
                        period_dropdown.click()
                        
                        period_input = self.driver.switch_to.active_element
                        period_input.send_keys(self.masa_pajak_bulan)
                        time.sleep(1) # Wait for drop down to likely filter
                        period_input.send_keys(Keys.ARROW_DOWN)
                        period_input.send_keys(Keys.ENTER)
                        log.info(f"Applied month filter: {self.masa_pajak_bulan}")

                    # Refresh
                    refresh_btn = self.driver.find_element(
                        By.CSS_SELECTOR, 'button[icon="pi pi-refresh"]'
                    )
                    refresh_btn.click()
                    
                    self.update_progress("Menunggu data setelah filter...", 25)
                    time.sleep(5)

                except Exception as e:
                    log.error(f"Failed to apply filters: {e}")
                    self.update_progress("Gagal menerapkan filter, mencoba lanjut...", 25)
            
            return True
        except Exception as e:
            log.error(f"Navigation/Filter failed: {e}")
            return False

    def _inject_click_listener(self):
        """Inject JS to listen for clicks on download buttons"""
        nama_col, faktur_col = self._get_column_headers()
        
        script = f"""
            if (window._clickListenerInjected) return;
            
            document.addEventListener('click', function(e) {{
                var target = e.target;
                // Check directly clicked element or its parents (for icons inside buttons)
                var btn = target.closest('[id="DownloadButton"], button[title*="Download"], button[title*="Unduh"], a[href*=".pdf"]');
                
                if (btn) {{
                    var row = btn.closest('tr');
                    if (row) {{
                        var headers = Array.from(document.querySelectorAll('table thead th')).map(h => h.textContent.trim().toLowerCase());
                        var referensiIdx = headers.findIndex(h => h.includes('referensi'));
                        var tanggalIdx = headers.findIndex(h => h.includes('tanggal faktur'));
                        
                        // New fields (Strict match based on TaxType)
                        var namaIdx = headers.findIndex(h => h.includes('{nama_col}'));
                        var nomerFakturIdx = headers.findIndex(h => h.includes('{faktur_col}'));
                        
                        var cells = row.querySelectorAll('td');
                        var referensi = referensiIdx !== -1 && cells[referensiIdx] ? cells[referensiIdx].textContent.trim() : 'unknown';
                        var tanggal = tanggalIdx !== -1 && cells[tanggalIdx] ? cells[tanggalIdx].textContent.trim() : 'unknown';
                        var namaVal = namaIdx !== -1 && cells[namaIdx] ? cells[namaIdx].textContent.trim() : 'unknown';
                        var nomerFakturVal = nomerFakturIdx !== -1 && cells[nomerFakturIdx] ? cells[nomerFakturIdx].textContent.trim() : 'unknown';
                        
                        window._lastMethodClickData = {{
                            referensi: referensi,
                            tanggal: tanggal,
                            nama_lawan_transaksi: namaVal,
                            nomor_faktur_pajak: nomerFakturVal,
                            timestamp: Date.now()
                        }};
                    }}
                }}
            }}, true); // Use capture to ensure we catch it
            
            window._clickListenerInjected = true;
        """
        try:
            self.driver.execute_script(script)
        except Exception as e:
            log.warning(f"Failed to inject click listener: {e}")

    def wait_for_new_file_manual(self, timeout=30):
        """Wait for a NEW pdf file to appear"""
        try:
            start_time = time.time()
            initial_files = {f: f.stat().st_mtime for f in self.pdf_dir.glob("*.pdf")}
            
            while time.time() - start_time < timeout:
                current_files = list(self.pdf_dir.glob("*.pdf"))
                
                # Check for any file that wasn't there before or has newer mtime
                newest_file = None
                
                for f in current_files:
                    if f not in initial_files or f.stat().st_mtime > initial_files.get(f, 0):
                        # Ensure it's not a temp file
                        if not f.name.endswith((".crdownload", ".tmp", ".part")):
                            return f
                
                # Also check temp files to ensure we are actually downloading
                temp_files = (
                    list(self.pdf_dir.glob("*.crdownload"))
                    + list(self.pdf_dir.glob("*.tmp"))
                    + list(self.pdf_dir.glob("*.part"))
                )
                
                if temp_files:
                    # Download in progress, keep waiting
                    pass
                
                if self.is_stop_requested():
                    return None
                    
                time.sleep(0.5)
            return None
        except Exception as e:
            log.error(f"Error waiting for new file: {e}")
            return None

    def _rename_file(self, file_path: Path, referensi: str, tanggal: str, nama_lawan_transaksi: str = None, nomor_faktur_pajak: str = None):
        """Rename file with standard convention: pk-{referensi}-{tanggal}-{nama}-{nomor_faktur}.pdf"""
        try:
            # Determine prefix based on TaxType
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                prefix = "pk"
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                prefix = "pm"
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                prefix = "rpk"
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                prefix = "rpm"
            else:
                prefix = "pk" # Default

            # Clean up inputs
            # Remove prefixes if present in referensi (case insensitive)
            ra_match = re.search(r'(?:referensi[\s_]*)(.*)', referensi, re.IGNORECASE)
            if ra_match:
                referensi = ra_match.group(1)
            
            # Remove prefixes if present in tanggal (case insensitive)
            # Match "Tanggal Faktur Pajak" or just "Tanggal Faktur"
            tgl_match = re.search(r'(?:tanggal[\s_]*faktur(?:[\s_]*pajak)?[\s_]*)(.*)', tanggal, re.IGNORECASE)
            if tgl_match:
                tanggal = tgl_match.group(1)
            
            # Remove prefixes if present in nama_lawan_transaksi (case insensitive)
            nama_match = re.search(r'(?:nama[\s_]*pembeli[\s_]*)(.*)', nama_lawan_transaksi, re.IGNORECASE)
            if nama_match:
                nama_lawan_transaksi = nama_match.group(1)
            nama_match = re.search(r'(?:nama[\s_]*penjual[\s_]*)(.*)', nama_lawan_transaksi, re.IGNORECASE)
            if nama_match:
                nama_lawan_transaksi = nama_match.group(1)
            
            # Remove prefixes if present in nomor_faktur_pajak (case insensitive)
            # Match "Nomor Faktur Pajak", "Nomor Faktur", "No Faktur", etc.
            nofp_match = re.search(r'(?:no(?:mor)?[\s_]*faktur(?:[\s_]*pajak)?[\s_]*)(.*)', nomor_faktur_pajak, re.IGNORECASE)
            if nofp_match:
                nomor_faktur_pajak = nofp_match.group(1)

            # Sanitize components
            referensi = self._sanitize_filename(referensi)
            tanggal = self._sanitize_filename(tanggal)
            nama = self._sanitize_filename(nama_lawan_transaksi) if nama_lawan_transaksi else "unknown"
            nofp = self._sanitize_filename(nomor_faktur_pajak) if nomor_faktur_pajak else "unknown"
            
            # Construct new filename
            # Format: f"{prefix}-{referensi}-{tanggal}-{nama_pembeli_penjual}-{nomor_faktur_pajak}.pdf"
            new_filename = f"{prefix}-{referensi}-{tanggal}-{nama}-{nofp}.pdf"
            new_filepath = self.pdf_dir / new_filename
            
            counter = 1
            while new_filepath.exists():
                new_filename = f"{prefix}-{referensi}-{tanggal}-{nama}-{nofp}_{counter}.pdf"
                new_filepath = self.pdf_dir / new_filename
                counter += 1
                
            file_path.rename(new_filepath)
            log.info(f"Renamed {file_path.name} to {new_filename}")
        except Exception as e:
            log.error(f"Error renaming file: {e}")

    def process_table_rows(self, page_number):
        """
        Process all rows in the current table page with optimization and retry mechanism

        Args:
            page_number: Current page number

        Returns:
            int: Number of rows successfully processed
        """
        try:
            # Step 1: Scan table rows using JavaScript for maximum efficiency
            log.info(f"Scanning rows on page {page_number}...")
            scanned_data = self._scan_table_rows()
            
            if not scanned_data:
                log.warning("No rows scanned or table empty")
                return 0

            total_rows = len(scanned_data)
            log.info(f"Scanned {total_rows} rows on page {page_number}")

            processed_count = 0
            failed_rows_indices = []

            # Step 2: First Pass - Process rows that have buttons
            for item in scanned_data:
                # Check if stop was requested
                if self.is_stop_requested():
                    break

                row_index = item['index']
                
                if not item['hasButton']:
                    log.warning(f"Download button not found in row {row_index + 1} during scan, marking for retry")
                    failed_rows_indices.append(row_index)
                    continue

                success, button_found = self._process_single_row(
                    row_index, total_rows, page_number, processed_count, item
                )

                if success:
                    processed_count += 1
                elif not button_found:
                    log.warning(f"Download button missing during processing for row {row_index + 1}, marking for retry")
                    failed_rows_indices.append(row_index)
            
            # Step 3: Retry Pass - For rows that were missing buttons
            if failed_rows_indices and not self.is_stop_requested():
                log.info(f"Retrying {len(failed_rows_indices)} rows where download button was missing...")
                
                # Wait for potential loading/rendering updates
                time.sleep(2)
                
                # Re-scan for the failed rows specifically
                updated_scan = self._scan_table_rows()
                updated_map = {item['index']: item for item in updated_scan}
                
                for row_index in failed_rows_indices:
                    if self.is_stop_requested():
                        break
                        
                    item = updated_map.get(row_index)
                    if not item:
                        continue
                        
                    log.info(f"Retrying row {row_index + 1}...")
                    success, button_found = self._process_single_row(
                        row_index, total_rows, page_number, processed_count, item
                    )
                    
                    if success:
                        processed_count += 1
                        log.info(f"Retry successful for row {row_index + 1}")
                    elif not button_found:
                         log.warning(f"Download button still not found in row {row_index + 1} after retry")

            return processed_count

        except Exception as e:
            log.error(f"Error processing table rows: {e}")
            return 0

    def _scan_table_rows(self):
        """
        Fast scan of all rows using JavaScript
        
        Returns:
            list: List of dicts containing row info
        """
        nama_col, faktur_col = self._get_column_headers()
        
        script = f"""
            var headers = Array.from(document.querySelectorAll('table thead th')).map(h => h.textContent.trim().toLowerCase());
            var referensiIdx = headers.findIndex(h => h.includes('referensi'));
            var tanggalIdx = headers.findIndex(h => h.includes('tanggal faktur'));
            var namaIdx = headers.findIndex(h => h.includes('{nama_col}'));
            var nomerFakturIdx = headers.findIndex(h => h.includes('{faktur_col}'));

            var rows = document.querySelectorAll('table tbody tr');
            var tableData = [];
            rows.forEach((row, index) => {{
                var cells = row.querySelectorAll('td');
                if (cells.length === 0) return;
                
                var btn = row.querySelector('[id="DownloadButton"], button[title*="Download"], button[title*="Unduh"], a[href*=".pdf"]');
                
                tableData.push({{
                    index: index,
                    hasButton: !!btn,
                    referensi: referensiIdx !== -1 && cells[referensiIdx] ? cells[referensiIdx].textContent.trim() : 'unknown',
                    tanggal: tanggalIdx !== -1 && cells[tanggalIdx] ? cells[tanggalIdx].textContent.trim() : 'unknown',
                    nama_lawan_transaksi: namaIdx !== -1 && cells[namaIdx] ? cells[namaIdx].textContent.trim() : 'unknown',
                    nomor_faktur_pajak: nomerFakturIdx !== -1 && cells[nomerFakturIdx] ? cells[nomerFakturIdx].textContent.trim() : 'unknown'
                }});
            }});
            return tableData;
        """
        try:
            return self.driver.execute_script(script)
        except Exception as e:
            log.error(f"Error during table scan: {e}")
            return []

    def _process_single_row(self, row_index, total_rows, page_number, processed_count_offset, item_data):
        """
        Process a single row with retry logic for stale elements
        
        Args:
            row_index: Index of the row to process
            total_rows: Total rows in the table (for progress display)
            page_number: Current page number
            processed_count_offset: Count of already processed rows (for progress display)
            item_data: Data from the initial scan
            
        Returns:
            tuple: (success: bool, button_found: bool)
        """
        max_retries = 3
        for attempt in range(max_retries):
            try:
                # Re-find rows to ensure we're interacting with the current DOM state
                rows = self.driver.find_elements(By.CSS_SELECTOR, "table tbody tr")

                if row_index >= len(rows):
                    log.warning(f"Row {row_index} not found after re-query")
                    return False, True 

                row = rows[row_index]

                # Update progress
                current_progress = 15 + (
                    (self.total_downloaded + processed_count_offset) * 2
                )
                self.update_progress(
                    f"Halaman {page_number}: Baris {row_index + 1}/{total_rows} (Total: {self.total_downloaded + processed_count_offset + 1})",
                    min(current_progress, 90),
                )

                # Find download button within this row
                download_button = self.find_download_button_in_row(row)

                if not download_button:
                    return False, False

                # Scroll to button
                self.driver.execute_script(
                    "arguments[0].scrollIntoView({block: 'center'});",
                    download_button,
                )
                time.sleep(0.3)

                # Use data from scan for filename
                referensi = self._sanitize_filename(item_data['referensi'])
                tanggal = self._sanitize_filename(item_data['tanggal'])
                nama_lawan_transaksi = item_data.get('nama_lawan_transaksi', 'unknown')
                nomor_faktur_pajak = item_data.get('nomor_faktur_pajak', 'unknown')

                # Capture initial count before clicking
                initial_count = len([f for f in self.pdf_dir.glob("*.pdf") if f.is_file()])

                # Click button
                try:
                    download_button.click()
                except ElementClickInterceptedException:
                    self.driver.execute_script(
                        "arguments[0].click();", download_button
                    )

                # Wait for download to complete
                downloaded_file = self.wait_for_download_complete(initial_count)

                if downloaded_file:
                    self._rename_file(downloaded_file, referensi, tanggal, nama_lawan_transaksi, nomor_faktur_pajak)
                    return True, True
                else:
                    log.error(f"Download failed for row {row_index + 1}")
                    return False, True

            except StaleElementReferenceException:
                if attempt < max_retries - 1:
                    log.warning(f"Stale element for row {row_index + 1}, retrying (attempt {attempt + 1}/{max_retries})...")
                    time.sleep(1)
                    continue
                else:
                    return False, True
            except Exception as e:
                log.error(f"Error processing row {row_index + 1}: {e}")
                return False, True

        return False, True

    def find_download_button_in_row(self, row):
        """Find download button within a table row"""
        try:
            try:
                button = row.find_element(By.CSS_SELECTOR, '[id="DownloadButton"]')
                if button: return button
            except NoSuchElementException: pass

            fallback_selectors = [
                'button[id="DownloadButton"]',
                '#DownloadButton',
                'button[title*="Download"]',
                'button[title*="Unduh"]',
                'button[aria-label*="Download"]',
                'a[href*".pdf"]',
            ]

            for selector in fallback_selectors:
                try:
                    button = row.find_element(By.CSS_SELECTOR, selector)
                    if button: return button
                except NoSuchElementException: continue

            return None
        except Exception as e:
            log.error(f"Error finding download button in row: {e}")
            return None

    def wait_for_download_complete(self, initial_count, timeout=30):
        """Wait for a single download to complete and return the file Path"""
        try:
            start_time = time.time()
            while time.time() - start_time < timeout:
                current_files = [f for f in self.pdf_dir.glob("*.pdf") if f.is_file()]
                current_count = len(current_files)

                if current_count > initial_count:
                    newest_file = max(current_files, key=lambda f: f.stat().st_mtime)
                    
                    temp_files = (
                        list(self.pdf_dir.glob("*.crdownload"))
                        + list(self.pdf_dir.glob("*.tmp"))
                        + list(self.pdf_dir.glob("*.part"))
                    )
                    
                    if not temp_files:
                        log.info(f"Download completed: {newest_file.name}")
                        return newest_file
                    
                    if not newest_file.name.endswith((".crdownload", ".tmp", ".part")):
                         time.sleep(0.5)
                         return newest_file

                if self.is_stop_requested():
                    return None

                time.sleep(0.5)
            log.warning(f"Download timeout after {timeout} seconds")
            return None
        except Exception as e:
            log.error(f"Error waiting for download completion: {e}")
            return None

    def wait_for_downloads_complete(self, timeout=60):
        """Wait for all ongoing downloads to complete"""
        try:
            start_time = time.time()
            while time.time() - start_time < timeout:
                temp_files = (
                    list(self.pdf_dir.glob("*.crdownload"))
                    + list(self.pdf_dir.glob("*.tmp"))
                    + list(self.pdf_dir.glob("*.part"))
                )

                if not temp_files:
                    log.info("All downloads completed")
                    return True

                if self.is_stop_requested():
                    return False

                time.sleep(1)
            return False
        except Exception as e:
            log.error(f"Error waiting for downloads completion: {e}")
            return False

    def _sanitize_filename(self, text: str) -> str:
        """Sanitize text for use in filename"""
        if not text: return "unknown"
        # Replace invalid characters with underscore
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', text)
        # Remove whitespace/newlines and trim
        sanitized = sanitized.replace('\n', ' ').replace('\r', '').strip()
        # Collapse multiple spaces/underscores
        sanitized = re.sub(r'[\s_]+', '_', sanitized)
        return sanitized
