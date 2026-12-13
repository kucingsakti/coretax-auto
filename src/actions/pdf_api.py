"""Tax invoice PDFs straight from the CoreTax e-Faktur API, through the browser session.

The list and download endpoints, their request bodies and the record fields are
described in docs/superpowers/specs/2026-12-13-download-pdf-api-design.md.
"""
import re
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

from src.models.enums import TaxType


class PdfMenu(NamedTuple):
    list_path: str  # under /einvoiceportal/api/
    menu_type: str  # EInvoiceMenuType of the download request
    letter_field: str  # record field sent as LetterNumber
    name_field: str  # counterparty name in the file name
    folder: str  # folder under data/pdf
    prefix: str  # file name prefix


PDF_MENUS = {
    TaxType.PAJAK_KELUARAN: PdfMenu(
        "outputinvoice/list", "Outgoing", "TaxInvoiceNumber", "BuyerTaxpayerNameClear",
        "pajak_keluaran", "pk",
    ),
    TaxType.PAJAK_MASUKAN: PdfMenu(
        "inputinvoice/list", "Input", "TaxInvoiceNumber", "SellerTaxpayerName",
        "pajak_masukan", "pm",
    ),
    TaxType.RETUR_PAJAK_KELUARAN: PdfMenu(
        "outputreturn/list", "OutgoingReturn", "ReturnNumber", "BuyerTaxpayerNameClear",
        "retur_pajak_keluaran", "rpk",
    ),
    TaxType.RETUR_PAJAK_MASUKAN: PdfMenu(
        "inputreturn/list", "InputReturn", "ReturnNumber", "SellerTaxpayerName",
        "retur_pajak_masukan", "rpm",
    ),
}

NAME_MAX = 80  # counterparty name characters in a file name, keeps paths short on Windows
NO_DATE_FOLDER = "tanpa-tanggal"
UNKNOWN = "unknown"


def menu_for(tax_type: TaxType) -> PdfMenu:
    """The PDF menu of a tax type; unknown types use Pajak Keluaran, like the old prefix default."""
    return PDF_MENUS.get(tax_type, PDF_MENUS[TaxType.PAJAK_KELUARAN])


def sanitize_part(text: Optional[str]) -> str:
    """One file name component: no characters Windows forbids, single underscores for spaces."""
    if not text:
        return UNKNOWN
    sanitized = re.sub(r'[<>:"/\\|?*]', "_", str(text))
    sanitized = sanitized.replace("\n", " ").replace("\r", "").strip()
    sanitized = re.sub(r"[\s_]+", "_", sanitized).strip("_")
    return sanitized or UNKNOWN


def _parse_date(text: Optional[str]) -> Optional[datetime]:
    """Date part of an API timestamp (YYYY-MM-DD...) or a table cell (dd-mm-yyyy), as written."""
    if not text:
        return None
    text = str(text).strip()
    for value, fmt in ((text[:10], "%Y-%m-%d"), (text[:10], "%d-%m-%Y")):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def date_folder(text: Optional[str]) -> str:
    """YYYY-MM-DD folder for a Tanggal Faktur; the time zone is not converted."""
    parsed = _parse_date(text)
    return parsed.strftime("%Y-%m-%d") if parsed else NO_DATE_FOLDER


def download_body(record: dict, tax_type: TaxType, taxpayer_id: str) -> dict:
    """Request body of DownloadInvoice/download-invoice-document for one list record."""
    menu = menu_for(tax_type)
    updated = record.get("LastUpdatedDate")
    return {
        "EInvoiceRecordIdentifier": record.get("RecordId"),
        "EInvoiceAggregateIdentifier": record.get("AggregateIdentifier"),
        "DocumentAggregateIdentifier": record.get("DocumentFormAggregateIdentifier"),
        "TaxpayerAggregateIdentifier": taxpayer_id,
        "LetterNumber": record.get(menu.letter_field),
        "DocumentDate": updated[:19] if updated else None,
        "EInvoiceMenuType": menu.menu_type,
        "TaxInvoiceStatus": record.get("TaxInvoiceStatus"),
    }


def pdf_target(record: dict, tax_type: TaxType, base_dir: Path) -> Path:
    """Where one record's PDF goes: <base>/<jenis>/<YYYY-MM-DD>/<prefix>-<ref>-<tgl>-<nama>-<nomor>.pdf."""
    menu = menu_for(tax_type)
    parsed = _parse_date(record.get("TaxInvoiceDate"))
    folder = parsed.strftime("%Y-%m-%d") if parsed else NO_DATE_FOLDER
    tanggal = parsed.strftime("%d-%m-%Y") if parsed else UNKNOWN
    is_return = menu.letter_field == "ReturnNumber"
    referensi = sanitize_part(record.get("ReturnNumber") if is_return else record.get("Reference"))
    nama = sanitize_part(record.get(menu.name_field))[:NAME_MAX].rstrip("_") or UNKNOWN
    nomor = sanitize_part(record.get("TaxInvoiceNumber"))
    return Path(base_dir) / menu.folder / folder / f"{menu.prefix}-{referensi}-{tanggal}-{nama}-{nomor}.pdf"
