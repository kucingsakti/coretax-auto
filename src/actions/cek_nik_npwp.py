"""Action handler for Cek NIK NPWP feature"""

from typing import Callable, Optional
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from src.actions.base_action import BaseAction
from src.actions.taxpayer_api import BATCH_DELAY, BATCH_SIZE, NAME_CHUNK, TaxpayerApi, is_masked
from src.models.enums import TaxType
from src.utils.logger import log
from src.utils.validation_timing import ValidationTimingConfig
from src.core.config import config
import numbers
import re
import pandas as pd
import time
import random


class NameFieldStable:
    """
    WebDriverWait condition: the Name field shows the same non-empty value,
    observed continuously for at least ``stable_for`` seconds.

    The Name field is cleared before every input, so any non-empty value that
    appears afterwards is CoreTax's answer for the current ID, even when it is
    identical to the previous row's name (NIK-1). Stability is measured from the
    first observation of a value rather than from the previous poll, so it works
    at any poll frequency (NIK-3). A value that is still being filled in
    ("B" -> "BU" -> "BUDI") is only returned once it has settled.

    Returns the value when stable, otherwise False (WebDriverWait keeps polling).
    """

    # CSS classes that indicate the website is still updating the field
    UPDATING_CLASSES = ("updating", "loading", "pending", "processing")

    def __init__(self, locator: tuple, stable_for: float = 0.3,
                 clock: Callable[[], float] = time.monotonic):
        self.locator = locator
        self.stable_for = stable_for
        self.clock = clock
        self._value = None
        self._since = None

    def _reset(self):
        self._value = None
        self._since = None

    def __call__(self, driver):
        try:
            element = driver.find_element(*self.locator)
            # The CoreTax Name field is always disabled, so is_enabled() says
            # nothing about updates; readonly or a loading class does.
            class_attr = (element.get_attribute("class") or "").lower()
            if element.get_attribute("readonly") or any(c in class_attr for c in self.UPDATING_CLASSES):
                self._reset()
                return False
            value = element.get_attribute("value") or ""
        except (NoSuchElementException, StaleElementReferenceException):
            self._reset()
            return False

        now = self.clock()
        if not value.strip():
            self._reset()
            return False
        if value != self._value:
            self._value = value
            self._since = now
            return False
        if now - self._since >= self.stable_for:
            return value
        return False


class CekNikNpwpAction(BaseAction):
    """Action for managing NIK and NPWP data"""

    # Abort the run after this many consecutive "Error" results (likely a
    # session/website problem rather than bad data)
    MAX_CONSECUTIVE_ERRORS = 5

    def __init__(self, tax_type: TaxType, driver, nik_npwp_data: list,
                 use_api: Optional[bool] = None):
        """
        Initialize Cek NIK NPWP action

        Args:
            tax_type: Type of tax (not used for this action but required by base)
            driver: Selenium WebDriver instance
            nik_npwp_data: List of dictionaries containing NIK and NPWP data
            use_api: Check through the CoreTax getTaxpayerDetail API (None: follow
                the validation.use_api setting); False always uses the e-Bupot form
        """
        super().__init__(tax_type, driver)
        self.nik_npwp_data = nik_npwp_data
        self.use_api = bool(config.get("validation.use_api", True)) if use_api is None else bool(use_api)
        # Initialize timing configuration for validation operations
        self.timing_config = ValidationTimingConfig(config)
        self._counts = {"valid": 0, "invalid": 0, "error": 0, "validated": 0}
        self._pct = 0  # last reported percentage; progress never goes back
        self._api_units = 0  # IDs the API path works on
        self._api_done = 0.0  # of those, done (a masked name counts half until its full name is in)

    def _progress(self, message: str, percentage: int) -> None:
        """update_progress that never reports a lower percentage than before."""
        self._pct = max(int(percentage), self._pct)
        self.update_progress(message, self._pct)

    def _api_progress(self, message: str) -> None:
        """Progress of the API path: 10% to 90% as its IDs are done."""
        share = self._api_done / self._api_units if self._api_units else 0
        self._progress(message, 10 + int(80 * share))

    def execute(self) -> bool:
        """
        Validate the NIK/NPWP rows through CoreTax.

        1. Rows are prepared first: rows already "Valid" with a full name are
           skipped, a malformed ID is "Invalid" without asking CoreTax, rows
           without an ID are skipped.
        2. With use_api, the remaining IDs are checked BATCH_SIZE (500) at a time through
           search/getTaxpayerDetail (see src/actions/taxpayer_api.py): found =
           "Valid" with name and status_wp, not found = "Invalid". A name CoreTax
           masked with "*" (individuals) is replaced by the full name from
           search/nik; when that fails the row goes to the form below.
        3. IDs the API could not decide (no captured headers, a batch that keeps
           failing) and every ID when the API is off go through the e-Bupot form,
           one at a time, as before.

        Returns False when the user presses Stop (unchecked rows stay untouched),
        after MAX_CONSECUTIVE_ERRORS consecutive form errors, or on an error.
        """
        try:
            self._pct = 0
            self._progress("Memulai validasi NIK NPWP...", 5)

            if not self.nik_npwp_data:
                log.warning("No NIK NPWP data to process")
                self._progress("Tidak ada data untuk diproses", 100)
                return False

            self._counts = {"valid": 0, "invalid": 0, "error": 0, "validated": 0}
            total_items = len(self.nik_npwp_data)
            log.info(f"Validasi {total_items} data NIK/NPWP ({'API' if self.use_api else 'form e-Bupot'})")

            pending = self._prepare_rows()

            api = None
            if self.use_api:
                api = TaxpayerApi(self.driver)
                if not api.install_capture():
                    log.warning("API CoreTax: penangkap header tidak terpasang, pakai cara lama (form e-Bupot)")
                    api = None

            # Navigate to CoreTax URL
            url = "https://coretaxdjp.pajak.go.id/withholding-slips-portal/id-ID/ebupotbpu/create"
            self._progress(f"Membuka URL: {url}", 10)

            try:
                self.driver.get(url)
                log.info(f"Navigated to {url}")
            except Exception as e:
                log.error(f"Failed to navigate to URL: {e}")
                self._progress(f"Error: Gagal membuka URL - {str(e)}", 100)
                return False

            if api is not None and pending:
                outcome, pending = self._validate_via_api(api, pending)
                if outcome == "stopped":
                    log.warning("API CoreTax: dihentikan oleh user")
                    self._progress("Proses dihentikan oleh user", 100)
                    return False
                if outcome == "fallback":
                    log.warning(f"API CoreTax tidak tersedia, {len(pending)} nomor dicek lewat form e-Bupot")
                    self._progress("API CoreTax tidak tersedia, lanjut cara lama (form e-Bupot)", self._pct)
                elif pending:
                    log.warning(f"API CoreTax: nama lengkap tidak tersedia untuk {len(pending)} nomor, dicek lewat form e-Bupot")
                    self._progress(
                        f"Nama lengkap tidak tersedia untuk {len(pending)} nomor, dicek lewat form e-Bupot", self._pct
                    )

            if pending and api is None:
                # The form needs the page settled; the API path already waited for
                # the page's own request, so this pause is for the form only
                self._sleep_unless_stopped(3)

            if pending and not self._validate_via_form(pending):
                return False

            counts = self._counts
            log.info(f"Validation complete: {counts['valid']} valid, {counts['invalid']} invalid, "
                     f"{counts['error']} error out of {counts['validated']} total")
            self._progress(
                f"Selesai: {counts['valid']} valid, {counts['invalid']} invalid, "
                f"{counts['error']} error dari {counts['validated']} data",
                100
            )
            return True

        except Exception as e:
            log.error(f"Error in CekNikNpwpAction: {e}")
            self._progress(f"Error: {str(e)}", 100)
            return False

    def _prepare_rows(self) -> list:
        """
        Settle the rows that need no website check and return the rest.

        Rows already "Valid" are skipped (counted valid) unless their name is
        masked with "*" (written by v1.0.20/v1.0.21): those are checked again.
        A malformed ID is "Invalid", rows without any ID are skipped. The ID of each remaining row
        is its NIK when well-formed, else its NPWP.

        Returns:
            list of (row, id_number) pairs still to be checked, in row order
        """
        pending = []
        total_items = len(self.nik_npwp_data)
        for idx, item in enumerate(self.nik_npwp_data):
            nik = item.get('nik', '')
            npwp = item.get('npwp', '')

            # Pick the ID by format: a malformed ID is never sent to the website
            if nik and self.validate_nik(nik):
                id_number = nik
            elif npwp and self.validate_npwp(npwp):
                id_number = npwp
            else:
                id_number = ""

            if item.get('status') == 'Valid' and is_masked(item.get('nama')):
                log.info(f"Entry {idx + 1}/{total_items} - Valid dengan nama tersensor, dicek ulang")
            elif item.get('status') == 'Valid':
                log.info(f"Entry {idx + 1}/{total_items} - Already Valid, skipping")
                item['validation_result'] = 'Skipped - Already Valid'
                self._counts["valid"] += 1
                self._counts["validated"] += 1
                continue

            if not id_number:
                if nik or npwp:
                    log.warning(f"Entry {idx + 1}/{total_items} - Format NIK/NPWP tidak valid, dilewati")
                    item['validation_result'] = 'Invalid'
                    item['status'] = 'Invalid'
                    item['nama'] = ''
                    self._counts["invalid"] += 1
                    self._counts["validated"] += 1
                else:
                    log.warning(f"Entry {idx + 1}/{total_items} - No NIK or NPWP found, skipping")
                    item['validation_result'] = 'Skipped - No ID'
                continue

            pending.append((item, id_number))
        return pending

    def _validate_via_api(self, api: TaxpayerApi, pending: list) -> tuple:
        """
        Check the pending IDs BATCH_SIZE at a time through getTaxpayerDetail.

        A failed batch is asked once more after a page refresh (fresh headers).
        Masked names are completed through search/nik (_fill_full_names).
        Only counts are logged, never names.

        Returns:
            ("done", leftover) when every batch was answered; leftover holds the
                pairs whose full name could not be fetched (usually empty),
            ("stopped", []) when the user pressed Stop (undecided rows untouched),
            ("fallback", leftover) with the pairs the API did not decide.
        """
        if not api.wait_for_auth(should_stop=self.is_stop_requested):
            if self.is_stop_requested():
                return ("stopped", [])
            log.warning("API CoreTax: header permintaan belum tertangkap")
            return ("fallback", pending)

        ids = list(dict.fromkeys(id_number for _, id_number in pending))
        chunks = [ids[i:i + BATCH_SIZE] for i in range(0, len(ids), BATCH_SIZE)]
        self._api_units, self._api_done = len(ids), 0.0
        done = 0
        name_leftover = []

        for index, chunk in enumerate(chunks):
            if index > 0 and self._sleep_unless_stopped(BATCH_DELAY):
                return ("stopped", [])
            if self.is_stop_requested():
                return ("stopped", [])

            result = api.lookup(chunk)
            if api.failed(result):
                log.warning(f"API CoreTax: permintaan gagal ({result.get('status')} {result.get('error')}), dicoba ulang")
                try:
                    self.driver.refresh()
                    refreshed = True
                except Exception as e:
                    log.warning(f"API CoreTax: halaman gagal di-refresh ({type(e).__name__})")
                    refreshed = False
                if refreshed and api.wait_for_auth(should_stop=self.is_stop_requested):
                    result = api.lookup(chunk)
                if self.is_stop_requested():
                    return ("stopped", [])
            if api.failed(result):
                log.warning(f"API CoreTax: permintaan tetap gagal ({result.get('status')} {result.get('error')})")
                rest = set(id_number for later in chunks[index:] for id_number in later)
                return ("fallback", [pair for pair in pending if pair[1] in rest] + name_leftover)

            found = {entry["id"]: entry for entry in result.get("found") or []}
            in_chunk = set(chunk)
            masked = {}  # id -> status_wp of found taxpayers whose name is masked
            for item, id_number in pending:
                if id_number not in in_chunk:
                    continue
                entry = found.get(id_number)
                if entry and is_masked(entry.get("name")):
                    masked[id_number] = entry.get("status_wp") or ""
                    continue
                if entry:
                    item['validation_result'] = 'Valid'
                    item['status'] = 'Valid'
                    item['nama'] = entry.get("name") or ""
                    item['status_wp'] = entry.get("status_wp") or ""
                    self._counts["valid"] += 1
                else:
                    item['validation_result'] = 'Invalid'
                    item['status'] = 'Invalid'
                    item['nama'] = ''
                    item['status_wp'] = ''
                    self._counts["invalid"] += 1
                self._counts["validated"] += 1

            done += len(chunk)
            log.info(f"API CoreTax: {len(found)} dari {len(chunk)} nomor terdaftar ({done}/{len(ids)})")
            self._api_done += len(chunk) - len(masked) / 2
            self._api_progress(f"Validasi API {done}/{len(ids)} nomor")

            if masked and not self._fill_full_names(api, pending, masked, name_leftover):
                return ("stopped", [])

        return ("done", name_leftover)

    def _fill_full_names(self, api: TaxpayerApi, pending: list, masked: dict, leftover: list) -> bool:
        """
        Set the full name of found taxpayers whose name CoreTax masked.

        Asks search/nik NAME_CHUNK IDs per call; when every answer of a call
        fails (expired token, server trouble) the page is refreshed and the call
        asked once more. A row gets "Valid" with the full
        name; when search/nik fails, has no name or answers masked again, the
        row keeps its old name, gets status_wp and is appended to `leftover`
        for the form. A masked name is never written to a row.

        Args:
            masked: {id: status_wp} of found IDs with a masked name

        Returns:
            False when the user pressed Stop (rows not yet answered stay untouched).
        """
        ids = list(masked)
        named = failed = 0
        for start in range(0, len(ids), NAME_CHUNK):
            if self.is_stop_requested():
                return False
            sub = ids[start:start + NAME_CHUNK]
            answer_list = api.full_names(sub)
            if all(a.get("error") for a in answer_list):
                log.warning("API CoreTax: semua permintaan nama gagal, halaman di-refresh dan dicoba ulang")
                try:
                    self.driver.refresh()
                    refreshed = True
                except Exception as e:
                    log.warning(f"API CoreTax: halaman gagal di-refresh ({type(e).__name__})")
                    refreshed = False
                if refreshed and api.wait_for_auth(should_stop=self.is_stop_requested):
                    answer_list = api.full_names(sub)
                if self.is_stop_requested():
                    return False
            answers = {a.get("id"): a for a in answer_list}
            in_sub = set(sub)
            for item, id_number in pending:
                if id_number not in in_sub:
                    continue
                answer = answers.get(id_number) or {}
                name = answer.get("name") or ""
                if answer.get("error") or not name or is_masked(name):
                    item['status_wp'] = masked[id_number]
                    leftover.append((item, id_number))
                    failed += 1
                    continue
                item['validation_result'] = 'Valid'
                item['status'] = 'Valid'
                item['nama'] = name
                item['status_wp'] = masked[id_number]
                self._counts["valid"] += 1
                self._counts["validated"] += 1
                named += 1
            got = start + len(sub)
            self._api_done += len(sub) / 2
            self._api_progress(f"Mengambil nama lengkap {got}/{len(ids)} nomor")
        log.info(f"API CoreTax: {named} nama lengkap dari search/nik, {failed} dicek lewat form e-Bupot")
        return True

    def _validate_via_form(self, pending: list) -> bool:
        """
        Validate (row, id_number) pairs one at a time through the e-Bupot form.

        Each result is stored on its row: "Valid" (with name), "Invalid" (CoreTax
        "not found" popup) or "Error" (website/session problem; the existing name
        is kept and the row is retried on the next run).

        Returns:
            False when the user pressed Stop (the current row is left untouched)
            or after MAX_CONSECUTIVE_ERRORS consecutive errors; True otherwise.
        """
        total = len(pending)
        previous_name = None
        consecutive_errors = 0
        base = max(self._pct, 10)  # carry on from the API path; never go back

        for idx, (item, id_number) in enumerate(pending):
            if self.is_stop_requested():
                log.warning(f"Form e-Bupot: stop requested at entry {idx + 1}/{total}")
                self._progress("Proses dihentikan oleh user", 100)
                return False

            log.info("-" * 80)
            log.info(f"Form e-Bupot: entry {idx + 1}/{total}")
            self._progress(f"Validasi {idx + 1}/{total}: {id_number}",
                           base + int((idx / total) * max(0, 95 - base)))

            status, new_name = self.validate_id_on_website(id_number, previous_name)

            if status == "Stopped":
                # Leave the entry untouched so it is validated on the next run
                log.warning(f"Form e-Bupot: stop requested during entry {idx + 1}/{total} - entry left unchanged")
                self._progress("Proses dihentikan oleh user", 100)
                return False

            if status == "Valid":
                item['validation_result'] = 'Valid'
                item['status'] = 'Valid'
                item['nama'] = new_name
                self._counts["valid"] += 1
                previous_name = new_name
                consecutive_errors = 0
            elif status == "Invalid":
                # CoreTax explicitly reported the ID as not registered
                item['validation_result'] = 'Invalid'
                item['status'] = 'Invalid'
                item['nama'] = ''
                item['status_wp'] = ''
                self._counts["invalid"] += 1
                consecutive_errors = 0
            else:
                # Website/session problem, not a verdict on the ID: keep the
                # existing name; the entry is re-validated on the next run
                item['validation_result'] = 'Error'
                item['status'] = 'Error'
                self._counts["error"] += 1
                consecutive_errors += 1

            self._counts["validated"] += 1

            if consecutive_errors >= self.MAX_CONSECUTIVE_ERRORS:
                log.error(f"Form e-Bupot: {consecutive_errors} consecutive errors - aborting (session expired?)")
                self._progress(
                    f"Dihentikan: {self.MAX_CONSECUTIVE_ERRORS} error berturut-turut, cek sesi login", 100
                )
                return False

            if idx < total - 1:
                # Configurable inter-validation delay for stability; fields are
                # cleared by validate_id_on_website() before each input
                inter_delay = self.timing_config.get_inter_validation_delay()
                log.debug(f"Form e-Bupot: inter_validation_delay {inter_delay:.2f}s")
                self._sleep_unless_stopped(inter_delay)

        return True

    def _clear_all_fields(self) -> bool:
        """
        Clear both NIK/NPWP input and Name field for a clean state.
        
        This is a faster alternative to page refresh for sequential processing.

        Returns:
            bool: True if the Name field is empty afterwards. Name detection
            relies on it: any non-empty value appearing later must be the
            website's answer for the new ID, not a leftover.
        """
        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            
            # Clear Name field
            name_cleared = self._clear_name_field()
            if not name_cleared:
                # Page not ready / session expired: don't spend more time on
                # the input field, the attempt fails anyway
                return False
            
            # Clear NIK/NPWP field (implicit wait off: a missing field must not block 10s)
            try:
                with self.no_implicit_wait():
                    input_field = self.driver.find_element(By.ID, "input-TaxIdentificationNumber")
                input_field.clear()
                # Fallback for clear()
                input_field.send_keys(Keys.CONTROL + "a")
                input_field.send_keys(Keys.BACKSPACE)
            except Exception as e:
                log.warning(f"Could not clear input field: {e}")
            
            return name_cleared
        except Exception as e:
            log.error(f"Error in _clear_all_fields: {e}")
            return False

    def _clear_name_field(self, id_number: str = None) -> bool:
        """
        Clear the Name field completely and verify it's empty.
        
        This method ensures the Name field is cleared before each validation
        to prevent stale data from previous validations (Requirement 1.1).
        
        Implementation Details:
        - Locates the Name field using ID "Name-input"
        - Reads and logs the previous value before clearing
        - Calls the clear() method on the field
        - Verifies the field is actually empty after clearing
        - Performs additional state verification using _verify_field_state()
        
        Error Handling:
        - TimeoutException: Field not found within 5 seconds
        - NoSuchElementException: Field doesn't exist
        - ElementNotInteractableException: Field is disabled or hidden
        - Returns False for any error, allowing retry logic to handle it
        
        Args:
            id_number: NIK/NPWP being validated (optional, for logging purposes)
        
        Returns:
            bool: True if field was successfully cleared and verified empty, False otherwise
            
        Example:
            >>> success = self._clear_name_field("1234567890123456")
            >>> if success:
            >>>     print("Field cleared successfully")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementNotInteractableException
            
            id_log = f" for NIK/NPWP {id_number}" if id_number else ""
            
            # Try to find the Name field
            try:
                with self.no_implicit_wait():
                    name_field = WebDriverWait(self.driver, 5).until(
                        EC.presence_of_element_located((By.ID, "Name-input"))
                    )
            except TimeoutException:
                log.warning(f"_clear_name_field{id_log}: Name field not found within timeout")
                return False
            except NoSuchElementException:
                log.warning(f"_clear_name_field{id_log}: Name field does not exist")
                return False
            
            # Get the current value before clearing (for logging)
            try:
                previous_value = name_field.get_attribute('value')
                if previous_value:
                    log.info(f"Clearing Name field{id_log}: Previous value = '{previous_value}'")
                else:
                    log.debug(f"_clear_name_field{id_log}: Field was already empty")
            except Exception as e:
                log.warning(f"_clear_name_field{id_log}: Could not read previous value: {e}")
                previous_value = None
            
            # Attempt to clear the field
            try:
                # Check if field is readonly or disabled
                is_enabled = name_field.is_enabled()
                is_readonly = name_field.get_attribute('readonly')
                
                if not is_enabled or is_readonly:
                    log.info(f"_clear_name_field{id_log}: Field is readonly or disabled, using JavaScript to clear")
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                else:
                    name_field.clear()
                    log.debug(f"_clear_name_field{id_log}: Field clear() method called")
            except ElementNotInteractableException:
                log.warning(f"_clear_name_field{id_log}: Field is not interactable, using JavaScript as fallback")
                try:
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                except Exception as js_e:
                    log.error(f"_clear_name_field{id_log}: JavaScript clear also failed: {js_e}")
                    return False
            except Exception as e:
                log.warning(f"_clear_name_field{id_log}: Error calling clear(), trying JavaScript fallback: {e}")
                try:
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                except Exception as js_e:
                    log.error(f"_clear_name_field{id_log}: JavaScript clear also failed: {js_e}")
                    return False
            
            # Verify the field is actually empty
            try:
                current_value = name_field.get_attribute('value')
                if current_value and current_value.strip():
                    log.warning(f"_clear_name_field{id_log}: Field not empty after clear, trying JS force clear")
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                    current_value = name_field.get_attribute('value')
                
                if current_value and current_value.strip():
                    log.error(f"_clear_name_field{id_log}: Field still not empty after multiple attempts: '{current_value}'")
                    return False
                else:
                    log.info(f"Name field cleared successfully{id_log}")
                    return True
            except Exception as e:
                log.error(f"_clear_name_field{id_log}: Error verifying field is empty: {e}")
                return False
                
        except Exception as e:
            log.error(f"_clear_name_field{id_log}: Unexpected error: {e}")
            return False

    def _wait_for_name_field_value(self, timeout: float = None, id_number: str = None) -> Optional[str]:
        """
        Wait until the (previously cleared) Name field shows a stable, non-empty value.

        Uses the NameFieldStable condition, polled at timing_config.poll_frequency,
        with implicit wait disabled so the timeout is honoured. Returns early when
        stop is requested, so Stop takes effect within one poll.

        Args:
            timeout: Maximum time to wait in seconds (default: uses timing_config)
            id_number: NIK/NPWP being validated (optional, for logging purposes)

        Returns:
            Optional[str]: The name, or None on timeout, stop request or error
        """
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import TimeoutException

        id_log = f" for NIK/NPWP {id_number}" if id_number else ""

        if timeout is None:
            timeout = self.timing_config.get_name_field_timeout()
        poll_freq = self.timing_config.poll_frequency
        log.info(f"Waiting for a stable Name field value{id_log} (timeout: {timeout:.2f}s, poll: {poll_freq:.2f}s)")

        condition = NameFieldStable((By.ID, "Name-input"))

        def stable_or_stop(driver):
            if self.is_stop_requested():
                return True
            return condition(driver)

        try:
            with self.no_implicit_wait():
                result = WebDriverWait(self.driver, timeout, poll_frequency=poll_freq).until(stable_or_stop)
        except TimeoutException:
            log.warning(f"_wait_for_name_field_value{id_log}: Timeout ({timeout:.2f}s) - no stable name appeared")
            return None
        except Exception as e:
            log.error(f"_wait_for_name_field_value{id_log}: Unexpected error: {e}")
            return None

        if result is True:
            log.warning(f"_wait_for_name_field_value{id_log}: Stop requested while waiting")
            return None

        log.info(f"Name field value{id_log}: '{result}'")
        return result

    def _verify_field_state(self, field_id: str, expected_state: str) -> bool:
        """
        Verify that a field is in the expected state.
        
        This method checks if a field matches the expected state, providing
        comprehensive field state verification for ensuring clean state between
        validations (Requirements 3.4, 5.4).
        
        Supported States:
        - 'empty': Field value is empty or contains only whitespace
        - 'filled': Field value contains non-whitespace content
        - 'enabled': Field is enabled and not readonly (truly interactable)
        - 'disabled': Field is disabled
        - 'readonly': Field has readonly attribute set
        - 'visible': Field is displayed on the page
        - 'hidden': Field is not displayed on the page
        
        Implementation Details:
        - Validates expected_state parameter against allowed values
        - Uses 5-second timeout to locate field
        - For 'hidden' state, returns True if field not found (as expected)
        - For 'enabled' state, checks both is_enabled() AND not readonly
        - Logs verification results for debugging
        
        Args:
            field_id: The ID attribute of the field to verify
            expected_state: The expected state to verify against (must be one of the supported states)
            
        Returns:
            bool: True if field state matches expectation, False otherwise
            
        Example:
            >>> # Verify Name field is empty before validation
            >>> is_empty = self._verify_field_state("Name-input", "empty")
            >>> if is_empty:
            >>>     print("Field is clean and ready")
            >>> 
            >>> # Verify field is enabled before interaction
            >>> is_enabled = self._verify_field_state("input-TaxIdentificationNumber", "enabled")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException
            
            # Validate expected_state parameter
            valid_states = ['empty', 'filled', 'enabled', 'disabled', 'readonly', 'visible', 'hidden']
            if expected_state not in valid_states:
                log.error(f"_verify_field_state: Invalid expected_state '{expected_state}'. Must be one of: {valid_states}")
                return False
            
            log.debug(f"_verify_field_state: Verifying field '{field_id}' is in state '{expected_state}'")
            
            # Try to find the field
            try:
                with self.no_implicit_wait():
                    field = WebDriverWait(self.driver, 5).until(
                        EC.presence_of_element_located((By.ID, field_id))
                    )
            except TimeoutException:
                log.warning(f"_verify_field_state: Field '{field_id}' not found within timeout")
                # If we're checking for 'hidden', not finding the element could mean it's hidden
                if expected_state == 'hidden':
                    log.info(f"_verify_field_state: Field '{field_id}' not found - matches 'hidden' expectation")
                    return True
                return False
            except NoSuchElementException:
                log.warning(f"_verify_field_state: Field '{field_id}' does not exist")
                if expected_state == 'hidden':
                    log.info(f"_verify_field_state: Field '{field_id}' does not exist - matches 'hidden' expectation")
                    return True
                return False
            
            # Check the state based on expected_state
            try:
                if expected_state == 'empty':
                    field_value = field.get_attribute('value')
                    is_empty = not field_value or not field_value.strip()
                    
                    if is_empty:
                        log.info(f"_verify_field_state: Field '{field_id}' is empty - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT empty (contains: '{field_value}') - does not match expectation")
                    
                    return is_empty
                
                elif expected_state == 'filled':
                    field_value = field.get_attribute('value')
                    is_filled = field_value and field_value.strip()
                    
                    if is_filled:
                        log.info(f"_verify_field_state: Field '{field_id}' is filled (contains: '{field_value}') - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT filled (empty) - does not match expectation")
                    
                    return bool(is_filled)
                
                elif expected_state == 'enabled':
                    is_enabled = field.is_enabled()
                    is_readonly = field.get_attribute('readonly')
                    is_truly_enabled = is_enabled and not is_readonly
                    
                    if is_truly_enabled:
                        log.info(f"_verify_field_state: Field '{field_id}' is enabled and not readonly - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT enabled (enabled={is_enabled}, readonly={is_readonly}) - does not match expectation")
                    
                    return is_truly_enabled
                
                elif expected_state == 'disabled':
                    is_disabled = not field.is_enabled()
                    
                    if is_disabled:
                        log.info(f"_verify_field_state: Field '{field_id}' is disabled - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT disabled - does not match expectation")
                    
                    return is_disabled
                
                elif expected_state == 'readonly':
                    is_readonly = field.get_attribute('readonly')
                    
                    if is_readonly:
                        log.info(f"_verify_field_state: Field '{field_id}' is readonly - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT readonly - does not match expectation")
                    
                    return bool(is_readonly)
                
                elif expected_state == 'visible':
                    is_visible = field.is_displayed()
                    
                    if is_visible:
                        log.info(f"_verify_field_state: Field '{field_id}' is visible - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT visible - does not match expectation")
                    
                    return is_visible
                
                elif expected_state == 'hidden':
                    is_hidden = not field.is_displayed()
                    
                    if is_hidden:
                        log.info(f"_verify_field_state: Field '{field_id}' is hidden - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT hidden (is visible) - does not match expectation")
                    
                    return is_hidden
                
                # Should never reach here due to validation above
                log.error(f"_verify_field_state: Unexpected state check for '{expected_state}'")
                return False
                
            except Exception as e:
                log.error(f"_verify_field_state: Error checking field state: {e}")
                return False
                
        except Exception as e:
            log.error(f"_verify_field_state: Unexpected error: {e}")
            return False

    def _check_for_popup(self, timeout: float = None, id_number: str = None) -> bool:
        """
        Check if the confirmation dialog popup appears and handle it.
        
        This method detects the confirmation dialog that appears when a NIK/NPWP
        is not registered in the CoreTax system. If the popup is found, it clicks
        the reject button to close it (Requirements 2.1, 2.2).
        
        Implementation Details:
        - Searches for popup using CSS selector: "div.p-dialog.p-confirm-dialog"
        - Verifies popup is actually displayed (not just present in DOM)
        - Attempts to click reject button using CSS selector: "button.p-confirm-dialog-reject"
        - Falls back to XPath selector if CSS selector fails
        - Falls back to JavaScript click if normal click is intercepted
        - Returns True even if button click fails (popup was detected)
        - Uses configurable timeout from timing_config (Requirement 4.2)
        - Logs actual timeout value being used (Requirement 7.3)
        
        Button Click Strategy (in order of attempts):
        1. Normal click using CSS selector
        2. XPath selector if CSS fails
        3. JavaScript click if click is intercepted
        
        Priority Logic:
        - Popup detection takes priority over filled Name field
        - If popup appears, entry is marked as invalid regardless of Name field value
        - This prevents false positives from stale data
        
        Args:
            timeout: Maximum time to wait for popup in seconds (default: uses timing_config)
            id_number: NIK/NPWP being validated (optional, for logging purposes)
            
        Returns:
            bool: True if popup was detected (regardless of whether button was clicked),
                  False if no popup found within timeout
                  
        Example:
            >>> popup_found = self._check_for_popup(id_number="1234567890123456")
            >>> if popup_found:
            >>>     print("NIK/NPWP is invalid - not registered")
            >>> else:
            >>>     print("No popup - may be valid")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException
            
            id_log = f" for NIK/NPWP {id_number}" if id_number else ""
            
            # Get timeout from timing_config if not explicitly provided (Requirement 4.2)
            if timeout is None:
                timeout = self.timing_config.popup_check_timeout
            
            # Log actual timeout value being used (Requirement 7.3)
            log.debug(f"_check_for_popup{id_log}: Using popup_check_timeout={timeout:.2f}s")
            log.info(f"Checking for confirmation dialog{id_log} (timeout: {timeout:.2f}s)")
            
            # Implicit wait disabled so the short explicit timeouts are honoured (NIK-4)
            with self.no_implicit_wait():
                # Try to find the confirmation dialog popup (stop-aware, so a Stop
                # request does not have to wait for the full popup timeout)
                try:
                    find_popup = EC.presence_of_element_located((
                        By.CSS_SELECTOR,
                        "div.p-dialog.p-confirm-dialog"
                    ))
                    popup = WebDriverWait(self.driver, timeout).until(
                        lambda d: self.is_stop_requested() or find_popup(d)
                    )
                    if popup is True:
                        log.info(f"_check_for_popup{id_log}: Stop requested while waiting for popup")
                        return False
                
                    # Verify the popup is actually displayed
                    if not popup.is_displayed():
                        log.debug(f"_check_for_popup{id_log}: Popup element found but not displayed")
                        return False
                
                    log.info(f"Confirmation dialog detected{id_log} - NIK/NPWP not registered")
                
                    # Try to find and click the reject button
                    try:
                        # Wait for the reject button to be clickable
                        reject_button = WebDriverWait(self.driver, 2).until(
                            EC.element_to_be_clickable((
                                By.CSS_SELECTOR,
                                "button.p-confirm-dialog-reject"
                            ))
                        )
                    
                        reject_button.click()
                        log.info(f"Successfully clicked 'Tidak' (reject) button to close popup{id_log}")
                    
                        # Small delay to ensure popup closes
                        import time
                        time.sleep(0.5)
                    
                        return True
                    
                    except TimeoutException:
                        log.warning(f"_check_for_popup{id_log}: Reject button not found or not clickable within timeout")
                    
                        # Try alternative selector using XPath
                        try:
                            reject_button_alt = self.driver.find_element(
                                By.XPATH,
                                "//button[contains(@class, 'p-confirm-dialog-reject')]"
                            )
                            reject_button_alt.click()
                            log.info(f"Successfully clicked reject button using alternative XPath selector{id_log}")
                        
                            import time
                            time.sleep(0.5)
                        
                            return True
                        
                        except NoSuchElementException:
                            log.error(f"_check_for_popup{id_log}: Reject button not found with alternative selector")
                            # Popup detected but couldn't close it - still return True as popup was found
                            return True
                        
                        except Exception as e:
                            log.error(f"_check_for_popup{id_log}: Error clicking reject button with alternative selector: {e}")
                            # Popup detected but couldn't close it - still return True as popup was found
                            return True
                        
                    except ElementClickInterceptedException:
                        log.warning(f"_check_for_popup{id_log}: Reject button click was intercepted, trying JavaScript click")
                    
                        # Try clicking using JavaScript as fallback
                        try:
                            reject_button = self.driver.find_element(
                                By.CSS_SELECTOR,
                                "button.p-confirm-dialog-reject"
                            )
                            self.driver.execute_script("arguments[0].click();", reject_button)
                            log.info(f"Successfully clicked reject button using JavaScript{id_log}")
                        
                            import time
                            time.sleep(0.5)
                        
                            return True
                        
                        except Exception as e:
                            log.error(f"_check_for_popup{id_log}: Error clicking reject button with JavaScript: {e}")
                            # Popup detected but couldn't close it - still return True as popup was found
                            return True
                        
                    except NoSuchElementException:
                        log.error(f"_check_for_popup{id_log}: Popup found but reject button element not found")
                        # Popup detected but couldn't close it - still return True as popup was found
                        return True
                    
                    except Exception as e:
                        log.error(f"_check_for_popup{id_log}: Error handling reject button: {e}")
                        # Popup detected but couldn't close it - still return True as popup was found
                        return True
                    
                except TimeoutException:
                    log.debug(f"No confirmation dialog found{id_log} within {timeout}s timeout")
                    return False
                
                except NoSuchElementException:
                    log.debug(f"_check_for_popup{id_log}: Confirmation dialog element does not exist")
                    return False
                
        except Exception as e:
            log.error(f"_check_for_popup{id_log}: Unexpected error: {e}")
            return False

    def _sleep_unless_stopped(self, seconds: float, slice_seconds: float = 0.2) -> bool:
        """
        Sleep in short slices so a Stop request is honoured quickly.

        Returns:
            bool: True if stop was requested (sleep cut short), False otherwise
        """
        remaining = seconds
        while True:
            if self.is_stop_requested():
                return True
            if remaining <= 0:
                return False
            step = min(slice_seconds, remaining)
            time.sleep(step)
            remaining -= step

    def validate_id_on_website(self, id_number: str, previous_name: Optional[str] = None,
                               max_retries: int = 2) -> tuple[str, Optional[str]]:
        """
        Validate NIK/NPWP on the CoreTax website, retrying transient failures.

        Each attempt (see _validate_once): clear the Name and NIK/NPWP fields,
        type the ID and press Tab, wait for a stable non-empty Name value, then
        check for the CoreTax "not found" confirmation popup.

        Args:
            id_number: NIK or NPWP to validate (16 or 15 digits)
            previous_name: Name of the previous valid entry (logging only; the
                Name field is cleared before every input, so an identical name
                is detected correctly)
            max_retries: Maximum number of retry attempts (default: 2, total 3 attempts)

        Returns:
            tuple[str, Optional[str]]: (status, name) where status is
                - "Valid": registered; name is the name shown by CoreTax
                - "Invalid": CoreTax showed the "not found" popup
                - "Error": no verdict (name timeout, field not found, exception,
                  session problem) after all attempts
                - "Stopped": stop was requested; the caller must leave the entry untouched
        """
        log.info(f"=== Starting validation for NIK/NPWP: {id_number} ===")
        log.debug(f"Previous valid name: '{previous_name if previous_name else '(none)'}'")

        for attempt in range(max_retries + 1):  # +1 because first attempt is not a retry
            if self.is_stop_requested():
                log.warning(f"Stop requested - validation of NIK/NPWP {id_number} aborted")
                return ("Stopped", None)

            if attempt > 0:
                log.info(f"--- Retry attempt {attempt}/{max_retries} for NIK/NPWP: {id_number} ---")
            else:
                log.info(f"--- Initial validation attempt for NIK/NPWP: {id_number} ---")

            try:
                status, detail = self._validate_once(id_number)
            except Exception as e:
                status, detail = None, f"unexpected error: {type(e).__name__}: {e}"

            if status is not None:
                name_log = f" (Name: {detail})" if detail else ""
                log.info(f"=== Validation complete for {id_number}: {status}{name_log} ===")
                return (status, detail)

            log.warning(f"Attempt {attempt + 1}/{max_retries + 1} failed for NIK/NPWP {id_number}: {detail}")
            if attempt < max_retries and self._sleep_unless_stopped(1):
                log.warning(f"Stop requested - validation of NIK/NPWP {id_number} aborted before retry")
                return ("Stopped", None)

        if self.is_stop_requested():
            return ("Stopped", None)

        log.error(f"=== Validation complete for {id_number}: ERROR after {max_retries + 1} attempts "
                  f"(no verdict from CoreTax - not marked Invalid) ===")
        return ("Error", None)

    def _validate_once(self, id_number: str) -> tuple:
        """
        Perform a single validation attempt.

        Returns:
            tuple: ("Valid", name), ("Invalid", None) or ("Stopped", None) for a
            definitive outcome, or (None, reason) when the attempt failed and may
            be retried. Unexpected Selenium errors propagate to the caller.
        """
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import TimeoutException

        # Step 1: Clean state. Name detection relies on the Name field being
        # empty before input, so any value that appears afterwards is the
        # website's answer for this ID (even if equal to the previous name).
        log.info("Step 1: Clearing Name and NIK/NPWP fields")
        cleared = self._clear_all_fields()
        if self.is_stop_requested():
            return ("Stopped", None)
        if not cleared:
            return (None, "Name field could not be cleared (page not ready or session expired?)")

        # Step 2: Fill the NIK/NPWP input field and press Tab
        log.info(f"Step 2: Filling NIK/NPWP input field with: {id_number}")
        try:
            with self.no_implicit_wait():
                input_field = WebDriverWait(self.driver, random.randint(2, 5)).until(
                    EC.presence_of_element_located((By.ID, "input-TaxIdentificationNumber"))
                )
        except TimeoutException:
            return (None, "NIK/NPWP input field not found")

        try:
            input_field.clear()
        except Exception as clear_e:
            log.warning(f"Failed to clear input field using clear(), trying CTRL+A + BACKSPACE: {clear_e}")
            input_field.send_keys(Keys.CONTROL + "a")
            input_field.send_keys(Keys.BACKSPACE)

        # Small delay before typing using configurable input_delay (Requirement 3.3)
        if self._sleep_unless_stopped(self.timing_config.get_input_delay()):
            return ("Stopped", None)

        input_field.send_keys(id_number)
        log.info(f"Successfully filled NIK/NPWP input field: {id_number}")

        # Small delay before Tab using configurable input_delay (Requirement 3.4)
        if self._sleep_unless_stopped(self.timing_config.get_input_delay()):
            return ("Stopped", None)

        try:
            ActionChains(self.driver).send_keys(Keys.TAB).perform()
            log.info("Simulated Tab key press using ActionChains to trigger validation")
        except Exception as tab_e:
            log.warning(f"ActionChains TAB failed, using fallback: {tab_e}")
            input_field.send_keys(Keys.TAB)
            log.info("Simulated Tab key press using fallback method")

        # Step 3: Wait for a stable, non-empty Name value
        log.info(f"Step 3: Waiting for Name field value for NIK/NPWP {id_number}")
        new_name = self._wait_for_name_field_value(id_number=id_number)
        if self.is_stop_requested():
            return ("Stopped", None)

        # Step 4: The "not found" popup is the only authoritative Invalid signal
        # and takes priority over any Name field value (Requirement 2.4)
        log.info(f"Step 4: Checking for confirmation dialog popup for NIK/NPWP {id_number}")
        if self._check_for_popup(id_number=id_number):
            if new_name:
                log.warning(f"Name field showed '{new_name}' but popup appeared for NIK/NPWP {id_number} - treating as INVALID")
            return ("Invalid", None)
        if self.is_stop_requested():
            return ("Stopped", None)

        if new_name:
            return ("Valid", new_name)

        return (None, "no stable name within timeout and no 'not found' popup")

    @staticmethod
    def validate_nik(nik: str) -> bool:
        """
        Validate NIK format (16 digits)

        Args:
            nik: NIK string to validate (should be pre-cleaned)

        Returns:
            bool: True if valid
        """
        if not nik:
            log.debug("NIK validation failed: empty value")
            return False

        # For backward compatibility, still clean the input
        # but log if cleaning was needed (indicates data wasn't pre-cleaned)
        nik_clean = nik.replace(" ", "").replace("-", "").replace(".", "")

        if nik != nik_clean:
            log.debug(f"NIK validation: additional cleaning needed '{nik}' -> '{nik_clean}'")

        # Check if exactly 16 digits
        is_valid = nik_clean.isdigit() and len(nik_clean) == 16

        if not is_valid:
            if not nik_clean.isdigit():
                log.debug(f"NIK validation failed: contains non-digits '{nik_clean}'")
            elif len(nik_clean) != 16:
                log.debug(f"NIK validation failed: wrong length {len(nik_clean)} (expected 16) '{nik_clean}'")
        else:
            log.debug(f"NIK validation passed: '{nik_clean}'")

        return is_valid

    @staticmethod
    def validate_npwp(npwp: str) -> bool:
        """
        Validate NPWP format (15 or 16 digits)
        
        Supports both traditional 15-digit NPWP and new 16-digit NPWP
        (which matches NIK format due to pemadanan/matching system)

        Args:
            npwp: NPWP string to validate (should be pre-cleaned)

        Returns:
            bool: True if valid (15 or 16 digits)
        """
        if not npwp:
            log.debug("NPWP validation failed: empty value")
            return False

        # For backward compatibility, still clean the input
        # but log if cleaning was needed (indicates data wasn't pre-cleaned)
        npwp_clean = npwp.replace(" ", "").replace("-", "").replace(".", "")

        if npwp != npwp_clean:
            log.debug(f"NPWP validation: additional cleaning needed '{npwp}' -> '{npwp_clean}'")

        # Check if it's all digits first
        if not npwp_clean.isdigit():
            log.debug(f"NPWP validation failed: contains non-digits '{npwp_clean}'")
            return False
        
        # Check if exactly 15 digits (traditional NPWP) or 16 digits (NIK-matched NPWP)
        npwp_length = len(npwp_clean)
        is_valid = npwp_length in [15, 16]

        if not is_valid:
            log.debug(f"NPWP validation failed: wrong length {npwp_length} (expected 15 or 16) '{npwp_clean}'")
        else:
            format_type = "traditional 15-digit" if npwp_length == 15 else "NIK-matched 16-digit"
            log.debug(f"NPWP validation passed ({format_type}): '{npwp_clean}'")

        return is_valid

    @staticmethod
    def format_nik(nik: str) -> str:
        """
        Format NIK to clean format (16 digits without separators)

        Args:
            nik: NIK string

        Returns:
            str: Formatted NIK
        """
        return nik.replace(" ", "").replace("-", "")

    @staticmethod
    def format_npwp(npwp: str) -> str:
        """
        Format NPWP to standard format (XX.XXX.XXX.X-XXX.XXX)

        Args:
            npwp: NPWP string

        Returns:
            str: Formatted NPWP
        """
        # Clean NPWP
        npwp_clean = npwp.replace(" ", "").replace("-", "").replace(".", "")

        # Format: XX.XXX.XXX.X-XXX.XXX
        if len(npwp_clean) == 15:
            return f"{npwp_clean[0:2]}.{npwp_clean[2:5]}.{npwp_clean[5:8]}.{npwp_clean[8]}-{npwp_clean[9:12]}.{npwp_clean[12:15]}"

        return npwp_clean

    @staticmethod
    def clean_numeric_string(value) -> str:
        """
        Clean numeric string by removing decimal artifacts from pandas conversion

        Args:
            value: Raw value from pandas (could be int, float, str, or None)

        Returns:
            str: Clean string without decimal artifacts
        """
        if value is None:
            return ""

        # Convert to string first
        str_value = str(value).strip()

        # Handle empty or 'nan' values
        if not str_value or str_value.lower() in ['nan', 'none', 'null']:
            return ""

        # Strings such as "9201234567890123.0": strip ".0" textually, because
        # float() would lose precision above 2**53 and change the identifier.
        if isinstance(value, str):
            m = re.fullmatch(r"(\d+)\.0+", str_value)
            if m:
                return m.group(1)
            return str_value

        # Real float values (e.g. from pandas): whole numbers become int strings
        if '.' in str_value:
            try:
                float_val = float(str_value)
                if float_val == int(float_val):
                    return str(int(float_val))
            except (ValueError, OverflowError):
                if str_value.endswith('.0'):
                    return str_value[:-2]

        return str_value

    @staticmethod
    def _digits_only(raw_value, label: str) -> str:
        """Return digits only from a raw value (separators and non-digits dropped)."""
        cleaned = CekNikNpwpAction.clean_numeric_string(raw_value)
        if not cleaned:
            return ""
        if not cleaned.replace(" ", "").replace("-", "").replace(".", "").isdigit():
            log.warning(f"{label} contains non-digit characters: {cleaned}")
        return "".join(ch for ch in cleaned if ch.isdigit())

    @staticmethod
    def _is_excel_number(raw_value) -> bool:
        """True for int/float (Excel may have dropped a leading zero); bool is excluded."""
        return isinstance(raw_value, numbers.Real) and not isinstance(raw_value, bool)

    @staticmethod
    def clean_nik_data(raw_value) -> str:
        """
        Clean NIK data from various input formats.

        Returns digits only, never truncated. The length may be wrong;
        validate_nik rejects that. Only a numeric (int/float) 15-digit value
        is zero-padded to 16 digits (Excel dropped the leading zero).
        Returns "" only for empty/None/NaN input.
        """
        cleaned = CekNikNpwpAction._digits_only(raw_value, "NIK")
        if cleaned and CekNikNpwpAction._is_excel_number(raw_value) and len(cleaned) == 15:
            cleaned = cleaned.zfill(16)
            log.info("NIK numeric 15 digit dilengkapi nol di depan")
        return cleaned

    @staticmethod
    def clean_npwp_data(raw_value) -> str:
        """
        Clean NPWP data from various input formats.

        Returns digits only, never truncated. The length may be wrong;
        validate_npwp rejects that. Only a numeric (int/float) 14-digit value
        is zero-padded to 15 digits (Excel dropped the leading zero).
        Returns "" only for empty/None/NaN input.
        """
        cleaned = CekNikNpwpAction._digits_only(raw_value, "NPWP")
        if cleaned and CekNikNpwpAction._is_excel_number(raw_value) and len(cleaned) == 14:
            cleaned = cleaned.zfill(15)
            log.info("NPWP numeric 14 digit dilengkapi nol di depan")
        return cleaned

    @staticmethod
    def build_entry(nik_raw, npwp_raw) -> Optional[dict]:
        """
        Build a NIK/NPWP table entry from raw input.

        Returns None when both IDs are empty after cleaning. Status is
        "Pending" when every non-empty ID has a valid format, otherwise
        "Invalid". "Valid" is only ever set by the website check.
        """
        nik = CekNikNpwpAction.clean_nik_data(nik_raw)
        npwp = CekNikNpwpAction.clean_npwp_data(npwp_raw)
        if not nik and not npwp:
            return None
        nik_ok = not nik or CekNikNpwpAction.validate_nik(nik)
        npwp_ok = not npwp or CekNikNpwpAction.validate_npwp(npwp)
        status = "Pending" if (nik_ok and npwp_ok) else "Invalid"
        return {"nik": nik, "npwp": npwp, "status": status, "nama": "", "status_wp": ""}

    @staticmethod
    def to_export_frame(rows: list) -> "pd.DataFrame":
        """DataFrame with fixed columns nik, npwp, nama, status_wp, status (missing -> "")."""
        return pd.DataFrame(rows).reindex(
            columns=["nik", "npwp", "nama", "status_wp", "status"], fill_value=""
        )
