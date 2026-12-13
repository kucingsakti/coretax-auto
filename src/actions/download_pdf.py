"Download PDF action handler"

import base64
import os
import re
import time
from pathlib import Path

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    StaleElementReferenceException,
    WebDriverException,
)
from selenium.webdriver.common.by import By

from src.actions.base_action import BaseAction
from src.actions.invoice_filters import InvoiceFilterError, InvoiceFilters, apply_invoice_filters
from src.actions.pdf_api import (
    DOWNLOAD_BATCH,
    LIST_PAGE_ROWS,
    NAME_MAX,
    REFERENCE_MAX,
    CoreTaxPdfApi,
    capped_part,
    date_folder,
    download_body,
    menu_for,
    pdf_target,
    sanitize_part,
)
from src.utils.data_handler import DataHandler
from src.models.enums import TaxType
from src.utils.download_watch import (
    list_completed_files,
    wait_for_new_file,
    wait_for_partials_to_settle,
)
from src.utils.logger import log
from src.utils.paths import get_app_dir


FALLBACK_MESSAGE = "Request daftar CoreTax tidak tertangkap, memakai cara klik per baris"
SESSION_EXPIRED_MESSAGE = "ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi"
STOPPED_MESSAGE = "Proses dihentikan oleh user"


class _SessionExpired(Exception):
    """CoreTax kept answering 401 after the page refreshed its session."""


class DownloadPDFAction(BaseAction):
    """Handles PDF download automation with pagination"""

    def __init__(self, tax_type, driver, browser_controller=None, masa_pajak_bulan=None, masa_pajak_tahun=None, mode="auto",
                 tanggal_faktur_dari=None, tanggal_faktur_sampai=None):
        """Initialize PDF download action"""
        super().__init__(tax_type, driver, browser_controller)
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun
        self.invoice_filters = InvoiceFilters(
            masa_pajak_bulan, masa_pajak_tahun, tanggal_faktur_dari, tanggal_faktur_sampai
        )
        self.mode = mode
        self.data_handler = DataHandler()
        self.total_downloaded = 0
        self.pdf_dir = get_app_dir() / "data" / "pdf"
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        # Seconds to wait for one row's PDF after clicking its download button
        self.row_download_timeout = 30
        # PDFs already accounted for; a file outside this set that shows up before
        # a click came from an earlier row that timed out (an "orphan").
        self._seen_files = None
        # Lists invoices and fetches PDFs through the CoreTax API of the open page
        self.pdf_api = CoreTaxPdfApi(driver)
        self._captured = None
        self._api_done = 0
        self._api_saved = 0

    def execute(self) -> bool:
        """
        Execute PDF download action with pagination

        Returns:
            bool: True if successful
        """
        try:
            # Centralised download folder (also forces no save dialog in incognito)
            if self.browser_controller:
                self.browser_controller.set_download_dir(self.pdf_dir)
            else:
                log.warning("browser_controller tidak tersedia, folder download tidak diatur")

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
        """Execute manual download mode: rename each PDF the user downloads by clicking."""
        try:
            if not self._navigate_and_filter():
                return False

            self.update_progress("Mode Manual: Silakan klik tombol download di browser...", 30)
            log.info("Starting manual download monitoring...")

            # The page queues every download click (window._clickQueue); several
            # clicks between two polls are all kept, in click order.
            self._inject_click_listener()
            known_files = list_completed_files(self.pdf_dir, ".pdf")

            while True:
                if self.is_stop_requested():
                    log.info("Stop requested")
                    self.update_progress("Proses dihentikan oleh user", 0)
                    return False

                current_files = list_completed_files(self.pdf_dir, ".pdf")
                clicks = self.driver.execute_script(
                    "return window._clickQueue ? window._clickQueue.splice(0) : [];"
                ) or []

                if not clicks:
                    # Files that appeared without a click are never attributed later
                    known_files = current_files

                for click_data in clicks:
                    if self.is_stop_requested():
                        break
                    referensi = click_data.get("referensi", "unknown")
                    tanggal = click_data.get("tanggal", "unknown")
                    log.info(f"Detected click for Referensi: {referensi}, Tanggal: {tanggal}")
                    self.update_progress(f"Mendeteksi klik: {referensi}...", 50)

                    downloaded_file = wait_for_new_file(
                        self.pdf_dir, ".pdf", known_files, 30, self.is_stop_requested
                    )
                    if downloaded_file:
                        renamed = self._rename_file(
                            downloaded_file,
                            referensi,
                            tanggal,
                            click_data.get("nama_lawan_transaksi", "unknown"),
                            click_data.get("nomor_faktur_pajak", "unknown"),
                        )
                        known_files = known_files | {downloaded_file, renamed}
                        self.total_downloaded += 1
                        self.update_progress(
                            f"Berhasil download: {referensi} (Total: {self.total_downloaded})", 80
                        )
                    elif not self.is_stop_requested():
                        self.update_progress(
                            f"Timeout menunggu file untuk {referensi}, silakan coba lagi", 50
                        )

                # Re-inject periodically: pagination replaces the page's DOM state
                if int(time.time()) % 2 == 0:
                    self._inject_click_listener()

                time.sleep(0.5)

        except Exception as e:
            log.error(f"Error in manual mode: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _execute_auto(self) -> bool:
        """Execute automated download mode: the CoreTax API, or clicking row by row."""
        self.update_progress("Navigasi ke Dashboard...", 5)
        if not self._navigate_and_filter():
            return False
        self._captured = self._captured_list()
        if self._captured:
            return self._download_via_api()
        log.info(FALLBACK_MESSAGE)
        return self._download_by_clicking()

    def _download_by_clicking(self) -> bool:
        """Click every row's download button, page by page (used when the API is unavailable)."""
        try:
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

    # --- API path -------------------------------------------------------------

    def _captured_list(self):
        """CoreTax's list request for this menu, captured during the filter refresh, or None."""
        try:
            captured = self.pdf_api.captured()
        except Exception as e:
            log.warning(f"Gagal membaca request daftar CoreTax: {e}")
            return None
        if not captured or menu_for(self.tax_type).list_path not in str(captured.get("url", "")):
            return None
        return captured

    def _with_auth_retry(self, call, unauthorized):
        """Run call(); on 401 let the page renew its session and run it once more."""
        result = call()
        if not unauthorized(result):
            return result
        log.warning("CoreTax menjawab 401, memperbarui sesi...")
        if not self.pdf_api.refresh_auth():
            raise _SessionExpired()
        result = call()
        if unauthorized(result):
            raise _SessionExpired()
        return result

    def _fetch_all_records(self):
        """Every record of the filtered list, or None after reporting an error or a stop."""
        records, seen, repeated = [], set(), 0
        first = 0
        while True:
            if self.is_stop_requested():
                self.update_progress(STOPPED_MESSAGE, 0)
                return None
            page = self._with_auth_retry(
                lambda: self.pdf_api.fetch_page(first, LIST_PAGE_ROWS),
                lambda result: result.get("status") == 401,
            )
            status = page.get("status")
            if status != 200:
                self.update_progress(f"ERROR: Gagal mengambil daftar faktur (HTTP {status})", 0)
                return None
            batch = page.get("records") or []
            for record in batch:
                record_id = record.get("RecordId")
                if record_id and record_id in seen:
                    repeated += 1
                    continue
                seen.add(record_id)
                records.append(record)
            self.update_progress(f"Mengambil daftar faktur: {len(records)} faktur", 28)
            if len(batch) < LIST_PAGE_ROWS:
                break
            first += LIST_PAGE_ROWS
        if repeated:
            # A record on two pages means the list order moved between requests,
            # so another record may have slipped past both pages.
            warning = (
                f"PERINGATAN: {repeated} faktur muncul dua kali di daftar CoreTax; urutan daftar "
                f"bergeser, sebagian faktur mungkin terlewat. Jalankan ulang untuk melengkapi "
                f"(PDF yang sudah ada dilewati)"
            )
            log.warning(warning)
            self.update_progress(warning, 28)
        return records

    def _write_pdf(self, target: Path, data: str):
        """Write a base64 PDF through <target>.part; None on success, else the reason."""
        part = target.with_name(target.name + ".part")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(base64.b64decode(data))
            part.replace(target)
            return None
        except (OSError, ValueError) as e:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            return str(e)

    def _download_jobs(self, jobs, taxpayer_id, total, count_progress=True):
        """Download (record, target) jobs in batches; failures as (record, target, reason), None if stopped."""
        failed = []
        for start in range(0, len(jobs), DOWNLOAD_BATCH):
            if self.is_stop_requested():
                return None
            batch = jobs[start:start + DOWNLOAD_BATCH]
            bodies = [download_body(record, self.tax_type, taxpayer_id) for record, _ in batch]
            results = self._with_auth_retry(
                lambda: self.pdf_api.download(bodies),
                lambda answers: any(a.get("status") == 401 for a in answers),
            )
            for (record, target), result in zip(batch, results):
                if result.get("data"):
                    reason = self._write_pdf(target, result["data"])
                    if not reason:
                        self._api_saved += 1
                else:
                    reason = result.get("error") or "Tidak ada data PDF"
                if reason:
                    failed.append((record, target, reason))
            if count_progress:
                self._api_done += len(batch)
                self.update_progress(
                    f"PDF {self._api_done} / {total}", 30 + 65 * self._api_done // total
                )
        return failed

    def _download_via_api(self) -> bool:
        """List every filtered invoice and fetch the missing PDFs into <jenis>/<tanggal>/."""
        self._api_saved = 0
        try:
            records = self._fetch_all_records()
            if records is None:
                return False
            if not records:
                self.update_progress("ERROR: Tidak ada data untuk didownload", 0)
                return False

            taxpayer_id = (self._captured.get("body") or {}).get("TaxpayerAggregateIdentifier")
            total = len(records)
            jobs, planned, skipped = [], set(), 0
            for record in records:
                target = pdf_target(record, self.tax_type, self.pdf_dir)
                if target in planned or target.exists():
                    skipped += 1
                    continue
                planned.add(target)
                jobs.append((record, target))
            log.info(f"{total} faktur: {len(jobs)} diunduh, {skipped} sudah ada")
            self._api_done = skipped
            self.update_progress(f"PDF {skipped} / {total}", 30 + 65 * skipped // total)

            failed = self._download_jobs(jobs, taxpayer_id, total)
            if failed:
                log.info(f"Mencoba ulang {len(failed)} PDF yang gagal...")
                failed = self._download_jobs(
                    [(record, target) for record, target, _ in failed],
                    taxpayer_id, total, count_progress=False,
                )
            if failed is None:
                self.update_progress(STOPPED_MESSAGE, 0)
                return False

            letter_field = menu_for(self.tax_type).letter_field
            for record, _, reason in failed:
                log.error(f"Gagal unduh PDF {record.get(letter_field) or record.get('RecordId')}: {reason}")
            downloaded = len(jobs) - len(failed)
            self.total_downloaded = downloaded
            self.update_progress(
                f"Selesai! {downloaded} PDF diunduh, {skipped} dilewati (sudah ada), "
                f"{len(failed)} gagal",
                100,
            )
            return not (jobs and len(failed) == len(jobs))
        except _SessionExpired:
            self.update_progress(SESSION_EXPIRED_MESSAGE, 0)
            return False
        except WebDriverException as e:
            # The page stopped answering: a script timeout, or CoreTax left for the login page
            reason = ((e.msg if getattr(e, "msg", None) else str(e)).strip().splitlines() or ["?"])[0]
            message = (
                f"ERROR: Unduhan PDF terhenti ({reason}). {self._api_saved} PDF sudah tersimpan; "
                f"jalankan ulang untuk melanjutkan (PDF yang sudah ada dilewati). "
                f"Bila sesi CoreTax habis, login ulang dulu."
            )
            log.error(message)
            self.update_progress(message, 0)
            return False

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

    def _click_menu(self, element):
        """Click a sidebar item; a scrolled page puts it under the fixed top bar, then click by JS."""
        try:
            element.click()
        except ElementClickInterceptedException:
            self.driver.execute_script("arguments[0].click();", element)

    def _navigate_and_filter(self):
        """Helper to handle common navigation and filtering"""
        try:
            # 1. Navigation Step 1: Dashboard
            try:
                dashboard_link = self.driver.find_element(
                    By.CSS_SELECTOR, 'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]'
                )
                dashboard_li = dashboard_link.find_element(By.XPATH, "./..")
                self._click_menu(dashboard_li)
                self.update_progress("Menunggu loading Dashboard...", 10)
                time.sleep(5)  # Wait for load
            except Exception as e:
                log.error(f"Failed navigation to Dashboard: {e}")
                self.update_progress("ERROR: Gagal membuka halaman Dashboard", 0)
                return False
                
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
                self._click_menu(target_li)
                
                self.update_progress(f"Menunggu loading {label}...", 15)
                time.sleep(5)  # Wait for load
            except Exception as e:
                log.error(f"Failed navigation to Target Page: {e}")
                self.update_progress("ERROR: Gagal membuka halaman target", 0)
                return False

            # 3. Wait 3 seconds
            time.sleep(3)

            # 4. Apply filters; "Semua" clears CoreTax's default period. The capture
            # records the list request the filter's refresh sends (API download path).
            self.update_progress("Menerapkan filter...", 20)
            try:
                self.pdf_api.install_capture()
            except Exception as e:
                log.warning(f"Gagal memasang penangkap request CoreTax: {e}")
            try:
                apply_invoice_filters(self.driver, self.invoice_filters)
            except InvoiceFilterError as e:
                log.error(f"Failed to apply filters: {e}")
                self.update_progress(f"ERROR: Gagal menerapkan filter: {e}", 0)
                return False
            self.update_progress("Menunggu data setelah filter...", 25)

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
                        
                        (window._clickQueue = window._clickQueue || []).push({{
                            referensi: referensi,
                            tanggal: tanggal,
                            nama_lawan_transaksi: namaVal,
                            nomor_faktur_pajak: nomerFakturVal,
                            timestamp: Date.now()
                        }});
                    }}
                }}
            }}, true); // Use capture to ensure we catch it
            
            window._clickListenerInjected = true;
        """
        try:
            self.driver.execute_script(script)
        except Exception as e:
            log.warning(f"Failed to inject click listener: {e}")

    def _rename_file(self, file_path: Path, referensi: str, tanggal: str, nama_lawan_transaksi: str = None, nomor_faktur_pajak: str = None):
        """Move a PDF to <pdf_dir>/<jenis>/<YYYY-MM-DD>/pk-{referensi}-{tanggal}-{nama}-{nomor_faktur}.pdf"""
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
            referensi = capped_part(referensi, REFERENCE_MAX)
            tanggal = self._sanitize_filename(tanggal)
            nama = capped_part(nama_lawan_transaksi, NAME_MAX)
            nofp = self._sanitize_filename(nomor_faktur_pajak) if nomor_faktur_pajak else "unknown"
            
            # Construct new filename
            # Format: f"{prefix}-{referensi}-{tanggal}-{nama_pembeli_penjual}-{nomor_faktur_pajak}.pdf"
            new_filename = f"{prefix}-{referensi}-{tanggal}-{nama}-{nofp}.pdf"
            target_dir = self.pdf_dir / menu_for(self.tax_type).folder / date_folder(tanggal)
            target_dir.mkdir(parents=True, exist_ok=True)
            new_filepath = target_dir / new_filename
            
            counter = 1
            while new_filepath.exists():
                new_filename = f"{prefix}-{referensi}-{tanggal}-{nama}-{nofp}_{counter}.pdf"
                new_filepath = target_dir / new_filename
                counter += 1
                
            file_path.rename(new_filepath)
            log.info(f"Renamed {file_path.name} to {new_filename}")
            return new_filepath
        except Exception as e:
            log.error(f"Error renaming file: {e}")
            return file_path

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

                # Snapshot before clicking: only a file outside it belongs to this row
                before = self._snapshot_before_click()

                # Click button
                try:
                    download_button.click()
                except ElementClickInterceptedException:
                    self.driver.execute_script(
                        "arguments[0].click();", download_button
                    )

                downloaded_file = wait_for_new_file(
                    self.pdf_dir,
                    ".pdf",
                    before,
                    self.row_download_timeout,
                    self.is_stop_requested,
                )

                if downloaded_file:
                    renamed = self._rename_file(
                        downloaded_file, referensi, tanggal, nama_lawan_transaksi, nomor_faktur_pajak
                    )
                    self._seen_files.update({downloaded_file, renamed})
                    return True, True
                if self.is_stop_requested():
                    self.update_progress("Proses dihentikan oleh user", 0)
                    return False, True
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
                'a[href*=".pdf"]',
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

    def _snapshot_before_click(self):
        """Completed PDFs right before a row's click.

        Waits for running downloads to finish first. A PDF that is new since the
        last row is an orphan from a row that timed out: it is logged once and
        stays in the snapshot, so it is never renamed as the next row's file.
        """
        wait_for_partials_to_settle(self.pdf_dir, 15, self.is_stop_requested)
        before = list_completed_files(self.pdf_dir, ".pdf")
        if self._seen_files is None:
            self._seen_files = set(before)
        for orphan in sorted(before - self._seen_files):
            log.warning(f"File yatim (download terlambat): {orphan.name}")
        self._seen_files |= before
        return before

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
        return sanitize_part(text)
