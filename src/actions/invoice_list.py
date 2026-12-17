"""Invoice list part shared by the actions that work on a CoreTax e-Faktur list.

Opens the menu of the tax type, applies the filters, and reads every record of the
filtered list through the request CoreTax sent (see pdf_api.CoreTaxPdfApi).
"""
import time

from selenium.common.exceptions import ElementClickInterceptedException
from selenium.webdriver.common.by import By

from src.actions.einvoice_nav import open_einvoice_dashboard
from src.actions.invoice_filters import InvoiceFilterError, apply_invoice_filters
from src.actions.pdf_api import LIST_PAGE_ROWS, menu_for
from src.models.enums import TaxType
from src.utils.logger import log

SESSION_EXPIRED_MESSAGE = "ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi"
STOPPED_MESSAGE = "Proses dihentikan oleh user"


class _SessionExpired(Exception):
    """CoreTax kept answering 401 after the page refreshed its session."""


class InvoiceListMixin:
    """Menu navigation, filters and the API list of a CoreTax invoice menu.

    Needs self.driver, self.tax_type, self.invoice_filters, self.pdf_api (CoreTaxPdfApi),
    self.update_progress and self.is_stop_requested.
    """

    # What a rerun does with the invoices already handled, appended to the duplicate warning
    RERUN_HINT = ""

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
                open_einvoice_dashboard(self.driver, self.browser_controller, click=self._click_menu)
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

    def _list_page(self, first, rows):
        """One page of the filtered list; actions that change the request override this."""
        return self.pdf_api.fetch_page(first, rows)

    def _fetch_all_records(self):
        """Every record of the filtered list, or None after reporting an error or a stop."""
        records, seen, repeated = [], set(), 0
        first = 0
        while True:
            if self.is_stop_requested():
                self.update_progress(STOPPED_MESSAGE, 0)
                return None
            page = self._with_auth_retry(
                lambda: self._list_page(first, LIST_PAGE_ROWS),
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
                f"bergeser, sebagian faktur mungkin terlewat. Jalankan ulang untuk melengkapi"
                f"{self.RERUN_HINT}"
            )
            log.warning(warning)
            self.update_progress(warning, 28)
        return records
