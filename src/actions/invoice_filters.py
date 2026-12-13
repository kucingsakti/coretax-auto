"""Filters of the CoreTax e-Faktur invoice lists: Masa Pajak, Tahun, Tanggal Faktur Pajak.

The lists (output-tax, input-tax, output-return, input-return under
/e-invoice-portal/id-ID/) and their filter widgets are described in
docs/superpowers/specs/2026-12-13-filter-masa-tanggal-faktur-design.md.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Sequence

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
            tahun = self.tahun or str(datetime.now().year)
            bulan = f"{BULAN.index(self.bulan) + 1:02d}" if self.bulan else "00"
            suffix += f"_{tahun}{bulan}"
        if self.tanggal_dari:
            suffix += f"_{self.tanggal_dari:%Y%m%d}-{self.tanggal_sampai:%Y%m%d}"
        return suffix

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
