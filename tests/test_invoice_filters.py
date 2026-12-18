"""Tests for the invoice list filters (Masa Pajak, Tahun, Tanggal Faktur Pajak).

The filter panel these filters drive (CoreTax UI of 2026-12-18) is described in
docs/superpowers/specs/2026-12-18-coretax-ui-baru-design.md.
"""
from datetime import date

from unittest.mock import MagicMock

import pytest

from selenium.webdriver.common.keys import Keys

import src.actions.invoice_filters as mod
import src.actions.list_capture as cap
from src.actions.invoice_filters import (
    BULAN,
    InvoiceFilterError,
    InvoiceFilters,
    apply_invoice_filters,
    months_to_toggle,
)

F = InvoiceFilters.from_inputs


def test_from_inputs_semua_and_blank_are_none():
    assert F("Semua", "Semua", "", "  ") == InvoiceFilters()


def test_from_inputs_period_and_range():
    assert F("Desember", "2026", "10-12-2026", "11-12-2026") == InvoiceFilters(
        "Desember", "2026", date(2026, 12, 10), date(2026, 12, 11)
    )


def test_from_inputs_only_dari_is_one_day():
    f = F("Semua", "Semua", "10-12-2026", "")
    assert (f.tanggal_dari, f.tanggal_sampai) == (date(2026, 12, 10), date(2026, 12, 10))


def test_from_inputs_only_sampai_is_one_day():
    f = F("Semua", "Semua", "", "11-12-2026")
    assert (f.tanggal_dari, f.tanggal_sampai) == (date(2026, 12, 11), date(2026, 12, 11))


def test_from_inputs_normalizes_month_case():
    assert F("januari", "2026", "", "").bulan == "Januari"


@pytest.mark.parametrize(
    "text,msg",
    [
        ("2026-12-10", "Format tanggal '2026-12-10' salah, gunakan dd-mm-yyyy"),
        ("31-02-2026", "Tanggal '31-02-2026' tidak valid"),
    ],
)
def test_from_inputs_rejects_bad_dates(text, msg):
    with pytest.raises(ValueError, match=msg):
        F("Semua", "Semua", text, "")


def test_from_inputs_rejects_reversed_range():
    with pytest.raises(ValueError, match="Tanggal Dari tidak boleh setelah tanggal Sampai"):
        F("Semua", "Semua", "12-12-2026", "11-12-2026")


def test_from_inputs_rejects_bad_year():
    with pytest.raises(ValueError, match="Tahun '26' tidak valid"):
        F("Semua", "26", "", "")


def test_from_inputs_rejects_unknown_month():
    with pytest.raises(ValueError, match="Bulan 'Desmber' tidak dikenal"):
        F("Desmber", "2026", "", "")


def test_describe():
    assert (
        InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11)).describe()
        == "Masa Pajak: Semua 2026 | Tanggal Faktur: 10-12-2026 s.d. 11-12-2026"
    )
    assert InvoiceFilters().describe() == "Masa Pajak: Semua Semua | Tanggal Faktur: Semua"


def test_filename_suffix():
    assert InvoiceFilters("Desember", "2026").filename_suffix() == "_202612"
    assert InvoiceFilters(None, "2026").filename_suffix() == "_202600"
    assert (
        InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).filename_suffix()
        == "_20261210-20261211"
    )
    assert InvoiceFilters().filename_suffix() == ""


def test_filename_suffix_month_of_every_year():
    assert InvoiceFilters("Januari", None).filename_suffix() == "_semua01"


def test_masa_warning_when_period_misses_date_range():
    warning = InvoiceFilters("Januari", "2026", date(2026, 12, 10), date(2026, 12, 11)).masa_warning()
    assert "Januari 2026" in warning
    assert InvoiceFilters(None, "2025", date(2026, 12, 10), date(2026, 12, 11)).masa_warning()


def test_no_masa_warning_when_period_overlaps_or_is_absent():
    assert InvoiceFilters("Desember", "2026", date(2026, 12, 10), date(2026, 12, 11)).masa_warning() is None
    assert InvoiceFilters("Januari", None, date(2025, 12, 30), date(2026, 1, 2)).masa_warning() is None
    assert InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11)).masa_warning() is None
    assert InvoiceFilters("Januari", "2026").masa_warning() is None
    assert InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).masa_warning() is None


def test_expected_date_text_is_what_the_panel_shows():
    assert (
        InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).expected_date_text()
        == "10/12/2026 - 11/12/2026"
    )
    assert InvoiceFilters().expected_date_text() == ""


def test_one_day_is_a_single_date():
    """The calendar refuses an equal-date range; one picked day filters that day (live 2026-12-18)."""
    one_day = InvoiceFilters(None, None, date(2026, 12, 3), date(2026, 12, 3))
    assert one_day.expected_date_text() == "03/12/2026"
    assert one_day.request_filters()["TaxInvoiceDate"] == ["2026/12/03", None]


def test_request_filters():
    f = InvoiceFilters("Januari", "2026", date(2026, 11, 25), date(2026, 12, 5))
    assert f.request_filters() == {
        "TaxInvoicePeriod": "TD.00701",
        "TaxInvoiceYear": "2026",
        "TaxInvoiceDate": ["2026/11/25", "2026/12/05"],
    }
    assert InvoiceFilters().request_filters() == {
        "TaxInvoicePeriod": None, "TaxInvoiceYear": None, "TaxInvoiceDate": None,
    }


def test_dropped_properties_are_the_semua_filters():
    assert InvoiceFilters(None, "2026").dropped_properties() == ["TaxInvoicePeriod", "TaxInvoiceDate"]
    assert InvoiceFilters("Desember", "2026", date(2026, 12, 1), date(2026, 12, 1)).dropped_properties() == []


def flt(prop, value, mode="equals"):
    return {"PropertyName": prop, "MatchMode": mode, "Value": value}


def test_request_mismatch_accepts_dropdown_and_multiselect_shapes():
    f = InvoiceFilters("November", "2026")
    assert f.request_mismatch([flt("TaxInvoicePeriod", "TD.00711"), flt("TaxInvoiceYear", "2026")]) is None
    assert f.request_mismatch(
        [flt("TaxInvoicePeriod", ["TD.00711"], "contains"), flt("TaxInvoiceYear", "2026"),
         flt("TaxInvoiceStatus", ["CREATED"], "contains")]
    ) is None


def test_request_mismatch_names_default_and_missing_filters():
    f = InvoiceFilters(None, "2025")
    message = f.request_mismatch([flt("TaxInvoiceYear", "2025"), flt("TaxInvoicePeriod", "TD.00712")])
    assert message == "TaxInvoicePeriod TD.00712 (diminta Semua)"
    message = InvoiceFilters("Mei", "2025").request_mismatch([flt("TaxInvoiceYear", "2025")])
    assert message == "TaxInvoicePeriod Semua (diminta TD.00705)"


def test_months_to_toggle():
    assert months_to_toggle(["November", "Desember"], "Januari") == [
        "November",
        "Desember",
        "Januari",
    ]
    assert months_to_toggle(["November", "Desember"], "Desember") == ["November"]
    assert months_to_toggle(["November"], None) == ["November"]
    assert months_to_toggle([], None) == []


# --- apply_invoice_filters against a fake invoice list page ------------------

DEFAULT_PERIOD = "TD.00712"
DEFAULT_YEAR = "2026"


class FakeDateInput:
    """The Tanggal Faktur Pajak input: a PrimeNG range calendar that parses typed text.

    A typed range also shows the month of its first date in the picker.
    """

    def __init__(self, page):
        self.page = page

    def send_keys(self, *keys):
        page = self.page
        if keys == (Keys.ESCAPE,):
            if not page.stuck_picker:
                page.picker_open = False
            return
        page.picker_open = True
        if keys == (Keys.CONTROL, "a"):
            page.date_selected = True
        elif keys == (Keys.DELETE,):
            if page.date_selected:
                page.date_text = ""
            page.date_selected = False
        else:
            page.date_text += "".join(keys)
            page.date_selected = False
            first = page.date_text.split(" - ")[0].split("/")
            page.shown_month = (int(first[2]), int(first[1]))


class FakeFilterPage:
    """One CoreTax invoice list with the filter panel of 2026-12-18.

    Answers driver.execute_script() for the module's script constants the way the
    live page behaves (checked 2026-12-18): the Filter button opens the panel,
    the Masa Pajak multiselect toggles a clicked month, the Tanggal input takes
    typed "dd/mm/yyyy - dd/mm/yyyy", and "Terapkan Filter" closes the panel and
    sends the list request. Like CoreTax, a request gets the default Masa Pajak
    and Tahun for the empty fields when only one of them is set, and all
    defaults when nothing is set; the hook then removes the dropped filters.
    """

    def __init__(self, kind="multiselect", selected=(), year="", date_text="",
                 has_button=True, has_year=True, has_date=True, ignore_year=False,
                 visible=True, stays_hidden=False, stuck_picker=False,
                 apply_sends=True, sends=True, extra_filters=()):
        self.kind = kind
        self.selected = list(selected)
        self.year = year
        self.date_text = date_text
        self.date_selected = False
        self.shown_month = None  # (year, month) of the open picker
        self.has_button = has_button
        self.has_year = has_year
        self.has_date = has_date
        self.ignore_year = ignore_year
        self.visible = visible
        self.stays_hidden = stays_hidden
        self.stuck_picker = stuck_picker
        self.apply_sends = apply_sends
        self.sends = sends
        self.extra_filters = list(extra_filters)
        self.panel_open = False
        self.overlay_open = False
        self.picker_open = False
        self.drop = None
        self.captured = None
        self.applied = False
        self.refreshed = False
        self.date_input = FakeDateInput(self)
        self.driver = MagicMock()
        self.driver.execute_script.side_effect = self.run
        self.driver.maximize_window.side_effect = self.restore_window

    def restore_window(self):
        if not self.stays_hidden:
            self.visible = True

    def run(self, script, *args):
        handlers = {
            mod.PAGE_VISIBLE_SCRIPT: lambda: self.visible,
            mod.OPEN_FILTER_PANEL_SCRIPT: self.open_filter_panel,
            mod.READ_PANEL_SCRIPT: self.read_panel,
            mod.OPEN_MASA_SCRIPT: self.open_masa,
            mod.CLEAR_MASA_SCRIPT: self.clear_masa,
            mod.PICK_DROPDOWN_ITEM_SCRIPT: self.pick_dropdown_item,
            mod.READ_PANEL_MONTHS_SCRIPT: self.read_panel_months,
            mod.CLICK_PANEL_MONTH_SCRIPT: self.click_panel_month,
            mod.CLOSE_PANEL_SCRIPT: self.close_overlay,
            mod.SET_YEAR_SCRIPT: self.set_year,
            mod.DATE_INPUT_SCRIPT: lambda: self.date_input if (self.panel_open and self.has_date) else None,
            mod.DATEPICKER_CLOSED_SCRIPT: lambda: not self.picker_open,
            mod.PICK_DAY_SCRIPT: self.pick_day,
            mod.APPLY_FILTER_PANEL_SCRIPT: self.apply,
            mod.REFRESH_SCRIPT: self.refresh,
            cap.CAPTURE_SCRIPT: self.install_capture,
            cap.SET_DROP_SCRIPT: self.set_drop,
            cap.CAPTURED_SCRIPT: lambda: self.captured,
        }
        if script not in handlers:
            raise AssertionError(f"unexpected script: {script[:80]}")
        return handlers[script](*args)

    # filter panel
    def open_filter_panel(self):
        if not self.has_button:
            return False
        self.panel_open = True
        return True

    def read_panel(self):
        if not self.panel_open:
            return None
        return {
            "masa_kind": self.kind,
            "selected_months": sorted(self.selected, key=BULAN.index),
            "year": self.year if self.has_year else None,
            "date_text": self.date_text if self.has_date else None,
        }

    def open_masa(self):
        assert self.visible, "hidden page: PrimeNG overlays never finish animating"
        self.overlay_open = True

    def clear_masa(self):
        assert self.kind == "dropdown"
        self.selected = []

    def pick_dropdown_item(self, bulan):
        assert self.kind == "dropdown" and self.overlay_open
        self.selected = [bulan]
        self.overlay_open = False
        return True

    def read_panel_months(self):
        assert self.kind == "multiselect" and self.overlay_open
        return list(self.selected)

    def click_panel_month(self, month):
        assert self.overlay_open
        if month in self.selected:
            self.selected.remove(month)
        else:
            self.selected.append(month)
        return True

    def close_overlay(self):
        self.overlay_open = False

    def set_year(self, value):
        if not self.ignore_year:
            self.year = value

    def pick_day(self, day, month_index, year):
        """A click on a day of a picked range starts a new one with only that day."""
        if not self.picker_open or self.shown_month != (year, month_index + 1):
            return False
        self.date_text = f"{day:02d}/{month_index + 1:02d}/{year}"
        return True

    # list request
    def install_capture(self):
        self.captured = None

    def set_drop(self, props):
        self.drop = list(props) if props else None

    def request_filters(self):
        filters = []
        if self.date_text:
            start, _, end = self.date_text.partition(" - ")
            to_api = lambda t: "/".join(reversed(t.split("/"))) if t else None
            filters.append(flt("TaxInvoiceDate", [to_api(start), to_api(end)], "between"))
        months = [f"TD.007{BULAN.index(m) + 1:02d}" for m in self.selected]
        if months:
            filters.append(flt("TaxInvoicePeriod", months, "contains") if self.kind == "multiselect"
                           else flt("TaxInvoicePeriod", months[0]))
        if self.year:
            filters.append(flt("TaxInvoiceYear", self.year))
        active = bool(self.date_text or months or self.year)
        if (months and not self.year) or not active:
            filters.append(flt("TaxInvoiceYear", DEFAULT_YEAR))
        if (self.year and not months) or not active:
            filters.append(flt("TaxInvoicePeriod", DEFAULT_PERIOD))
        if not active:
            filters.append(flt("TaxInvoiceStatus", ["CREATED", "APPROVED", "SAVED_INVALID"], "contains"))
        filters += self.extra_filters
        if self.drop:
            filters = [f for f in filters if f["PropertyName"] not in self.drop]
        return filters

    def send_request(self):
        if self.sends:
            self.captured = {"url": "https://x/einvoiceportal/api/outputinvoice/list",
                             "body": {"First": 0, "Filters": self.request_filters()}}

    def apply(self):
        if not self.panel_open:
            return False
        assert not self.picker_open and not self.overlay_open
        self.panel_open = False
        self.applied = True
        if self.apply_sends:
            self.send_request()
        return True

    def refresh(self):
        self.refreshed = True
        self.send_request()
        return True

    def sent(self):
        return {f["PropertyName"]: f["Value"] for f in (self.captured or {}).get("body", {}).get("Filters", [])}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(mod, "VERIFY_TIMEOUT", 0.05)
    monkeypatch.setattr(mod, "REQUEST_TIMEOUT", 0.05)


@pytest.fixture
def page():
    """Pajak Masukan with filters left from an earlier run."""
    return FakeFilterPage(kind="multiselect", selected=["November", "Desember"], year="2026",
                          date_text="01/12/2026 - 05/12/2026")


@pytest.fixture
def page_dropdown():
    """Pajak Keluaran as it opens: the panel is empty, CoreTax sends its defaults."""
    return FakeFilterPage(kind="dropdown")


def test_multiselect_replaces_months_and_sends_them(page):
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    assert page.selected == ["Januari"] and page.year == "2026" and page.date_text == ""
    assert page.applied
    assert page.sent() == {"TaxInvoicePeriod": ["TD.00701"], "TaxInvoiceYear": "2026"}


def test_dropdown_selects_month(page_dropdown):
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters("Maret", "2026"))
    assert page_dropdown.selected == ["Maret"]
    assert page_dropdown.sent() == {"TaxInvoicePeriod": "TD.00703", "TaxInvoiceYear": "2026"}


def test_semua_clears_the_panel_and_drops_the_defaults(page):
    apply_invoice_filters(page.driver, InvoiceFilters())
    assert (page.selected, page.year, page.date_text) == ([], "", "")
    assert page.drop == ["TaxInvoicePeriod", "TaxInvoiceYear", "TaxInvoiceDate"]
    # CoreTax's default status stays: the app never sets Status Faktur
    assert page.sent() == {"TaxInvoiceStatus": ["CREATED", "APPROVED", "SAVED_INVALID"]}


def test_year_only_drops_the_default_month(page_dropdown):
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters(None, "2025"))
    assert page_dropdown.sent() == {"TaxInvoiceYear": "2025"}


def test_month_only_drops_the_default_year(page_dropdown):
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters("Mei", None))
    assert page_dropdown.sent() == {"TaxInvoicePeriod": "TD.00705"}


def test_dropdown_semua_clears_month(page_dropdown):
    page_dropdown.selected = ["Desember"]
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters(None, "2026"))
    assert page_dropdown.selected == []


def test_date_range_is_typed(page):
    apply_invoice_filters(
        page.driver, InvoiceFilters(None, None, date(2025, 11, 25), date(2026, 1, 2))
    )
    assert page.date_text == "25/11/2025 - 02/01/2026"
    assert page.sent() == {"TaxInvoiceDate": ["2025/11/25", "2026/01/02"]}
    assert not page.picker_open


def test_one_day_range_picks_the_day(page_dropdown):
    apply_invoice_filters(
        page_dropdown.driver, InvoiceFilters("Desember", "2026", date(2026, 12, 3), date(2026, 12, 3))
    )
    assert page_dropdown.date_text == "03/12/2026"
    assert page_dropdown.sent()["TaxInvoiceDate"] == ["2026/12/03", None]


def test_one_day_at_the_end_of_a_year(page):
    apply_invoice_filters(page.driver, InvoiceFilters(None, None, date(2026, 12, 31), date(2026, 12, 31)))
    assert page.sent() == {"TaxInvoiceDate": ["2026/12/31", None]}


def test_one_day_that_cannot_be_picked_raises(page):
    page.pick_day = lambda *a: False
    with pytest.raises(InvoiceFilterError, match="Gagal memilih tanggal 03-12-2026"):
        apply_invoice_filters(page.driver, InvoiceFilters(None, None, date(2026, 12, 3), date(2026, 12, 3)))
    assert not page.applied


def test_panel_mismatch_raises_before_applying(page):
    page.ignore_year = True
    with pytest.raises(InvoiceFilterError, match="Filter tidak sesuai di CoreTax"):
        apply_invoice_filters(page.driver, InvoiceFilters(None, "2025"))
    assert not page.applied


def test_request_mismatch_raises(page_dropdown):
    page_dropdown.extra_filters = [flt("TaxInvoicePeriod", "TD.00712")]
    with pytest.raises(InvoiceFilterError, match="TaxInvoicePeriod TD.00712 \\(diminta TD.00705\\)"):
        apply_invoice_filters(page_dropdown.driver, InvoiceFilters("Mei", "2026"))


def test_refresh_when_apply_sends_nothing(page):
    page.apply_sends = False
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    assert page.refreshed
    assert page.sent()["TaxInvoiceYear"] == "2026"


def test_no_list_request_raises(page):
    page.sends = False
    with pytest.raises(InvoiceFilterError, match="tidak memuat daftar"):
        apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))


def test_missing_filter_button_raises(page):
    page.has_button = False
    with pytest.raises(InvoiceFilterError, match="Tombol Filter tidak ditemukan"):
        apply_invoice_filters(page.driver, InvoiceFilters())


def test_missing_period_filter_raises(page):
    page.kind = None
    with pytest.raises(InvoiceFilterError, match="Filter Masa Pajak tidak ditemukan"):
        apply_invoice_filters(page.driver, InvoiceFilters())


def test_missing_date_filter_raises(page):
    page.has_date = False
    with pytest.raises(InvoiceFilterError, match="Filter Tanggal Faktur tidak ditemukan"):
        apply_invoice_filters(page.driver, InvoiceFilters())


def test_hidden_window_is_restored_before_filtering(page):
    page.visible = False
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    page.driver.minimize_window.assert_called_once()
    assert page.selected == ["Januari"] and page.applied


def test_window_that_stays_hidden_raises(page):
    page.visible, page.stays_hidden = False, True
    with pytest.raises(InvoiceFilterError, match="Jendela Chrome"):
        apply_invoice_filters(page.driver, InvoiceFilters())
    assert not page.applied


def test_date_picker_that_stays_open_raises(page):
    page.stuck_picker = True
    with pytest.raises(InvoiceFilterError, match="Kalender Tanggal Faktur"):
        apply_invoice_filters(
            page.driver, InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11))
        )
    assert not page.applied


def test_browser_error_becomes_filter_error(page):
    from selenium.common.exceptions import WebDriverException

    page.driver.execute_script.side_effect = WebDriverException("chrome not reachable")
    with pytest.raises(InvoiceFilterError, match="chrome not reachable"):
        apply_invoice_filters(page.driver, InvoiceFilters())


def test_refresh_uses_the_new_reload_button():
    assert 'button[title="Muat ulang"]' in mod.REFRESH_SCRIPT
