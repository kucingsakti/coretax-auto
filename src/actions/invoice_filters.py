"""Filters of the CoreTax e-Faktur invoice lists: Masa Pajak, Tahun, Tanggal Faktur Pajak.

The lists (output-tax, input-tax, output-return, input-return under
/e-invoice-portal/id-ID/) and their filter widgets are described in
docs/superpowers/specs/2026-12-13-filter-masa-tanggal-faktur-design.md.
"""
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Sequence

from selenium.common.exceptions import WebDriverException

from src.utils.logger import log

BULAN = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)
SEMUA = "Semua"

DATE_FORMAT = "%d-%m-%Y"
_DATE_PATTERN = re.compile(r"^\d{2}-\d{2}-\d{4}$")
_YEAR_PATTERN = re.compile(r"^\d{4}$")


class InvoiceFilterError(Exception):
    """A filter could not be applied on the CoreTax page."""


def _optional(text: str) -> Optional[str]:
    text = (text or "").strip()
    return None if text in ("", SEMUA) else text


def _parse_date(text: str) -> Optional[date]:
    text = (text or "").strip()
    if not text:
        return None
    if not _DATE_PATTERN.match(text):
        raise ValueError(f"Format tanggal '{text}' salah, gunakan dd-mm-yyyy")
    try:
        return datetime.strptime(text, DATE_FORMAT).date()
    except ValueError:
        raise ValueError(f"Tanggal '{text}' tidak valid") from None


@dataclass(frozen=True)
class InvoiceFilters:
    """Filter values for an invoice list. None means "Semua" (not filtered)."""

    bulan: Optional[str] = None
    tahun: Optional[str] = None
    tanggal_dari: Optional[date] = None
    tanggal_sampai: Optional[date] = None

    @classmethod
    def from_inputs(
        cls, bulan: str, tahun: str, dari_text: str, sampai_text: str
    ) -> "InvoiceFilters":
        """Build filters from the GUI's texts; raises ValueError with an Indonesian message."""
        bulan = _optional(bulan)
        if bulan is not None:
            match = next((b for b in BULAN if b.lower() == bulan.lower()), None)
            if match is None:
                raise ValueError(f"Bulan '{bulan}' tidak dikenal")
            bulan = match

        tahun = _optional(tahun)
        if tahun is not None and not _YEAR_PATTERN.match(tahun):
            raise ValueError(f"Tahun '{tahun}' tidak valid")

        dari = _parse_date(dari_text)
        sampai = _parse_date(sampai_text)
        # One filled date means a one-day range
        dari = dari or sampai
        sampai = sampai or dari
        if dari and dari > sampai:
            raise ValueError("Tanggal Dari tidak boleh setelah tanggal Sampai")

        return cls(bulan, tahun, dari, sampai)

    def describe(self) -> str:
        if self.tanggal_dari:
            tanggal = (
                f"{self.tanggal_dari.strftime(DATE_FORMAT)} s.d. "
                f"{self.tanggal_sampai.strftime(DATE_FORMAT)}"
            )
        else:
            tanggal = SEMUA
        return (
            f"Masa Pajak: {self.bulan or SEMUA} {self.tahun or SEMUA} | "
            f"Tanggal Faktur: {tanggal}"
        )

    def filename_suffix(self) -> str:
        suffix = ""
        if self.bulan or self.tahun:
            tahun = self.tahun or "semua"
            bulan = f"{BULAN.index(self.bulan) + 1:02d}" if self.bulan else "00"
            suffix += f"_{tahun}{bulan}"
        if self.tanggal_dari:
            suffix += f"_{self.tanggal_dari:%Y%m%d}-{self.tanggal_sampai:%Y%m%d}"
        return suffix

    def masa_warning(self) -> Optional[str]:
        """Warning when Masa Pajak/Tahun share no month with the Tanggal Faktur range.

        CoreTax combines the filters, so such a list is usually empty.
        """
        if not self.tanggal_dari or not (self.bulan or self.tahun):
            return None
        month = BULAN.index(self.bulan) + 1 if self.bulan else None
        year, current = self.tanggal_dari.year, self.tanggal_dari.month
        while (year, current) <= (self.tanggal_sampai.year, self.tanggal_sampai.month):
            if (month is None or current == month) and self.tahun in (None, str(year)):
                return None
            year, current = (year + 1, 1) if current == 12 else (year, current + 1)
        return (
            f"Masa Pajak {self.bulan or SEMUA} {self.tahun or SEMUA} tidak beririsan dengan "
            f"Tanggal Faktur {self.tanggal_dari.strftime(DATE_FORMAT)} s.d. "
            f"{self.tanggal_sampai.strftime(DATE_FORMAT)}, hasil bisa kosong. "
            f"Pilih '{SEMUA}' di Bulan dan Tahun untuk hanya memfilter Tanggal Faktur."
        )

    def expected_date_text(self) -> str:
        """What CoreTax shows in #TaxInvoiceDate once the range is picked."""
        if not self.tanggal_dari:
            return ""
        return (
            f"{self.tanggal_dari.strftime(DATE_FORMAT)} - "
            f"{self.tanggal_sampai.strftime(DATE_FORMAT)}"
        )


def months_to_toggle(selected: Sequence[str], bulan: Optional[str]) -> list:
    """Multiselect items to click so that exactly [bulan] (or nothing) stays selected."""
    toggles = [month for month in selected if month != bulan]
    if bulan and bulan not in selected:
        toggles.append(bulan)
    return toggles


def decade_steps(visible_years: Sequence[int], year: int) -> int:
    """Clicks on the year picker's next (+) or prev (-) button to show `year`'s decade."""
    return year // 10 - min(visible_years) // 10


# --- Applying the filters on a CoreTax invoice list --------------------------
# Every interaction is a small script run through driver.execute_script: the
# fixed top navigation bar (ul.tw-nav-list) can intercept Selenium clicks, and
# the PrimeNG overlays are appended to <body>.

STEP_DELAY = 0.3  # seconds between UI steps, for PrimeNG to render
STEP_TIMEOUT = 3.0  # seconds to wait for an overlay element to appear
VERIFY_TIMEOUT = 5.0  # seconds to wait for the filters to show the requested values
DECADE_NAV_LIMIT = 20

_TEXT_JS = "var text = function (el) { return el ? el.textContent.replace(/\\s+/g, ' ').trim() : ''; };"

# {period_kind, selected_months, year, date_text}; period_kind is null when the
# page has no Masa Pajak filter. The months come from the widget's label, e.g.
# "November, Desember"; the placeholder "Pilih Masa Pajak" gives [].
# A hidden page (minimized or, without the launch flags, covered window) renders
# no frames: PrimeNG overlays stay "ng-animating" and never open or close.
PAGE_VISIBLE_SCRIPT = "return document.visibilityState === 'visible';"

READ_STATE_SCRIPT = _TEXT_JS + """
    var months = %s;
    var period = document.querySelector('#filterTaxInvoicePeriod');
    var kind = null, label = '';
    if (period) {
        var tag = period.tagName.toLowerCase();
        kind = tag === 'p-dropdown' ? 'dropdown' : (tag === 'p-multiselect' ? 'multiselect' : null);
        label = text(period.querySelector('.p-dropdown-label, .p-multiselect-label'));
    }
    var selected = label.split(',').map(function (s) { return s.trim(); })
        .filter(function (s) { return months.indexOf(s) !== -1; });
    var year = document.querySelector('#filterTaxInvoiceYear input');
    var dateInput = document.querySelector('#TaxInvoiceDate');
    return {
        period_kind: kind,
        selected_months: selected,
        year: year ? year.value : '',
        date_text: dateInput ? dateInput.value : ''
    };
""" % json.dumps(list(BULAN))

OPEN_PERIOD_SCRIPT = """
    var el = document.querySelector(
        '#filterTaxInvoicePeriod .p-dropdown, #filterTaxInvoicePeriod .p-multiselect');
    if (el) { el.click(); }
"""

CLEAR_DROPDOWN_SCRIPT = """
    var icon = document.querySelector('#filterTaxInvoicePeriod .p-dropdown-clear-icon');
    if (icon) { icon.click(); }
"""

# arguments[0]: month name. Returns false while the panel or the item is missing.
PICK_DROPDOWN_ITEM_SCRIPT = _TEXT_JS + """
    var items = document.querySelectorAll('.p-dropdown-panel .p-dropdown-item');
    for (var i = 0; i < items.length; i++) {
        if (text(items[i]) === arguments[0]) { items[i].click(); return true; }
    }
    return false;
"""

# Selected months of the open multiselect panel; null while the panel is missing
READ_PANEL_MONTHS_SCRIPT = _TEXT_JS + """
    var panel = document.querySelector('.p-multiselect-panel');
    if (!panel) { return null; }
    return Array.prototype.map.call(
        panel.querySelectorAll('.p-multiselect-item.p-highlight'), text);
"""

# arguments[0]: month name to click, which toggles it. One click per call: of
# several clicks in one script CoreTax applies only the first.
CLICK_PANEL_MONTH_SCRIPT = _TEXT_JS + """
    var items = document.querySelectorAll('.p-multiselect-panel .p-multiselect-item');
    for (var i = 0; i < items.length; i++) {
        if (text(items[i]) === arguments[0]) { items[i].click(); return true; }
    }
    return false;
"""

CLOSE_PANEL_SCRIPT = """
    var close = document.querySelector('.p-multiselect-panel .p-multiselect-close');
    if (close) { close.click(); }
"""

# arguments[0]: the year, or '' to clear the filter
SET_YEAR_SCRIPT = """
    var input = document.querySelector('#filterTaxInvoiceYear input');
    if (!input) { return false; }
    input.value = arguments[0];
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
"""

OPEN_DATEPICKER_SCRIPT = """
    if (!document.querySelector('.p-datepicker')) {
        var input = document.querySelector('#TaxInvoiceDate');
        if (input) { input.click(); }
    }
"""

CLEAR_DATE_SCRIPT = _TEXT_JS + """
    var buttons = document.querySelectorAll('.p-datepicker .p-datepicker-buttonbar button');
    for (var i = 0; i < buttons.length; i++) {
        if (text(buttons[i]) === 'Clear') { buttons[i].click(); return true; }
    }
    return false;
"""

# Years of the picker's year view (one decade); null until that view shows
SHOW_YEAR_VIEW_SCRIPT = _TEXT_JS + """
    var years = document.querySelectorAll('.p-datepicker .p-yearpicker-year');
    if (years.length) {
        return Array.prototype.map.call(years, function (y) { return parseInt(text(y), 10); });
    }
    var button = document.querySelector('.p-datepicker .p-datepicker-year');
    if (button) { button.click(); }
    return null;
"""

# arguments[0]: +1 shows the next decade, -1 the previous one
DECADE_NAV_SCRIPT = """
    var button = document.querySelector(
        arguments[0] > 0 ? '.p-datepicker .p-datepicker-next' : '.p-datepicker .p-datepicker-prev');
    if (button) { button.click(); }
"""

# arguments[0]: year to click in the year view
PICK_YEAR_SCRIPT = _TEXT_JS + """
    var years = document.querySelectorAll('.p-datepicker .p-yearpicker-year');
    for (var i = 0; i < years.length; i++) {
        if (text(years[i]) === String(arguments[0])) { years[i].click(); return true; }
    }
    return false;
"""

# arguments[0]: month index 0-11 (the labels are English: Jan..Dec)
PICK_MONTH_SCRIPT = """
    var months = document.querySelectorAll('.p-datepicker .p-monthpicker-month');
    if (months.length !== 12) { return false; }
    months[arguments[0]].click();
    return true;
"""

# arguments[0]: day of the month shown; other months' days carry p-disabled
PICK_DAY_SCRIPT = _TEXT_JS + """
    var days = document.querySelectorAll('.p-datepicker td > span:not(.p-disabled)');
    for (var i = 0; i < days.length; i++) {
        if (text(days[i]) === String(arguments[0])) { days[i].click(); return true; }
    }
    return false;
"""

# PrimeNG closes the picker on an outside mousedown; CoreTax applies the range on close.
# Returns true once the picker is gone.
CLOSE_DATEPICKER_SCRIPT = """
    if (document.querySelector('.p-datepicker')) {
        ['mousedown', 'mouseup', 'click'].forEach(function (type) {
            document.body.dispatchEvent(new MouseEvent(type, {bubbles: true, cancelable: true, view: window}));
        });
    }
    return !document.querySelector('.p-datepicker');
"""

REFRESH_SCRIPT = """
    var button = document.querySelector('button[icon="pi pi-refresh"]');
    if (!button) { return false; }
    button.click();
    return true;
"""


def _wait_for(driver, script, accept, timeout, *args):
    """Run script until accept(result) holds or timeout passes; return the last result."""
    deadline = time.monotonic() + timeout
    while True:
        result = driver.execute_script(script, *args)
        if accept(result) or time.monotonic() >= deadline:
            return result
        time.sleep(STEP_DELAY)


def _step(driver, script, *args):
    result = driver.execute_script(script, *args)
    time.sleep(STEP_DELAY)
    return result


def _ensure_page_visible(driver) -> None:
    """Restore a minimized or covered Chrome window so PrimeNG overlays can animate."""
    if driver.execute_script(PAGE_VISIBLE_SCRIPT):
        return
    log.info("Jendela Chrome tidak terlihat, menampilkan kembali...")
    driver.minimize_window()
    driver.maximize_window()
    if not _wait_for(driver, PAGE_VISIBLE_SCRIPT, bool, STEP_TIMEOUT):
        raise InvoiceFilterError(
            "Jendela Chrome tidak terlihat (minimize/tertutup jendela lain), "
            "filter tidak bisa diterapkan"
        )


def _apply_period(driver, kind: str, bulan: Optional[str]) -> None:
    if kind == "dropdown":
        if bulan is None:
            _step(driver, CLEAR_DROPDOWN_SCRIPT)
            return
        _step(driver, OPEN_PERIOD_SCRIPT)
        if not _wait_for(driver, PICK_DROPDOWN_ITEM_SCRIPT, bool, STEP_TIMEOUT, bulan):
            raise InvoiceFilterError(f"Bulan '{bulan}' tidak ada di pilihan Masa Pajak")
        time.sleep(STEP_DELAY)
        return

    _step(driver, OPEN_PERIOD_SCRIPT)
    selected = _wait_for(
        driver, READ_PANEL_MONTHS_SCRIPT, lambda r: r is not None, STEP_TIMEOUT
    )
    if selected is None:
        raise InvoiceFilterError("Pilihan Masa Pajak tidak terbuka")
    for _ in range(len(BULAN) + 1):
        toggles = months_to_toggle(selected or [], bulan)
        if not toggles:
            break
        _step(driver, CLICK_PANEL_MONTH_SCRIPT, toggles[0])
        selected = driver.execute_script(READ_PANEL_MONTHS_SCRIPT)
    _step(driver, CLOSE_PANEL_SCRIPT)


def _pick_date(driver, day: date) -> None:
    failed = InvoiceFilterError(f"Gagal memilih tanggal {day:%d-%m-%Y} di kalender")
    _step(driver, OPEN_DATEPICKER_SCRIPT)
    for _ in range(DECADE_NAV_LIMIT + 1):
        years = _wait_for(driver, SHOW_YEAR_VIEW_SCRIPT, bool, STEP_TIMEOUT)
        if not years:
            raise failed
        steps = decade_steps(years, day.year)
        if steps == 0:
            break
        _step(driver, DECADE_NAV_SCRIPT, 1 if steps > 0 else -1)
    else:
        raise failed
    for script, arg in (
        (PICK_YEAR_SCRIPT, day.year),
        (PICK_MONTH_SCRIPT, day.month - 1),
        (PICK_DAY_SCRIPT, day.day),
    ):
        if not _wait_for(driver, script, bool, STEP_TIMEOUT, arg):
            raise failed
        time.sleep(STEP_DELAY)


def _apply_date_range(driver, filters: InvoiceFilters) -> None:
    _step(driver, OPEN_DATEPICKER_SCRIPT)
    _step(driver, CLEAR_DATE_SCRIPT)
    if filters.tanggal_dari:
        for day in (filters.tanggal_dari, filters.tanggal_sampai):
            _pick_date(driver, day)
    if not _wait_for(driver, CLOSE_DATEPICKER_SCRIPT, bool, STEP_TIMEOUT):
        raise InvoiceFilterError("Kalender Tanggal Faktur tidak tertutup")
    time.sleep(STEP_DELAY)


def apply_invoice_filters(driver, filters: InvoiceFilters, refresh_wait: float = 5.0) -> None:
    """Set Masa Pajak, Tahun and Tanggal Faktur Pajak on the open invoice list, then refresh.

    Every filter is set, so "Semua" (None) clears CoreTax's own default. Raises
    InvoiceFilterError when a filter cannot be set or does not show the
    requested value afterwards; the list is then not refreshed. Browser errors are
    raised as InvoiceFilterError too, so callers can show the reason.
    """
    try:
        _apply_invoice_filters(driver, filters, refresh_wait)
    except WebDriverException as e:
        raise InvoiceFilterError(f"Browser error: {str(e).strip()}") from e


def _apply_invoice_filters(driver, filters: InvoiceFilters, refresh_wait: float) -> None:
    state = _wait_for(
        driver, READ_STATE_SCRIPT, lambda s: bool(s and s["period_kind"]), VERIFY_TIMEOUT
    )
    if not state or not state["period_kind"]:
        raise InvoiceFilterError("Filter Masa Pajak tidak ditemukan di halaman")

    log.info(f"Menerapkan filter: {filters.describe()}")
    _ensure_page_visible(driver)
    _apply_period(driver, state["period_kind"], filters.bulan)
    _step(driver, SET_YEAR_SCRIPT, filters.tahun or "")
    _apply_date_range(driver, filters)

    expected_months = [filters.bulan] if filters.bulan else []
    expected_year = filters.tahun or ""
    expected_date = filters.expected_date_text()
    state = _wait_for(
        driver,
        READ_STATE_SCRIPT,
        lambda s: bool(s)
        and s["selected_months"] == expected_months
        and s["year"] == expected_year
        and s["date_text"] == expected_date,
        VERIFY_TIMEOUT,
    )
    if not (
        state
        and state["selected_months"] == expected_months
        and state["year"] == expected_year
        and state["date_text"] == expected_date
    ):
        state = state or {}
        raise InvoiceFilterError(
            f"Filter tidak sesuai di CoreTax: masa {state.get('selected_months')}, "
            f"tahun '{state.get('year')}', tanggal '{state.get('date_text')}'"
        )
    log.info("Filter diterapkan, memuat ulang daftar faktur...")

    if not driver.execute_script(REFRESH_SCRIPT):
        raise InvoiceFilterError("Tombol refresh tidak ditemukan")
    time.sleep(refresh_wait)
