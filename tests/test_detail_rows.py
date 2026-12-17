"""detail_rows: a CoreTax view payload as one Faktur row and its Barang rows.

Columns and sources are in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md (Sasaran 4).
"""
import json
from datetime import date, datetime

import pytest

from src.actions.detail_rows import (
    BARANG_COLUMNS,
    FAKTUR_COLUMNS,
    RETUR_FAKTUR_COLUMNS,
    IncompleteDetail,
    columns_for,
    json_record,
    rows_from_payload,
)
from src.models.enums import TaxType
from tests.detail_payloads import (
    BUYER_TIN,
    CODES,
    INVOICE_NUMBER,
    SELLER_TIN,
    invoice_payload,
    list_record,
    return_item,
    return_list_record,
    return_payload,
    unreturned_item,
)

PK, PM = TaxType.PAJAK_KELUARAN, TaxType.PAJAK_MASUKAN
RPK, RPM = TaxType.RETUR_PAJAK_KELUARAN, TaxType.RETUR_PAJAK_MASUKAN


def test_invoice_faktur_row_maps_fields_and_labels():
    faktur, barang = rows_from_payload(invoice_payload(), PK, CODES)

    assert list(faktur) == [key for key, _ in FAKTUR_COLUMNS]
    assert faktur["nomor_faktur"] == INVOICE_NUMBER
    assert faktur["tanggal_faktur"] == date(2026, 12, 10)
    assert faktur["masa"] == "Desember"
    assert faktur["tahun"] == "2026"
    assert faktur["status"] == "APPROVED"
    assert faktur["jenis_faktur"] == "Normal"
    assert faktur["kode_transaksi"] == "04 - DPP Nilai Lain"
    assert faktur["referensi"] == "INV-001"
    assert (faktur["npwp_penjual"], faktur["nama_penjual"], faktur["alamat_penjual"]) == (
        SELLER_TIN, "PT PENJUAL CONTOH", "JL PENJUAL 1")
    assert (faktur["npwp_pembeli"], faktur["nama_pembeli"], faktur["alamat_pembeli"]) == (
        BUYER_TIN, "PT CONTOH", "JL PEMBELI 2")
    assert isinstance(faktur["npwp_pembeli"], str)
    assert faktur["keterangan_tambahan"] == "" and faktur["cap_fasilitas"] == ""
    assert faktur["jumlah_baris"] == 2
    assert (faktur["total_harga"], faktur["total_diskon"], faktur["total_dpp"],
            faktur["total_dpp_nilai_lain"], faktur["total_ppn"], faktur["total_ppnbm"]) == (
        1000000.0, 0.0, 1000000.0, 916667.0, 110000.0, 0.0)


def test_buyer_name_prefers_clear_name():
    payload = invoice_payload()
    faktur, _ = rows_from_payload(payload, PK, CODES)
    assert faktur["nama_pembeli"] == "PT CONTOH"

    payload["FormDataObj"]["BuyerInformationData"]["BuyerTaxpayerNameInClear"] = ""
    faktur, _ = rows_from_payload(payload, PK, CODES)
    assert faktur["nama_pembeli"] == "PT C*****"


def test_unknown_code_is_written_raw():
    payload = invoice_payload()
    payload["FormDataObj"]["TransactionDocumentData"]["Period"] = None
    faktur, barang = rows_from_payload(payload, PK, {})

    assert faktur["kode_transaksi"] == "TD.00304"
    assert faktur["masa"] == ""
    assert barang[0]["satuan"] == "UM.0033"


def test_barang_rows_for_output_invoice_use_buyer():
    _, barang = rows_from_payload(invoice_payload(), PK, CODES)

    _, columns = columns_for(PK)
    assert list(barang[0]) == [key for key, _ in columns]
    assert barang[0] == {
        "nomor_faktur": INVOICE_NUMBER, "tanggal_faktur": date(2026, 12, 10),
        "npwp_lawan_transaksi": BUYER_TIN, "nama_lawan_transaksi": "PT CONTOH",
        "no": 1, "jenis": "Barang", "kode": "000000", "nama": "SABUN", "jumlah": 2.0, "satuan": "Lainnya",
        "harga_satuan": 250000.0, "total_harga": 500000.0, "diskon": 0.0, "dpp": 500000.0,
        "dpp_nilai_lain": 458333.33, "tarif_ppn": 0.12, "ppn": 55000.0, "tarif_ppnbm": 0.0, "ppnbm": 0.0,
        "pakai_dpp_nilai_lain": True,
    }
    assert (barang[1]["no"], barang[1]["jenis"], barang[1]["nama"]) == (2, "Jasa", "JASA KIRIM")


def test_barang_rows_for_input_invoice_use_seller():
    _, barang = rows_from_payload(invoice_payload(), PM, CODES)

    assert barang[0]["npwp_lawan_transaksi"] == SELLER_TIN
    assert barang[0]["nama_lawan_transaksi"] == "PT PENJUAL CONTOH"


def test_return_rows_map_return_fields():
    faktur, barang = rows_from_payload(return_payload(), RPK, CODES)

    assert list(faktur) == [key for key, _ in RETUR_FAKTUR_COLUMNS]
    assert faktur["nomor_retur"] == "RET-001"
    assert faktur["tanggal_retur"] == date(2026, 12, 12)
    assert faktur["masa_pelaporan"] == date(2026, 12, 12)
    assert (faktur["nomor_faktur"], faktur["tanggal_faktur"]) == (INVOICE_NUMBER, date(2026, 12, 10))
    assert (faktur["masa_faktur"], faktur["tahun_faktur"]) == ("Desember", "2026")
    assert faktur["dapat_dikreditkan"] == "Ya"
    assert (faktur["npwp_penjual"], faktur["nama_penjual"]) == (SELLER_TIN, "PT PENJUAL CONTOH")
    assert (faktur["npwp_pembeli"], faktur["nama_pembeli"], faktur["alamat_pembeli"]) == (
        BUYER_TIN, "PT CONTOH", "JL PEMBELI 2")
    assert (faktur["total_dpp_retur"], faktur["total_dpp_nilai_lain_retur"],
            faktur["total_ppn_retur"], faktur["total_ppnbm_retur"]) == (250000.0, 229167.0, 27500.0, 0.0)

    assert barang[0]["nomor_retur"] == "RET-001"
    assert barang[0]["nama_lawan_transaksi"] == "PT CONTOH"
    assert (barang[0]["jumlah_retur"], barang[0]["dpp_retur"], barang[0]["ppn_retur"]) == (1.0, 250000.0, 27500.0)


def test_input_return_with_empty_reporting_period_and_zero_rows():
    payload = return_payload(rows=[return_item(TaxBase=0.0, VAT=0.0)], reporting="0001-01-01T00:00:00")
    faktur, barang = rows_from_payload(payload, RPM, CODES)

    assert faktur["masa_pelaporan"] is None
    assert barang[0]["nama_lawan_transaksi"] == "PT PENJUAL CONTOH"
    assert (barang[0]["dpp"], barang[0]["ppn"]) == (0.0, 0.0)


def test_payload_without_rows_or_footer():
    payload = invoice_payload()
    payload["FormDataObj"]["TransactionDetailsData"] = {"Rows": None}
    faktur, barang = rows_from_payload(payload, PK, CODES)

    assert barang == []
    assert faktur["jumlah_baris"] == 0
    assert faktur["total_dpp"] is None


def test_payload_without_form_data_obj_is_incomplete():
    with pytest.raises(IncompleteDetail, match="Detail tidak lengkap"):
        rows_from_payload(invoice_payload(FormDataObj=None), PK, CODES)


def test_columns_for_return_and_invoice():
    faktur_cols, barang_cols = columns_for(RPK)
    assert faktur_cols == RETUR_FAKTUR_COLUMNS
    assert barang_cols[0] == ("nomor_retur", "Nomor Retur")
    assert barang_cols[-6:] == [
        ("pakai_dpp_nilai_lain_retur", "Pakai DPP Nilai Lain Retur"),
        ("dihitung_ulang", "Dihitung Ulang Setelah Diskon"),
        ("dpp_retur_coretax", "DPP Retur (CoreTax)"),
        ("dpp_nilai_lain_retur_coretax", "DPP Nilai Lain Retur (CoreTax)"),
        ("ppn_retur_coretax", "PPN Retur (CoreTax)"),
        ("ppnbm_retur_coretax", "PPnBM Retur (CoreTax)"),
    ]

    faktur_cols, barang_cols = columns_for(PM)
    assert faktur_cols == FAKTUR_COLUMNS
    assert barang_cols[4:4 + len(BARANG_COLUMNS)] == BARANG_COLUMNS
    assert barang_cols[-1] == ("pakai_dpp_nilai_lain", "Pakai DPP Nilai Lain")
    for cols in (*columns_for(PK), *columns_for(RPM)):
        keys = [key for key, _ in cols]
        assert len(keys) == len(set(keys))


def test_json_record_nests_items_without_key_columns():
    faktur, barang = rows_from_payload(invoice_payload(), PK, CODES)
    rec = json_record(faktur, barang, PK)

    assert rec["nomor_faktur"] == INVOICE_NUMBER
    assert rec["tanggal_faktur"] == "2026-12-10"
    assert rec["barang"][0]["nama"] == "SABUN"
    assert "nomor_faktur" not in rec["barang"][0]
    assert "npwp_lawan_transaksi" not in rec["barang"][0]

    rfaktur, rbarang = rows_from_payload(return_payload(), RPK, CODES)
    rrec = json_record(rfaktur, rbarang, RPK)
    assert rrec["masa_pelaporan"] == "2026-12-12"
    assert "nomor_retur" not in rrec["barang"][0]


OLD_FAKTUR_KEYS = [
    "nomor_faktur", "tanggal_faktur", "masa", "tahun", "status", "jenis_faktur", "kode_transaksi",
    "referensi", "npwp_penjual", "nama_penjual", "alamat_penjual", "npwp_pembeli", "nama_pembeli",
    "alamat_pembeli", "keterangan_tambahan", "cap_fasilitas", "jumlah_baris", "total_harga",
    "total_diskon", "total_dpp", "total_dpp_nilai_lain", "total_ppn", "total_ppnbm",
]
OLD_RETUR_KEYS = [
    "nomor_retur", "tanggal_retur", "masa_pelaporan", "nomor_faktur", "tanggal_faktur", "masa_faktur",
    "tahun_faktur", "status", "kode_transaksi", "dapat_dikreditkan", "npwp_penjual", "nama_penjual",
    "npwp_pembeli", "nama_pembeli", "alamat_pembeli", "jumlah_baris", "total_dpp_retur",
    "total_dpp_nilai_lain_retur", "total_ppn_retur", "total_ppnbm_retur",
]
INVOICE_STATUS_KEYS = [
    "status_esign", "penandatangan", "tanggal_dibuat", "saluran_input", "metode_input",
    "dilaporkan_penjual", "nomor_dokumen_amandemen", "nomor_dokumen_pembatalan",
    "sisa_harga_jual", "sisa_dpp_nilai_lain", "sisa_ppn", "sisa_ppnbm",
]


def test_old_columns_keep_their_positions():
    assert [k for k, _ in FAKTUR_COLUMNS][:len(OLD_FAKTUR_KEYS)] == OLD_FAKTUR_KEYS
    assert [k for k, _ in RETUR_FAKTUR_COLUMNS][:len(OLD_RETUR_KEYS)] == OLD_RETUR_KEYS
    assert len(FAKTUR_COLUMNS) == len(OLD_FAKTUR_KEYS) + 30
    assert len(RETUR_FAKTUR_COLUMNS) == len(OLD_RETUR_KEYS) + 23
    _, barang_cols = columns_for(PK)
    assert barang_cols[4:19] == BARANG_COLUMNS


def test_invoice_new_form_fields():
    faktur, _ = rows_from_payload(invoice_payload(), PK, CODES, list_record())

    assert list(faktur) == [key for key, _ in FAKTUR_COLUMNS]
    assert faktur["id_tku_penjual"] == "0098765432109000000000"
    assert faktur["dokumen_pendukung"] == "PO-77"
    assert faktur["nomor_dokumen"] == "DOC-9"
    assert faktur["tanggal_dokumen"] == date(2026, 12, 1)
    assert faktur["nomor_sp2d"] is None
    assert faktur["uang_muka"] is False and faktur["pelunasan"] is False
    assert faktur["masa_pengkreditan"] == "November"
    assert faktur["tahun_pengkreditan"] == "2026"
    assert faktur["jenis_id_pembeli"] == "TIN"
    assert faktur["negara_pembeli"] == "IDN"
    assert faktur["email_pembeli"] == "pajak@contoh.example"
    assert faktur["id_tku_pembeli"] == "0012345678901000000000"
    assert faktur["status_pembeli"] == "ACTIVE"
    assert faktur["tanggal_diubah"] == datetime(2026, 12, 11, 9, 30, 15)
    assert faktur["record_id"] == "r1"


def test_invoice_status_fields_from_list_record():
    faktur, _ = rows_from_payload(invoice_payload(), PK, CODES, list_record())

    assert faktur["status_esign"] == "DONE"
    assert faktur["penandatangan"] == "PENANDATANGAN CONTOH"
    assert faktur["saluran_input"] == "TAXPAYER_PORTAL"
    assert faktur["metode_input"] == "MANUAL"
    assert faktur["dilaporkan_penjual"] is True
    assert faktur["tanggal_dibuat"] == datetime(2026, 11, 3, 10, 22, 11)
    assert faktur["tanggal_dibuat"].tzinfo is None
    assert (faktur["sisa_harga_jual"], faktur["sisa_dpp_nilai_lain"], faktur["sisa_ppn"],
            faktur["sisa_ppnbm"]) == (1000000, 916667, 110000, 0)


def test_list_record_fills_missing_view_fields():
    payload = invoice_payload(BuyerStatus=None, LastUpdatedDate=None, RecordId=None)
    form = payload["FormDataObj"]
    form["TransactionDocumentData"].update(PeriodCredit=None, YearCredit=None)
    form["BuyerInformationData"].update(IDDocument=None, IDDocumentCountry=None)
    record = list_record(SP2DNumber="SP2D-1", IdDocumentNumber="3500000000000001")

    faktur, _ = rows_from_payload(payload, PM, CODES, record)

    assert faktur["masa_pengkreditan"] == "November"
    assert faktur["tahun_pengkreditan"] == "2026"
    assert faktur["jenis_id_pembeli"] == "TIN"
    assert faktur["negara_pembeli"] == "IDN"
    assert faktur["nomor_dokumen_pembeli"] == "3500000000000001"
    assert faktur["nomor_sp2d"] == "SP2D-1"
    assert faktur["status_pembeli"] == "ACTIVE"
    assert faktur["tanggal_diubah"] == datetime(2026, 12, 11, 9, 30, 15)
    assert faktur["record_id"] == "r1"


def test_false_is_kept_against_fallback():
    record = list_record(ReportedByBuyer=True)
    faktur, _ = rows_from_payload(invoice_payload(ReportedByBuyer=False), PK, CODES, record)
    assert faktur["dilaporkan_pembeli"] is True

    record = list_record(ReportedByBuyer=None)
    faktur, _ = rows_from_payload(invoice_payload(ReportedByBuyer=False), PK, CODES, record)
    assert faktur["dilaporkan_pembeli"] is False

    record = list_record(ReportedBySeller=False)
    faktur, _ = rows_from_payload(invoice_payload(), PK, CODES, record)
    assert faktur["dilaporkan_penjual"] is False


def test_without_record_status_columns_are_empty():
    faktur, _ = rows_from_payload(invoice_payload(), PK, CODES)

    for key in INVOICE_STATUS_KEYS:
        assert faktur[key] is None, key
    assert faktur["record_id"] == "r1"
    assert faktur["masa_pengkreditan"] == "November"
    assert faktur["dilaporkan_pembeli"] is False  # the view answer has it too

    rfaktur, _ = rows_from_payload(return_payload(), RPK, CODES)
    assert rfaktur["pencatat"] is None and rfaktur["tanggal_persetujuan"] is None


@pytest.mark.parametrize("text, expected", [
    ("0001-01-01T00:00:00", None),
    ("bukan tanggal", None),
    ("", None),
    (None, None),
    ("2026-11-03", datetime(2026, 11, 3)),
    ("2026-11-03T10:22:11Z", datetime(2026, 11, 3, 10, 22, 11)),
])
def test_status_dates_parse_or_stay_empty(text, expected):
    faktur, _ = rows_from_payload(invoice_payload(), PK, CODES, list_record(CreationDate=text))
    assert faktur["tanggal_dibuat"] == expected


def test_return_new_fields():
    rows = [return_item(OriginalQuantity=2.0), return_item(OriginalQuantity=None, ReturnOtherTaxBaseCheck=False)]
    faktur, barang = rows_from_payload(return_payload(rows=rows), RPK, CODES, return_list_record())

    assert list(faktur) == [key for key, _ in RETUR_FAKTUR_COLUMNS]
    assert faktur["total_diskon_retur"] == 0.0
    assert (faktur["dpp_faktur"], faktur["dpp_nilai_lain_faktur"], faktur["ppn_faktur"],
            faktur["ppnbm_faktur"]) == (500000.0, 458333.0, 55000.0, 0.0)
    assert (faktur["batas_dpp_retur"], faktur["batas_dpp_nilai_lain_retur"], faktur["batas_ppn_retur"],
            faktur["batas_ppnbm_retur"]) == (500000.0, 458333.0, 55000.0, 0.0)
    assert faktur["uang_muka"] is False and faktur["pelunasan"] is False
    assert faktur["status_pembeli"] == "ACTIVE"
    assert faktur["status_esign"] == "DONE"
    assert faktur["pencatat"] == "PENCATAT CONTOH"
    assert faktur["tanggal_persetujuan"] == datetime(2026, 12, 12, 8, 0, 0)
    assert faktur["tanggal_dibuat"] == datetime(2026, 12, 12, 7, 45, 0)
    assert faktur["tanggal_diubah"] == datetime(2026, 12, 12, 8, 0, 1)
    assert (faktur["saluran_input"], faktur["metode_input"]) == ("THIRDPARTY_DATA_PROVIDER", "XML")
    assert faktur["dilaporkan_penjual"] is True and faktur["dilaporkan_pembeli"] is False
    assert faktur["nomor_dokumen_pembatalan"] is None
    assert faktur["record_id"] == "rr1"

    assert barang[0]["jumlah_asal"] == 2.0 and barang[1]["jumlah_asal"] is None
    assert barang[0]["pakai_dpp_nilai_lain"] is True
    assert barang[0]["pakai_dpp_nilai_lain_retur"] is True
    assert barang[1]["pakai_dpp_nilai_lain_retur"] is False


@pytest.mark.parametrize("tax_type", [RPK, RPM])
def test_return_barang_keeps_only_returned_items(tax_type):
    rows = [return_item(Name="A"), unreturned_item(), return_item(Name="C")]
    faktur, barang = rows_from_payload(return_payload(rows=rows), tax_type, CODES)

    assert [b["nama"] for b in barang] == ["A", "C"]
    assert [b["no"] for b in barang] == [1, 3]  # the row number shown in CoreTax's Detail Transaksi
    assert [b["nama"] for b in json_record(faktur, barang, tax_type)["barang"]] == ["A", "C"]


@pytest.mark.parametrize("over", [
    {"ReturnQuantity": None},
    {"ReturnQuantity": 0, "ReturnTaxBase": 1000.0},
    {"ReturnQuantity": 0, "ReturnVAT": 110.0},
    {"ReturnQuantity": 0, "ReturnDiscount": 50.0},
])
def test_return_item_with_any_return_value_is_kept(over):
    _, barang = rows_from_payload(return_payload(rows=[unreturned_item(**over)]), RPK, CODES)
    assert len(barang) == (0 if over == {"ReturnQuantity": None} else 1)


def test_return_without_returned_items_keeps_its_faktur_row():
    faktur, barang = rows_from_payload(return_payload(rows=[unreturned_item()]), RPK, CODES)
    assert barang == []
    assert faktur["nomor_retur"] == "RET-001"


def gross_discount_item(**over):
    """A return item whose DPP Retur is still Jumlah Retur x Harga Satuan, before its discount."""
    row = return_item(ReturnQuantity=1.0, UnitPrice=250000.0, TotalPrice=250000.0, ReturnDiscount=25000.0,
                      ReturnTaxBase=250000.0, ReturnOtherTaxBase=229166.67, ReturnVAT=27500.0, ReturnSTLG=0.0)
    row.update(over)
    return row


@pytest.mark.parametrize("tax_type", [RPK, RPM])
def test_return_item_with_gross_base_is_reduced_by_its_discount(tax_type):
    _, barang = rows_from_payload(return_payload(rows=[gross_discount_item()]), tax_type, CODES)
    b = barang[0]

    assert b["dpp_retur"] == 225000.0
    assert b["dpp_nilai_lain_retur"] == 206250.0  # 229166.67 x 225000 / 250000
    assert b["ppn_retur"] == 24750.0              # 11% of DPP after discount
    assert b["ppnbm_retur"] == 0.0
    assert b["diskon_retur"] == 25000.0           # CoreTax values that are not derived stay as they are
    assert b["total_harga"] == 250000.0
    assert b["dihitung_ulang"] is True
    assert (b["dpp_retur_coretax"], b["dpp_nilai_lain_retur_coretax"], b["ppn_retur_coretax"],
            b["ppnbm_retur_coretax"]) == (250000.0, 229166.67, 27500.0, 0.0)


def test_return_item_net_of_discount_is_unchanged():
    row = gross_discount_item(ReturnTaxBase=225000.0, ReturnOtherTaxBase=206250.0, ReturnVAT=24750.0)
    _, barang = rows_from_payload(return_payload(rows=[row]), RPM, CODES)
    assert (barang[0]["dpp_retur"], barang[0]["dpp_nilai_lain_retur"], barang[0]["ppn_retur"]) == (225000.0, 206250.0, 24750.0)
    assert barang[0]["dihitung_ulang"] is False
    assert (barang[0]["dpp_retur_coretax"], barang[0]["dpp_nilai_lain_retur_coretax"],
            barang[0]["ppn_retur_coretax"]) == (225000.0, 206250.0, 24750.0)


@pytest.mark.parametrize("over", [
    {"ReturnDiscount": 0.0},
    {"ReturnDiscount": 1.0},                       # a discount within rounding tells nothing
    {"ReturnDiscount": 250000.0},                  # nothing left to tax: CoreTax's values stay
    {"UnitPrice": None},
    {"UnitPrice": "250000"},
    {"ReturnQuantity": 2.0},                       # DPP Retur differs from Jumlah Retur x Harga: not gross
])
def test_return_item_left_as_is_when_not_clearly_gross(over):
    row = gross_discount_item(**over)
    _, barang = rows_from_payload(return_payload(rows=[row]), RPM, CODES)
    assert barang[0]["dpp_retur"] == 250000.0
    assert barang[0]["ppn_retur"] == 27500.0
    assert barang[0]["dihitung_ulang"] is False


def test_json_record_has_return_item_after_discount():
    faktur, barang = rows_from_payload(return_payload(rows=[gross_discount_item()]), RPM, CODES)
    rec = json.loads(json.dumps(json_record(faktur, barang, RPM)))
    assert rec["barang"][0]["dpp_retur"] == 225000.0 and rec["barang"][0]["ppn_retur"] == 24750.0
    assert rec["barang"][0]["dihitung_ulang"] is True
    assert rec["barang"][0]["dpp_retur_coretax"] == 250000.0


def test_invoice_barang_keeps_zero_quantity_items():
    rows = [return_item(Quantity=0.0, ReturnQuantity=0.0)]
    _, barang = rows_from_payload(invoice_payload(rows=rows), PK, CODES)
    assert len(barang) == 1 and barang[0]["jumlah"] == 0.0


def test_invoice_barang_has_other_tax_base_flag():
    rows = [return_item(OtherTaxBaseCheck=False)]
    _, barang = rows_from_payload(invoice_payload(rows=rows), PK, CODES)
    assert barang[0]["pakai_dpp_nilai_lain"] is False
    assert list(barang[0])[-1] == "pakai_dpp_nilai_lain"


def test_json_record_serialises_new_fields():
    faktur, barang = rows_from_payload(invoice_payload(), PK, CODES, list_record())
    rec = json.loads(json.dumps(json_record(faktur, barang, PK)))

    assert rec["tanggal_dibuat"] == "2026-11-03T10:22:11"
    assert rec["tanggal_dokumen"] == "2026-12-01"
    assert rec["uang_muka"] is False
    assert rec["dilaporkan_penjual"] is True
    assert rec["barang"][0]["pakai_dpp_nilai_lain"] is True
