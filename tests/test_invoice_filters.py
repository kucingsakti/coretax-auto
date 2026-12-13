"""Tests for the invoice list filters (Masa Pajak, Tahun, Tanggal Faktur Pajak).

The DOM these filters drive is described in
docs/superpowers/specs/2026-12-13-filter-masa-tanggal-faktur-design.md.
"""
from datetime import date

from unittest.mock import MagicMock

import pytest

import src.actions.invoice_filters as mod
from src.actions.invoice_filters import (
    BULAN,
    InvoiceFilterError,
    InvoiceFilters,
    apply_invoice_filters,
    decade_steps,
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


def test_expected_date_text():
    assert (
        InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).expected_date_text()
        == "10-12-2026 - 11-12-2026"
    )
    assert InvoiceFilters().expected_date_text() == ""


def test_months_to_toggle():
    assert months_to_toggle(["November", "Desember"], "Januari") == [
        "November",
        "Desember",
        "Januari",
    ]
    assert months_to_toggle(["November", "Desember"], "Desember") == ["November"]
    assert months_to_toggle(["November"], None) == ["November"]
    assert months_to_toggle([], None) == []


def test_decade_steps():
    shown = list(range(2020, 2030))
    assert decade_steps(shown, 2025) == 0
    assert decade_steps(shown, 2030) == 1
    assert decade_steps(shown, 2009) == -2


# --- apply_invoice_filters against a fake invoice list page ------------------


class FakeFilterPage:
    """One CoreTax invoice list: the Masa Pajak widget, Tahun input and date range picker.

    Answers driver.execute_script() for the module's script constants the way the
    live page behaves (checked 2026-12-13): the multiselect toggles a clicked month,
    the date picker's year view shows one decade, and a third day click starts a new
    range. The page is visible unless the test hides it; restoring the window
    (minimize then maximize) shows it again unless stays_hidden. The date picker
    closes on an outside mousedown unless stuck_picker.
    """

    def __init__(self, kind="multiselect", selected=(), year="", picks=(),
                 cursor_decade=2020, ignore_year=False, visible=True,
                 stays_hidden=False, stuck_picker=False):
        self.kind = kind
        self.selected = list(selected)
        self.year = year
        self.picks = list(picks)
        self.cursor_decade = cursor_decade
        self.ignore_year = ignore_year
        self.panel_open = False
        self.picker_open = False
        self.view = None
        self.cursor = None  # (year, month) shown in the day view
        self.visible = visible
        self.stays_hidden = stays_hidden
        self.stuck_picker = stuck_picker
        self.refreshed = False
        self.driver = MagicMock()
        self.driver.execute_script.side_effect = self.run
        self.driver.maximize_window.side_effect = self.restore_window

    def restore_window(self):
        if not self.stays_hidden:
            self.visible = True

    def years(self):
        return list(range(self.cursor_decade, self.cursor_decade + 10))

    def date_text(self):
        return " - ".join(d.strftime("%d-%m-%Y") for d in self.picks)

    def run(self, script, *args):
        handlers = {
            mod.PAGE_VISIBLE_SCRIPT: lambda: self.visible,
            mod.READ_STATE_SCRIPT: self.read_state,
            mod.OPEN_PERIOD_SCRIPT: self.open_period,
            mod.CLEAR_DROPDOWN_SCRIPT: self.clear_dropdown,
            mod.PICK_DROPDOWN_ITEM_SCRIPT: self.pick_dropdown_item,
            mod.READ_PANEL_MONTHS_SCRIPT: self.read_panel_months,
            mod.CLICK_PANEL_MONTH_SCRIPT: self.click_panel_month,
            mod.CLOSE_PANEL_SCRIPT: self.close_panel,
            mod.SET_YEAR_SCRIPT: self.set_year,
            mod.OPEN_DATEPICKER_SCRIPT: self.open_datepicker,
            mod.CLEAR_DATE_SCRIPT: self.clear_date,
            mod.SHOW_YEAR_VIEW_SCRIPT: self.show_year_view,
            mod.DECADE_NAV_SCRIPT: self.decade_nav,
            mod.PICK_YEAR_SCRIPT: self.pick_year,
            mod.PICK_MONTH_SCRIPT: self.pick_month,
            mod.PICK_DAY_SCRIPT: self.pick_day,
            mod.CLOSE_DATEPICKER_SCRIPT: self.close_datepicker,
            mod.REFRESH_SCRIPT: self.refresh,
        }
        if script not in handlers:
            raise AssertionError(f"unexpected script: {script[:80]}")
        return handlers[script](*args)

    def read_state(self):
        return {
            "period_kind": self.kind,
            "selected_months": sorted(self.selected, key=BULAN.index),
            "year": self.year,
            "date_text": self.date_text(),
        }

    def open_period(self):
        assert self.visible, "hidden page: PrimeNG overlays never finish animating"
        self.panel_open = True

    def clear_dropdown(self):
        assert self.kind == "dropdown"
        self.selected = []

    def pick_dropdown_item(self, bulan):
        assert self.kind == "dropdown" and self.panel_open
        self.selected = [bulan]
        self.panel_open = False
        return True

    def read_panel_months(self):
        assert self.kind == "multiselect" and self.panel_open
        return list(self.selected)

    def click_panel_month(self, month):
        assert self.panel_open
        if month in self.selected:
            self.selected.remove(month)
        else:
            self.selected.append(month)
        return True

    def close_panel(self):
        self.panel_open = False

    def set_year(self, value):
        if not self.ignore_year:
            self.year = value

    def open_datepicker(self):
        if not self.picker_open:
            self.picker_open = True
            self.view = "day"

    def clear_date(self):
        assert self.picker_open
        self.picks = []

    def show_year_view(self):
        assert self.picker_open
        self.view = "year"
        return self.years()

    def decade_nav(self, step):
        assert self.view == "year"
        self.cursor_decade += 10 * step
        return self.years()

    def pick_year(self, year):
        if self.view != "year" or year not in self.years():
            return False
        self.cursor = (year, None)
        self.view = "month"
        return True

    def pick_month(self, index):
        if self.view != "month":
            return False
        self.cursor = (self.cursor[0], index + 1)
        self.view = "day"
        return True

    def pick_day(self, day):
        if self.view != "day" or self.cursor is None:
            return False
        picked = date(self.cursor[0], self.cursor[1], day)
        self.picks = [picked] if len(self.picks) != 1 else self.picks + [picked]
        return True

    def close_datepicker(self):
        if not self.stuck_picker:
            self.picker_open = False
            self.view = None
        return not self.picker_open

    def refresh(self):
        assert not self.picker_open, "CoreTax applies the date range when the picker closes"
        self.refreshed = True
        return True


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(mod, "VERIFY_TIMEOUT", 0.05)


@pytest.fixture
def page():
    """Pajak Masukan as it opens: Masa Pajak November and Desember, Tahun 2026."""
    return FakeFilterPage(
        kind="multiselect",
        selected=["November", "Desember"],
        year="2026",
        picks=[date(2026, 12, 1), date(2026, 12, 5)],
    )


@pytest.fixture
def page_dropdown():
    """Pajak Keluaran as it opens: Masa Pajak Desember, Tahun 2026."""
    return FakeFilterPage(kind="dropdown", selected=["Desember"], year="2026")


def test_multiselect_replaces_default_months(page):
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    assert page.selected == ["Januari"] and page.year == "2026" and page.refreshed


def test_dropdown_selects_month(page_dropdown):
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters("Maret", "2026"))
    assert page_dropdown.selected == ["Maret"]


def test_semua_clears_period_year_and_date(page):
    apply_invoice_filters(page.driver, InvoiceFilters())
    assert (page.selected, page.year, page.picks, page.refreshed) == ([], "", [], True)


def test_dropdown_semua_clears_month(page_dropdown):
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters())
    assert page_dropdown.selected == []


def test_date_range_picks_start_then_end(page):
    apply_invoice_filters(
        page.driver, InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11))
    )
    assert page.picks == [date(2026, 12, 10), date(2026, 12, 11)]


def test_date_range_across_decade(page):
    apply_invoice_filters(
        page.driver, InvoiceFilters(None, None, date(2029, 12, 28), date(2030, 1, 2))
    )
    assert page.picks == [date(2029, 12, 28), date(2030, 1, 2)]


def test_verification_mismatch_raises(page):
    page.ignore_year = True
    with pytest.raises(InvoiceFilterError, match="Filter tidak sesuai di CoreTax"):
        apply_invoice_filters(page.driver, InvoiceFilters(None, "2025"))
    assert not page.refreshed


def test_missing_period_filter_raises(page):
    page.kind = None
    with pytest.raises(InvoiceFilterError, match="Filter Masa Pajak tidak ditemukan"):
        apply_invoice_filters(page.driver, InvoiceFilters())


def test_hidden_window_is_restored_before_filtering(page):
    page.visible = False
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    page.driver.minimize_window.assert_called_once()
    assert page.selected == ["Januari"] and page.refreshed


def test_window_that_stays_hidden_raises(page):
    page.visible, page.stays_hidden = False, True
    with pytest.raises(InvoiceFilterError, match="Jendela Chrome"):
        apply_invoice_filters(page.driver, InvoiceFilters())
    assert not page.refreshed


def test_date_picker_that_stays_open_raises(page):
    page.stuck_picker = True
    with pytest.raises(InvoiceFilterError, match="Kalender Tanggal Faktur"):
        apply_invoice_filters(
            page.driver, InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11))
        )
    assert not page.refreshed


def test_browser_error_becomes_filter_error(page):
    from selenium.common.exceptions import WebDriverException

    page.driver.execute_script.side_effect = WebDriverException("chrome not reachable")
    with pytest.raises(InvoiceFilterError, match="chrome not reachable"):
        apply_invoice_filters(page.driver, InvoiceFilters())
