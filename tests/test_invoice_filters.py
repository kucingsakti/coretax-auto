"""Tests for the invoice list filters (Masa Pajak, Tahun, Tanggal Faktur Pajak).

The DOM these filters drive is described in
docs/superpowers/specs/2026-12-13-filter-masa-tanggal-faktur-design.md.
"""
from datetime import date

import pytest

from src.actions.invoice_filters import InvoiceFilters, decade_steps, months_to_toggle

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
