"""A CoreTax <menu>/view payload as one `Faktur` row and its `Barang` rows.

Columns and their sources: docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md
(Sasaran 4). Rows are dicts keyed by the column keys; the XLSX writer uses the headers.
"""
from datetime import date, datetime
from typing import Optional

from src.models.enums import TaxType

FAKTUR_COLUMNS = [
    ("nomor_faktur", "Nomor Faktur"),
    ("tanggal_faktur", "Tanggal Faktur"),
    ("masa", "Masa"),
    ("tahun", "Tahun"),
    ("status", "Status"),
    ("jenis_faktur", "Jenis Faktur"),
    ("kode_transaksi", "Kode Transaksi"),
    ("referensi", "Referensi"),
    ("npwp_penjual", "NPWP Penjual"),
    ("nama_penjual", "Nama Penjual"),
    ("alamat_penjual", "Alamat Penjual"),
    ("npwp_pembeli", "NPWP Pembeli"),
    ("nama_pembeli", "Nama Pembeli"),
    ("alamat_pembeli", "Alamat Pembeli"),
    ("keterangan_tambahan", "Keterangan Tambahan"),
    ("cap_fasilitas", "Cap Fasilitas"),
    ("jumlah_baris", "Jumlah Baris"),
    ("total_harga", "Total Harga"),
    ("total_diskon", "Total Diskon"),
    ("total_dpp", "DPP"),
    ("total_dpp_nilai_lain", "DPP Nilai Lain"),
    ("total_ppn", "PPN"),
    ("total_ppnbm", "PPnBM"),
]

RETUR_FAKTUR_COLUMNS = [
    ("nomor_retur", "Nomor Retur"),
    ("tanggal_retur", "Tanggal Retur"),
    ("masa_pelaporan", "Masa Pelaporan"),
    ("nomor_faktur", "Nomor Faktur"),
    ("tanggal_faktur", "Tanggal Faktur"),
    ("masa_faktur", "Masa Faktur"),
    ("tahun_faktur", "Tahun Faktur"),
    ("status", "Status"),
    ("kode_transaksi", "Kode Transaksi"),
    ("dapat_dikreditkan", "Dapat Dikreditkan"),
    ("npwp_penjual", "NPWP Penjual"),
    ("nama_penjual", "Nama Penjual"),
    ("npwp_pembeli", "NPWP Pembeli"),
    ("nama_pembeli", "Nama Pembeli"),
    ("alamat_pembeli", "Alamat Pembeli"),
    ("jumlah_baris", "Jumlah Baris"),
    ("total_dpp_retur", "DPP Retur"),
    ("total_dpp_nilai_lain_retur", "DPP Nilai Lain Retur"),
    ("total_ppn_retur", "PPN Retur"),
    ("total_ppnbm_retur", "PPnBM Retur"),
]

# Invoice columns repeated on every item row (returns put nomor_retur first)
BARANG_KEY_COLUMNS = [
    ("nomor_faktur", "Nomor Faktur"),
    ("tanggal_faktur", "Tanggal Faktur"),
    ("npwp_lawan_transaksi", "NPWP Lawan Transaksi"),
    ("nama_lawan_transaksi", "Nama Lawan Transaksi"),
]
_RETURN_KEY = ("nomor_retur", "Nomor Retur")

BARANG_COLUMNS = [
    ("no", "No"),
    ("jenis", "Jenis"),
    ("kode", "Kode"),
    ("nama", "Nama Barang/Jasa"),
    ("jumlah", "Jumlah"),
    ("satuan", "Satuan"),
    ("harga_satuan", "Harga Satuan"),
    ("total_harga", "Total Harga"),
    ("diskon", "Diskon"),
    ("dpp", "DPP"),
    ("dpp_nilai_lain", "DPP Nilai Lain"),
    ("tarif_ppn", "Tarif PPN"),
    ("ppn", "PPN"),
    ("tarif_ppnbm", "Tarif PPnBM"),
    ("ppnbm", "PPnBM"),
]

RETUR_BARANG_COLUMNS = BARANG_COLUMNS + [
    ("jumlah_retur", "Jumlah Retur"),
    ("diskon_retur", "Diskon Retur"),
    ("dpp_retur", "DPP Retur"),
    ("dpp_nilai_lain_retur", "DPP Nilai Lain Retur"),
    ("ppn_retur", "PPN Retur"),
    ("ppnbm_retur", "PPnBM Retur"),
]

GAGAL_COLUMNS = [
    ("nomor", "Nomor Faktur/Retur"),
    ("record_id", "RecordId"),
    ("alasan", "Alasan"),
]

# Barang row keys -> view Rows[] fields
_ITEM_FIELDS = {
    "kode": "Code", "nama": "Name", "jumlah": "Quantity", "harga_satuan": "UnitPrice",
    "total_harga": "TotalPrice", "diskon": "Discount", "dpp": "TaxBase", "dpp_nilai_lain": "OtherTaxBase",
    "tarif_ppn": "VATRate", "ppn": "VAT", "tarif_ppnbm": "STLGRate", "ppnbm": "STLG",
    "jumlah_retur": "ReturnQuantity", "diskon_retur": "ReturnDiscount", "dpp_retur": "ReturnTaxBase",
    "dpp_nilai_lain_retur": "ReturnOtherTaxBase", "ppn_retur": "ReturnVAT", "ppnbm_retur": "ReturnSTLG",
}
_ITEM_KIND = {"GOODS": "Barang", "SERVICES": "Jasa"}
_SELLER_SIDE = (TaxType.PAJAK_MASUKAN, TaxType.RETUR_PAJAK_MASUKAN)


class IncompleteDetail(Exception):
    """A view payload without FormDataObj."""

    def __init__(self, message: str = "Detail tidak lengkap"):
        super().__init__(message)


def is_return(tax_type: TaxType) -> bool:
    return tax_type in (TaxType.RETUR_PAJAK_KELUARAN, TaxType.RETUR_PAJAK_MASUKAN)


def columns_for(tax_type: TaxType):
    """(Faktur columns, Barang columns) of a tax type, as (key, header) lists."""
    if is_return(tax_type):
        return RETUR_FAKTUR_COLUMNS, [_RETURN_KEY] + BARANG_KEY_COLUMNS + RETUR_BARANG_COLUMNS
    return FAKTUR_COLUMNS, BARANG_KEY_COLUMNS + BARANG_COLUMNS


def _date(text) -> Optional[date]:
    """The YYYY-MM-DD part of an API timestamp, as written (no time-zone conversion)."""
    if not text:
        return None
    try:
        parsed = datetime.strptime(str(text)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return None if parsed.year <= 1 else parsed


def _first(*values):
    return next((v for v in values if v), None)


def rows_from_payload(payload: dict, tax_type: TaxType, codes: dict):
    """(Faktur row, Barang rows) of one view payload; raises IncompleteDetail without FormDataObj."""
    form = payload.get("FormDataObj")
    if not form:
        raise IncompleteDetail()

    def label(code):
        return codes.get(code, code) if code else ""

    doc = form.get("TransactionDocumentData") or {}
    details = form.get("TransactionDetailsData") or {}
    items = details.get("Rows") or []
    footer = details.get("FooterRow") or {}

    if is_return(tax_type):
        seller = (_first(doc.get("TIN")), _first(doc.get("Name"), payload.get("SellerTaxpayerName")))
        buyer = (_first(doc.get("BuyerTIN")), _first(doc.get("BuyerName"), payload.get("BuyerTaxpayerName")))
        faktur = {
            "nomor_retur": _first(payload.get("ReturnNumber"), doc.get("ReturnDocumentNumber")),
            "tanggal_retur": _date(_first(payload.get("ReturnDate"), doc.get("ReturnDate"))),
            "masa_pelaporan": _date(doc.get("ReportingPeriod")),
            "nomor_faktur": _first(doc.get("InvoiceNumber"), payload.get("TaxInvoiceNumber")),
            "tanggal_faktur": _date(_first(doc.get("InvoiceDate"), payload.get("TaxInvoiceDate"))),
            "masa_faktur": label(doc.get("TaxInvoicePeriod")),
            "tahun_faktur": doc.get("TaxInvoiceYear"),
            "status": label(payload.get("InvoiceStatus")),
            "kode_transaksi": label(doc.get("TransactionCode")),
            "dapat_dikreditkan": label(doc.get("Creditable")),
            "npwp_penjual": seller[0],
            "nama_penjual": seller[1],
            "npwp_pembeli": buyer[0],
            "nama_pembeli": buyer[1],
            "alamat_pembeli": doc.get("BuyerAddress"),
            "jumlah_baris": len(items),
            "total_dpp_retur": footer.get("ReturnTaxBaseTotal"),
            "total_dpp_nilai_lain_retur": footer.get("ReturnOtherTaxBaseTotal"),
            "total_ppn_retur": footer.get("ReturnVATTotal"),
            "total_ppnbm_retur": footer.get("ReturnSTLGTotal"),
        }
    else:
        buyer_info = form.get("BuyerInformationData") or {}
        seller = (payload.get("SellerTIN"), payload.get("SellerName"))
        buyer = (
            _first(buyer_info.get("BuyerTIN"), payload.get("BuyerTIN")),
            _first(buyer_info.get("BuyerTaxpayerNameInClear"), buyer_info.get("BuyerTaxpayerName"),
                   payload.get("BuyerName")),
        )
        faktur = {
            "nomor_faktur": _first(payload.get("TaxInvoiceNumber"), doc.get("TaxInvoiceNumber")),
            "tanggal_faktur": _date(_first(payload.get("TaxInvoiceDate"), doc.get("InvoiceDate"))),
            "masa": label(doc.get("Period")),
            "tahun": doc.get("Year"),
            "status": label(payload.get("InvoiceStatus")),
            "jenis_faktur": label(doc.get("InvoiceType")),
            "kode_transaksi": label(doc.get("TransactionCode")),
            "referensi": doc.get("Reference"),
            "npwp_penjual": seller[0],
            "nama_penjual": seller[1],
            "alamat_penjual": doc.get("SellerAddress"),
            "npwp_pembeli": buyer[0],
            "nama_pembeli": buyer[1],
            "alamat_pembeli": buyer_info.get("BuyerTaxpayerAddress"),
            "keterangan_tambahan": label(doc.get("AdditionalInformation")),
            "cap_fasilitas": label(doc.get("FacilityStamp")),
            "jumlah_baris": len(items),
            "total_harga": footer.get("TotalPrice"),
            "total_diskon": footer.get("TotalDiscount"),
            "total_dpp": footer.get("TaxBaseTotal"),
            "total_dpp_nilai_lain": footer.get("OtherTaxBaseTotal"),
            "total_ppn": footer.get("VATTotal"),
            "total_ppnbm": footer.get("STLGTotal"),
        }

    counterparty = seller if tax_type in _SELLER_SIDE else buyer
    key_values = {
        "nomor_retur": faktur.get("nomor_retur"),
        "nomor_faktur": faktur["nomor_faktur"],
        "tanggal_faktur": faktur["tanggal_faktur"],
        "npwp_lawan_transaksi": counterparty[0],
        "nama_lawan_transaksi": counterparty[1],
    }
    _, barang_columns = columns_for(tax_type)
    barang = []
    for number, item in enumerate(items, start=1):
        values = dict(key_values)
        values["no"] = number
        values["jenis"] = _ITEM_KIND.get(item.get("Type"), item.get("Type"))
        values["satuan"] = label(item.get("Unit"))
        for key, field in _ITEM_FIELDS.items():
            values[key] = item.get(field)
        barang.append({key: values[key] for key, _ in barang_columns})
    return faktur, barang


def _iso(value):
    return value.isoformat() if isinstance(value, date) else value


def json_record(faktur: dict, barang: list, tax_type: TaxType) -> dict:
    """One invoice for the JSON output: the Faktur fields plus its items under "barang"."""
    repeated = {key for key, _ in BARANG_KEY_COLUMNS} | {_RETURN_KEY[0]}
    record = {key: _iso(value) for key, value in faktur.items()}
    record["barang"] = [
        {key: _iso(value) for key, value in row.items() if key not in repeated} for row in barang
    ]
    return record
