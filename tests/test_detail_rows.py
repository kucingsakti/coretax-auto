"""detail_rows: a CoreTax view payload as one Faktur row and its Barang rows.

Columns and sources are in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md (Sasaran 4).
"""
from datetime import date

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
    return_item,
    return_payload,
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
    assert barang_cols[-1] == ("ppnbm_retur", "PPnBM Retur")

    faktur_cols, barang_cols = columns_for(PM)
    assert faktur_cols == FAKTUR_COLUMNS
    assert barang_cols[4:] == BARANG_COLUMNS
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
