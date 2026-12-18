"""Filters of the CoreTax e-Faktur invoice lists: Masa Pajak, Tahun, Tanggal Faktur Pajak.

The lists (output-tax, input-tax, output-return, input-return under
/e-invoice-portal/id-ID/) and the filter panel of the CoreTax UI of 2026-12-18
are described in docs/superpowers/specs/2026-12-18-coretax-ui-baru-design.md.
"""
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional, Sequence

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.keys import Keys

from src.actions.list_capture import CAPTURE_SCRIPT, CAPTURED_SCRIPT, SET_DROP_SCRIPT
from src.utils.logger import log

BULAN = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)
SEMUA = "Semua"

DATE_FORMAT = "%d-%m-%Y"
PANEL_DATE_FORMAT = "%d/%m/%Y"  # how the filter panel shows and takes a date
API_DATE_FORMAT = "%Y/%m/%d"  # a date in the list request

# PropertyNames of the filters in CoreTax's list request
PERIOD_PROPERTY = "TaxInvoicePeriod"  # "TD.007" + month, e.g. TD.00712 for Desember
YEAR_PROPERTY = "TaxInvoiceYear"
DATE_PROPERTY = "TaxInvoiceDate"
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

    def is_one_day(self) -> bool:
        return bool(self.tanggal_dari) and self.tanggal_dari == self.tanggal_sampai

    def expected_date_text(self) -> str:
        """What the filter panel's Tanggal Faktur input shows once the range is set.

        The calendar refuses a range from a day to the same day; one picked day
        filters that day (checked live 2026-12-18), and the input shows only it.
        """
        if not self.tanggal_dari:
            return ""
        if self.is_one_day():
            return self.tanggal_dari.strftime(PANEL_DATE_FORMAT)
        return (
            f"{self.tanggal_dari.strftime(PANEL_DATE_FORMAT)} - "
            f"{self.tanggal_sampai.strftime(PANEL_DATE_FORMAT)}"
        )

    def request_filters(self) -> dict:
        """The value each managed filter must have in the list request; None for "Semua"."""
        return {
            PERIOD_PROPERTY: f"TD.007{BULAN.index(self.bulan) + 1:02d}" if self.bulan else None,
            YEAR_PROPERTY: self.tahun,
            DATE_PROPERTY: [
                self.tanggal_dari.strftime(API_DATE_FORMAT),
                None if self.is_one_day() else self.tanggal_sampai.strftime(API_DATE_FORMAT),
            ] if self.tanggal_dari else None,
        }

    def dropped_properties(self) -> list:
        """Filters set to "Semua": CoreTax's defaults for them are removed from the request."""
        return [prop for prop, value in self.request_filters().items() if value is None]

    def request_mismatch(self, sent_filters: Optional[Sequence[dict]]) -> Optional[str]:
        """Which managed filters of a sent list request differ from these; None when all match.

        Pajak Masukan sends Masa Pajak as a one-item list ("contains"), Pajak
        Keluaran as a value ("equals"); both are accepted.
        """
        sent = {f.get("PropertyName"): f.get("Value") for f in sent_filters or []}
        problems = []
        for prop, wanted in self.request_filters().items():
            value = sent.get(prop)
            if prop != DATE_PROPERTY and isinstance(value, list) and len(value) == 1:
                value = value[0]
            if prop != DATE_PROPERTY and value is not None and not isinstance(value, list):
                value = str(value)
            if value != wanted:
                shown = SEMUA if value is None else value
                problems.append(f"{prop} {shown} (diminta {SEMUA if wanted is None else wanted})")
        return "; ".join(problems) or None


def months_to_toggle(selected: Sequence[str], bulan: Optional[str]) -> list:
    """Multiselect items to click so that exactly [bulan] (or nothing) stays selected."""
    toggles = [month for month in selected if month != bulan]
    if bulan and bulan not in selected:
        toggles.append(bulan)
    return toggles


# --- Applying the filters on a CoreTax invoice list --------------------------
# Since 2026-12-18 the filters live in a panel (nui-grid-filter-panel, appended
# to <body>) opened by the list's "Filter" button. Its fields are found by their
# label; "Terapkan Filter" closes the panel and sends the list request. Every
# interaction is a small script run through driver.execute_script, except the
# date: PrimeNG's calendar only parses text typed with real key events.

STEP_DELAY = 0.3  # seconds between UI steps, for PrimeNG to render
STEP_TIMEOUT = 3.0  # seconds to wait for an overlay element to appear or close
VERIFY_TIMEOUT = 5.0  # seconds to wait for the panel and the values it shows
REQUEST_TIMEOUT = 20.0  # seconds to wait for the list request after applying

PERIOD_LABEL = "Masa Pajak"
YEAR_LABEL = "Tahun"
# The invoice lists say "Tanggal Faktur Pajak", the return lists "Tanggal Faktur"
# (next to "Tanggal Retur"); both filter TaxInvoiceDate.
DATE_LABELS = ("Tanggal Faktur Pajak", "Tanggal Faktur")

_TEXT_JS = "var text = function (el) { return el ? el.textContent.replace(/\\s+/g, ' ').trim() : ''; };"

# field(labels) is the panel's .np-fld whose label is one of labels (in that order), or null
_FIELD_JS = _TEXT_JS + """
    var field = function (labels) {
        var fields = document.querySelectorAll('nui-grid-filter-panel .np-fld');
        for (var l = 0; l < labels.length; l++) {
            for (var i = 0; i < fields.length; i++) {
                if (text(fields[i].querySelector('label')) === labels[l]) { return fields[i]; }
            }
        }
        return null;
    };
    var PERIOD = %s, YEAR = %s, DATE = %s;
""" % (json.dumps([PERIOD_LABEL]), json.dumps([YEAR_LABEL]), json.dumps(list(DATE_LABELS)))

# A hidden page (minimized or, without the launch flags, covered window) renders
# no frames: PrimeNG overlays stay "ng-animating" and never open or close.
PAGE_VISIBLE_SCRIPT = "return document.visibilityState === 'visible';"

# True once the panel is open (the Filter button is clicked when it is not); false
# while the list has no Filter button.
OPEN_FILTER_PANEL_SCRIPT = """
    if (document.querySelector('nui-grid-filter-panel .np')) { return true; }
    var button = document.querySelector('button.ng-btn[title="Filter"]');
    if (!button) { return false; }
    button.click();
    return true;
"""

# {masa_kind, selected_months, year, date_text}, or null while the panel is closed.
# masa_kind is null without a Masa Pajak field; year and date_text are null without
# their field. The months come from the widget's label, e.g. "November, Desember";
# the placeholder "Pilih…" gives [].
READ_PANEL_SCRIPT = _FIELD_JS + """
    var months = %s;
    if (!document.querySelector('nui-grid-filter-panel .np-fld')) { return null; }
    var period = field(PERIOD), kind = null, label = '';
    if (period) {
        if (period.querySelector('p-multiselect')) { kind = 'multiselect'; }
        else if (period.querySelector('p-dropdown')) { kind = 'dropdown'; }
        label = text(period.querySelector('.p-dropdown-label, .p-multiselect-label'));
    }
    var year = field(YEAR), date = field(DATE);
    var yearInput = year && year.querySelector('input.p-inputtext');
    var dateInput = date && date.querySelector('p-calendar input');
    return {
        masa_kind: kind,
        selected_months: label.split(',').map(function (s) { return s.trim(); })
            .filter(function (s) { return months.indexOf(s) !== -1; }),
        year: yearInput ? yearInput.value : null,
        date_text: dateInput ? dateInput.value : null
    };
""" % json.dumps(list(BULAN))

OPEN_MASA_SCRIPT = _FIELD_JS + """
    var period = field(PERIOD);
    var el = period && period.querySelector('.p-dropdown, .p-multiselect');
    if (el) { el.click(); }
"""

# The dropdown's clear icon shows only while a month is selected
CLEAR_MASA_SCRIPT = _FIELD_JS + """
    var period = field(PERIOD);
    var icon = period && period.querySelector('.p-dropdown-clear-icon');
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
SET_YEAR_SCRIPT = _FIELD_JS + """
    var year = field(YEAR);
    var input = year && year.querySelector('input.p-inputtext');
    if (!input) { return false; }
    input.value = arguments[0];
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
"""

# The Tanggal Faktur input element, or null
DATE_INPUT_SCRIPT = _FIELD_JS + """
    var date = field(DATE);
    return date ? date.querySelector('p-calendar input') : null;
"""

DATEPICKER_CLOSED_SCRIPT = "return !document.querySelector('.p-datepicker');"

# arguments: day, month index 0-11, year. Clicks the day when the picker shows that
# month (its header is in English: "December" "2026"); other months' days carry
# p-datepicker-other-month. Returns false otherwise.
PICK_DAY_SCRIPT = _TEXT_JS + """
    var months = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
                  'August', 'September', 'October', 'November', 'December'];
    var picker = document.querySelector('.p-datepicker');
    if (!picker) { return false; }
    if (text(picker.querySelector('.p-datepicker-month')) !== months[arguments[1]]
            || text(picker.querySelector('.p-datepicker-year')) !== String(arguments[2])) {
        return false;
    }
    var days = picker.querySelectorAll('td:not(.p-datepicker-other-month) > span:not(.p-disabled)');
    for (var i = 0; i < days.length; i++) {
        if (text(days[i]) === String(arguments[0])) { days[i].click(); return true; }
    }
    return false;
"""

APPLY_FILTER_PANEL_SCRIPT = """
    var button = document.querySelector('nui-grid-filter-panel .np__apply');
    if (!button) { return false; }
    button.click();
    return true;
"""

# The list's "Muat ulang" button (before 2026-12-18: button[icon="pi pi-refresh"])
REFRESH_SCRIPT = """
    var button = document.querySelector('button[title="Muat ulang"]')
        || document.querySelector('button[icon="pi pi-refresh"]');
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
            _step(driver, CLEAR_MASA_SCRIPT)
            return
        _step(driver, OPEN_MASA_SCRIPT)
        if not _wait_for(driver, PICK_DROPDOWN_ITEM_SCRIPT, bool, STEP_TIMEOUT, bulan):
            raise InvoiceFilterError(f"Bulan '{bulan}' tidak ada di pilihan Masa Pajak")
        time.sleep(STEP_DELAY)
        return

    _step(driver, OPEN_MASA_SCRIPT)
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


def _set_date_range(driver, filters: InvoiceFilters) -> None:
    """Type the range into the Tanggal Faktur input (empty for "Semua"), then close the picker.

    One day is picked in the calendar: a typed range to the next day shows its
    month, and a click on a day of a picked range starts a new one with only it.
    """
    field = driver.execute_script(DATE_INPUT_SCRIPT)
    if field is None:
        raise InvoiceFilterError("Filter Tanggal Faktur tidak ditemukan di panel Filter")
    field.send_keys(Keys.CONTROL, "a")
    field.send_keys(Keys.DELETE)
    day = filters.tanggal_dari
    if filters.is_one_day():
        field.send_keys(
            f"{day.strftime(PANEL_DATE_FORMAT)} - "
            f"{(day + timedelta(days=1)).strftime(PANEL_DATE_FORMAT)}"
        )
        time.sleep(STEP_DELAY)
        if not _wait_for(driver, PICK_DAY_SCRIPT, bool, STEP_TIMEOUT, day.day, day.month - 1, day.year):
            raise InvoiceFilterError(f"Gagal memilih tanggal {day.strftime(DATE_FORMAT)} di kalender")
    elif day:
        field.send_keys(filters.expected_date_text())
    time.sleep(STEP_DELAY)
    field.send_keys(Keys.ESCAPE)
    if not _wait_for(driver, DATEPICKER_CLOSED_SCRIPT, bool, STEP_TIMEOUT):
        raise InvoiceFilterError("Kalender Tanggal Faktur tidak tertutup")


def _panel_matches(state, filters: InvoiceFilters) -> bool:
    return bool(state) and (
        state["selected_months"] == ([filters.bulan] if filters.bulan else [])
        and state["year"] == (filters.tahun or "")
        and state["date_text"] == filters.expected_date_text()
    )


def apply_invoice_filters(driver, filters: InvoiceFilters, refresh_wait: float = 5.0) -> None:
    """Set Masa Pajak, Tahun and Tanggal Faktur Pajak on the open invoice list and load it.

    Every filter is set, so "Semua" (None) clears what an earlier run left in the
    panel, and CoreTax's defaults for the "Semua" filters are dropped from the list
    request. Raises InvoiceFilterError when a filter cannot be set, the panel does
    not show the requested values (the list is then not loaded), or the list
    request CoreTax sent does not carry them. Browser errors are raised as
    InvoiceFilterError too, so callers can show the reason.
    """
    try:
        _apply_invoice_filters(driver, filters, refresh_wait)
    except WebDriverException as e:
        raise InvoiceFilterError(f"Browser error: {str(e).strip()}") from e


def _apply_invoice_filters(driver, filters: InvoiceFilters, refresh_wait: float) -> None:
    _ensure_page_visible(driver)
    if not _wait_for(driver, OPEN_FILTER_PANEL_SCRIPT, bool, VERIFY_TIMEOUT):
        raise InvoiceFilterError("Tombol Filter tidak ditemukan di halaman")
    state = _wait_for(driver, READ_PANEL_SCRIPT, bool, VERIFY_TIMEOUT)
    if not state:
        raise InvoiceFilterError("Panel Filter tidak terbuka")
    if not state["masa_kind"]:
        raise InvoiceFilterError("Filter Masa Pajak tidak ditemukan di panel Filter")
    if state["year"] is None:
        raise InvoiceFilterError("Filter Tahun tidak ditemukan di panel Filter")
    if state["date_text"] is None:
        raise InvoiceFilterError("Filter Tanggal Faktur tidak ditemukan di panel Filter")

    log.info(f"Menerapkan filter: {filters.describe()}")
    _apply_period(driver, state["masa_kind"], filters.bulan)
    _step(driver, SET_YEAR_SCRIPT, filters.tahun or "")
    _set_date_range(driver, filters)

    state = _wait_for(
        driver, READ_PANEL_SCRIPT, lambda s: _panel_matches(s, filters), VERIFY_TIMEOUT
    )
    if not _panel_matches(state, filters):
        state = state or {}
        raise InvoiceFilterError(
            f"Filter tidak sesuai di CoreTax: masa {state.get('selected_months')}, "
            f"tahun '{state.get('year')}', tanggal '{state.get('date_text')}'"
        )

    log.info("Filter diisi, memuat daftar faktur...")
    driver.execute_script(CAPTURE_SCRIPT)
    driver.execute_script(SET_DROP_SCRIPT, filters.dropped_properties())
    if not driver.execute_script(APPLY_FILTER_PANEL_SCRIPT):
        raise InvoiceFilterError("Tombol Terapkan Filter tidak ditemukan")
    captured = _wait_for(driver, CAPTURED_SCRIPT, bool, REQUEST_TIMEOUT)
    if not captured:
        log.info("Daftar belum dimuat setelah filter, menekan Muat ulang...")
        driver.execute_script(REFRESH_SCRIPT)
        captured = _wait_for(driver, CAPTURED_SCRIPT, bool, REQUEST_TIMEOUT)
    if not captured:
        raise InvoiceFilterError("CoreTax tidak memuat daftar faktur setelah filter diterapkan")
    mismatch = filters.request_mismatch((captured.get("body") or {}).get("Filters"))
    if mismatch:
        raise InvoiceFilterError(f"Filter tidak sesuai di CoreTax: {mismatch}")
    time.sleep(refresh_wait)
