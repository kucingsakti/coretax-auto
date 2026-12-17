"""A CoreTax <menu>/view payload as one `Faktur` row and its `Barang` rows.

Columns and their sources: docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md
(Sasaran 4), and for the columns after the totals
docs/superpowers/specs/2026-12-14-detail-data-field-lengkap-design.md. Rows are dicts keyed
by the column keys; the XLSX writer uses the headers. New columns go after the old ones so
spreadsheets that read the old positions keep working.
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
    # Columns added 2026-12-14: the rest of the invoice form, then the list's status fields
    ("id_tku_penjual", "ID TKU Penjual"),
    ("dokumen_pendukung", "Dokumen Pendukung"),
    ("nomor_dokumen", "Nomor Dokumen"),
    ("tanggal_dokumen", "Tanggal Dokumen"),
    ("nomor_sp2d", "Nomor SP2D"),
    ("uang_muka", "Uang Muka"),
    ("pelunasan", "Pelunasan"),
    ("masa_pengkreditan", "Masa Pengkreditan"),
    ("tahun_pengkreditan", "Tahun Pengkreditan"),
    ("jenis_id_pembeli", "Jenis ID Pembeli"),
    ("negara_pembeli", "Negara Pembeli"),
    ("nomor_dokumen_pembeli", "Nomor Dokumen Pembeli"),
    ("email_pembeli", "Email Pembeli"),
    ("id_tku_pembeli", "ID TKU Pembeli"),
    ("status_pembeli", "Status Pembeli"),
    ("status_esign", "Status e-Sign"),
    ("penandatangan", "Penandatangan"),
    ("tanggal_dibuat", "Tanggal Dibuat"),
    ("tanggal_diubah", "Tanggal Diubah"),
    ("saluran_input", "Saluran Input"),
    ("metode_input", "Metode Input"),
    ("dilaporkan_penjual", "Dilaporkan Penjual"),
    ("dilaporkan_pembeli", "Dilaporkan Pembeli"),
    ("nomor_dokumen_amandemen", "Nomor Dokumen Amandemen"),
    ("nomor_dokumen_pembatalan", "Nomor Dokumen Pembatalan"),
    ("sisa_harga_jual", "Sisa Harga Jual"),
    ("sisa_dpp_nilai_lain", "Sisa DPP Nilai Lain"),
    ("sisa_ppn", "Sisa PPN"),
    ("sisa_ppnbm", "Sisa PPnBM"),
    ("record_id", "RecordId"),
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
    # Columns added 2026-12-14
    ("total_diskon_retur", "Total Diskon Retur"),
    ("dpp_faktur", "DPP Faktur Asal"),
    ("dpp_nilai_lain_faktur", "DPP Nilai Lain Faktur Asal"),
    ("ppn_faktur", "PPN Faktur Asal"),
    ("ppnbm_faktur", "PPnBM Faktur Asal"),
    ("batas_dpp_retur", "Batas DPP Retur"),
    ("batas_dpp_nilai_lain_retur", "Batas DPP Nilai Lain Retur"),
    ("batas_ppn_retur", "Batas PPN Retur"),
    ("batas_ppnbm_retur", "Batas PPnBM Retur"),
    ("uang_muka", "Uang Muka"),
    ("pelunasan", "Pelunasan"),
    ("status_pembeli", "Status Pembeli"),
    ("status_esign", "Status e-Sign"),
    ("pencatat", "Pencatat"),
    ("tanggal_persetujuan", "Tanggal Persetujuan"),
    ("tanggal_dibuat", "Tanggal Dibuat"),
    ("tanggal_diubah", "Tanggal Diubah"),
    ("saluran_input", "Saluran Input"),
    ("metode_input", "Metode Input"),
    ("dilaporkan_penjual", "Dilaporkan Penjual"),
    ("dilaporkan_pembeli", "Dilaporkan Pembeli"),
    ("nomor_dokumen_pembatalan", "Nomor Dokumen Pembatalan"),
    ("record_id", "RecordId"),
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

# Item columns added 2026-12-14, after the old ones
BARANG_EXTRA_COLUMNS = [
    ("pakai_dpp_nilai_lain", "Pakai DPP Nilai Lain"),
]
RETUR_BARANG_EXTRA_COLUMNS = [
    ("jumlah_asal", "Jumlah Asal"),
    ("pakai_dpp_nilai_lain", "Pakai DPP Nilai Lain"),
    ("pakai_dpp_nilai_lain_retur", "Pakai DPP Nilai Lain Retur"),
    # TRUE where DPP Retur still held its discount and the amounts were recalculated
    ("dihitung_ulang", "Dihitung Ulang Setelah Diskon"),
    # CoreTax's own amounts, as helper columns beside the recalculated ones (filled on every row)
    ("dpp_retur_coretax", "DPP Retur (CoreTax)"),
    ("dpp_nilai_lain_retur_coretax", "DPP Nilai Lain Retur (CoreTax)"),
    ("ppn_retur_coretax", "PPN Retur (CoreTax)"),
    ("ppnbm_retur_coretax", "PPnBM Retur (CoreTax)"),
]

# Helper column keys -> the view Rows[] fields they keep untouched
_ORIGINAL_RETURN_FIELDS = {
    "dpp_retur_coretax": "ReturnTaxBase", "dpp_nilai_lain_retur_coretax": "ReturnOtherTaxBase",
    "ppn_retur_coretax": "ReturnVAT", "ppnbm_retur_coretax": "ReturnSTLG",
}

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
    "jumlah_asal": "OriginalQuantity", "pakai_dpp_nilai_lain": "OtherTaxBaseCheck",
    "pakai_dpp_nilai_lain_retur": "ReturnOtherTaxBaseCheck",
}
_ITEM_KIND = {"GOODS": "Barang", "SERVICES": "Jasa"}
_SELLER_SIDE = (TaxType.PAJAK_MASUKAN, TaxType.RETUR_PAJAK_MASUKAN)


# A return's view lists every item of the original invoice; the ones it leaves out
# have a zero ReturnQuantity and zero return amounts.
_RETURN_VALUE_FIELDS = ("ReturnQuantity", "ReturnDiscount", "ReturnTaxBase", "ReturnOtherTaxBase", "ReturnVAT", "ReturnSTLG")


def _is_returned(item: dict) -> bool:
    """True when a return's item carries any return value: a quantity or an amount."""
    return any(item.get(field) not in (None, "") and item.get(field) != 0 for field in _RETURN_VALUE_FIELDS)


# Return VAT is due on the return's DPP after its discount. Most items already hold
# DPP Retur = Jumlah Retur x Harga Satuan - Diskon Retur; some XML returns still hold the
# gross amount, with DPP Nilai Lain, PPN and PPnBM Retur computed from it.
_RETURN_DERIVED_FIELDS = ("ReturnOtherTaxBase", "ReturnVAT", "ReturnSTLG")


def _number(value) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _net_of_discount(item: dict) -> dict:
    """The return item with its DPP and the amounts derived from it net of Diskon Retur, when they are gross."""
    discount = _number(item.get("ReturnDiscount"))
    base = _number(item.get("ReturnTaxBase"))
    quantity = _number(item.get("ReturnQuantity"))
    price = _number(item.get("UnitPrice"))
    if None in (discount, base, quantity, price):
        return item
    if discount <= 1 or base <= discount or abs(base - quantity * price) > 1:
        return item
    net = base - discount
    item = dict(item, ReturnTaxBase=round(net, 2))
    for field in _RETURN_DERIVED_FIELDS:
        value = _number(item.get(field))
        if value is not None:
            item[field] = round(value * net / base, 2)
    return item


class IncompleteDetail(Exception):
    """A view payload without FormDataObj."""

    def __init__(self, message: str = "Detail tidak lengkap"):
        super().__init__(message)


def is_return(tax_type: TaxType) -> bool:
    return tax_type in (TaxType.RETUR_PAJAK_KELUARAN, TaxType.RETUR_PAJAK_MASUKAN)


def columns_for(tax_type: TaxType):
    """(Faktur columns, Barang columns) of a tax type, as (key, header) lists."""
    if is_return(tax_type):
        return RETUR_FAKTUR_COLUMNS, (
            [_RETURN_KEY] + BARANG_KEY_COLUMNS + RETUR_BARANG_COLUMNS + RETUR_BARANG_EXTRA_COLUMNS
        )
    return FAKTUR_COLUMNS, BARANG_KEY_COLUMNS + BARANG_COLUMNS + BARANG_EXTRA_COLUMNS


def _date(text) -> Optional[date]:
    """The YYYY-MM-DD part of an API timestamp, as written (no time-zone conversion)."""
    if not text:
        return None
    try:
        parsed = datetime.strptime(str(text)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return None if parsed.year <= 1 else parsed


def _datetime(text) -> Optional[datetime]:
    """An API timestamp to the second, as written (no time-zone conversion); a bare date is midnight."""
    if not text:
        return None
    try:
        parsed = datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        day = _date(text)
        return datetime(day.year, day.month, day.day) if day else None
    return None if parsed.year <= 1 else parsed


def _first(*values):
    return next((v for v in values if v), None)


def _flag(*values):
    """The first value that is not None, so a False is kept."""
    return next((v for v in values if v is not None), None)


def rows_from_payload(payload: dict, tax_type: TaxType, codes: dict, record: Optional[dict] = None):
    """(Faktur row, Barang rows) of one view payload; raises IncompleteDetail without FormDataObj.

    record is the invoice's row of the menu's list answer. It holds the status columns
    and fills form fields the view leaves empty; without it those columns stay empty.
    """
    form = payload.get("FormDataObj")
    record = record or {}
    if not form:
        raise IncompleteDetail()

    def label(code):
        return codes.get(code, code) if code else ""

    doc = form.get("TransactionDocumentData") or {}
    details = form.get("TransactionDetailsData") or {}
    items = details.get("Rows") or []
    footer = details.get("FooterRow") or {}
    status = {
        "status_pembeli": _first(payload.get("BuyerStatus"), record.get("BuyerStatus")),
        "status_esign": record.get("ESignStatus"),
        "tanggal_dibuat": _datetime(record.get("CreationDate")),
        "tanggal_diubah": _datetime(_first(payload.get("LastUpdatedDate"), record.get("LastUpdatedDate"))),
        "saluran_input": record.get("ChannelCode"),
        "metode_input": record.get("InputMethod"),
        "dilaporkan_penjual": record.get("ReportedBySeller"),
        "dilaporkan_pembeli": _flag(record.get("ReportedByBuyer"), payload.get("ReportedByBuyer")),
        "nomor_dokumen_pembatalan": record.get("CanceledDocumentFormNumber"),
        "record_id": _first(payload.get("RecordId"), record.get("RecordId")),
    }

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
            "total_diskon_retur": footer.get("ReturnDiscountTotal"),
            "dpp_faktur": footer.get("TaxBaseTotal"),
            "dpp_nilai_lain_faktur": footer.get("OtherTaxBaseTotal"),
            "ppn_faktur": footer.get("VATTotal"),
            "ppnbm_faktur": footer.get("STLGTotal"),
            "batas_dpp_retur": doc.get("ReturnTaxBaseMax"),
            "batas_dpp_nilai_lain_retur": doc.get("ReturnOtherTaxBaseMax"),
            "batas_ppn_retur": doc.get("ReturnVATMax"),
            "batas_ppnbm_retur": doc.get("ReturnSTLGMax"),
            "uang_muka": doc.get("DownPayment"),
            "pelunasan": doc.get("RestOfPayment"),
            "pencatat": record.get("Recorder"),
            "tanggal_persetujuan": _datetime(record.get("ApprovalDate")),
        }
        columns = RETUR_FAKTUR_COLUMNS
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
            "id_tku_penjual": doc.get("PlaceOfBusinessActivity"),
            "dokumen_pendukung": doc.get("CustomDocument"),
            "nomor_dokumen": doc.get("DocumentNumber"),
            "tanggal_dokumen": _date(doc.get("DocumentDate")),
            "nomor_sp2d": _first(doc.get("SP2DNumber"), payload.get("Sp2dNumber"), record.get("SP2DNumber")),
            "uang_muka": doc.get("DownPayment"),
            "pelunasan": doc.get("RestOfPayment"),
            "masa_pengkreditan": label(_first(doc.get("PeriodCredit"), record.get("PeriodCredit"))),
            "tahun_pengkreditan": _first(doc.get("YearCredit"), record.get("YearCredit")),
            "jenis_id_pembeli": label(_first(buyer_info.get("IDDocument"), record.get("IdDocument"))),
            "negara_pembeli": _first(buyer_info.get("IDDocumentCountry"), record.get("IdDocumentCountry")),
            "nomor_dokumen_pembeli": _first(buyer_info.get("IDDocumentNumber"), record.get("IdDocumentNumber")),
            "email_pembeli": buyer_info.get("BuyerTaxpayerEmail"),
            "id_tku_pembeli": buyer_info.get("BussinessCode"),
            "penandatangan": record.get("Signer"),
            "nomor_dokumen_amandemen": record.get("AmendedDocumentFormNumber"),
            "sisa_harga_jual": record.get("SellingPriceRemainingAmount"),
            "sisa_dpp_nilai_lain": record.get("OtherTaxBaseRemainingAmount"),
            "sisa_ppn": record.get("VATRemainingAmount"),
            "sisa_ppnbm": record.get("STLGRemainingAmount"),
        }
        columns = FAKTUR_COLUMNS
    faktur.update(status)
    faktur = {key: faktur.get(key) for key, _ in columns}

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
        if is_return(tax_type) and not _is_returned(item):
            continue  # an item of the original invoice that this return leaves out
        values = dict(key_values)
        if is_return(tax_type):
            for key, field in _ORIGINAL_RETURN_FIELDS.items():
                values[key] = item.get(field)
            net = _net_of_discount(item)
            values["dihitung_ulang"] = net is not item
            item = net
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
