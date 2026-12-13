"""Tests for the CoreTax PDF API helpers.

Record fields and request bodies are described in
docs/superpowers/specs/2026-12-13-download-pdf-api-design.md.
"""
import pytest

from src.actions.pdf_api import date_folder, download_body, pdf_target, sanitize_part
from src.models.enums import TaxType

PK = {
    "RecordId": "r1",
    "AggregateIdentifier": "a1",
    "DocumentFormAggregateIdentifier": "d1",
    "TaxInvoiceNumber": "04002600532602684",
    "Reference": "984-26-0045671",
    "TaxInvoiceDate": "2026-12-11T00:00:00+07:00",
    "LastUpdatedDate": "2026-12-12T18:09:23+07:00",
    "TaxInvoiceStatus": "APPROVED",
    "BuyerTaxpayerNameClear": "ENAK JAYA BERSAMA",
}
RPK = {
    **PK,
    "ReturnNumber": "RET042600044282429",
    "TaxInvoiceNumber": "04002600478740818",
    "TaxInvoiceDate": "2026-11-12T00:00:00+07:00",
    "BuyerTaxpayerNameClear": "MODELLO",
}


def test_download_body_output_tax():
    assert download_body(PK, TaxType.PAJAK_KELUARAN, "tp") == {
        "EInvoiceRecordIdentifier": "r1",
        "EInvoiceAggregateIdentifier": "a1",
        "DocumentAggregateIdentifier": "d1",
        "TaxpayerAggregateIdentifier": "tp",
        "LetterNumber": "04002600532602684",
        "DocumentDate": "2026-12-12T18:09:23",
        "EInvoiceMenuType": "Outgoing",
        "TaxInvoiceStatus": "APPROVED",
    }


@pytest.mark.parametrize(
    "tax_type, menu_type, letter",
    [
        (TaxType.PAJAK_MASUKAN, "Input", "04002600478740818"),
        (TaxType.RETUR_PAJAK_KELUARAN, "OutgoingReturn", "RET042600044282429"),
        (TaxType.RETUR_PAJAK_MASUKAN, "InputReturn", "RET042600044282429"),
    ],
)
def test_download_body_menu_type_and_letter(tax_type, menu_type, letter):
    body = download_body(RPK, tax_type, "tp")
    assert (body["EInvoiceMenuType"], body["LetterNumber"]) == (menu_type, letter)


def test_download_body_tolerates_missing_fields():
    body = download_body({"RecordId": "r1"}, TaxType.PAJAK_KELUARAN, "tp")
    assert body["DocumentAggregateIdentifier"] is None and body["DocumentDate"] is None


def test_pdf_target_output_tax(tmp_path):
    assert pdf_target(PK, TaxType.PAJAK_KELUARAN, tmp_path) == (
        tmp_path / "pajak_keluaran" / "2026-12-11"
        / "pk-984-26-0045671-11-12-2026-ENAK_JAYA_BERSAMA-04002600532602684.pdf"
    )


def test_pdf_target_return_uses_return_number(tmp_path):
    assert pdf_target(RPK, TaxType.RETUR_PAJAK_KELUARAN, tmp_path) == (
        tmp_path / "retur_pajak_keluaran" / "2026-11-12"
        / "rpk-RET042600044282429-12-11-2026-MODELLO-04002600478740818.pdf"
    )


def test_pdf_target_input_uses_seller_name(tmp_path):
    record = {**PK, "SellerTaxpayerName": "SUSANTI MEGAH"}
    assert "-SUSANTI_MEGAH-" in pdf_target(record, TaxType.PAJAK_MASUKAN, tmp_path).name


def test_pdf_target_without_date(tmp_path):
    target = pdf_target({**PK, "TaxInvoiceDate": None}, TaxType.PAJAK_KELUARAN, tmp_path)
    assert target.parent.name == "tanpa-tanggal" and "-unknown-" in target.name


def test_pdf_target_sanitizes_and_caps_name(tmp_path):
    record = {**PK, "BuyerTaxpayerNameClear": 'PT A/B:C "D" ' + "X" * 300}
    name = pdf_target(record, TaxType.PAJAK_KELUARAN, tmp_path).name
    nama = name.split("-11-12-2026-")[1].rsplit("-04002600532602684", 1)[0]
    assert nama.startswith("PT_A_B_C_D_") and len(nama) == 80


@pytest.mark.parametrize(
    "text, folder",
    [
        ("2026-12-01T00:00:00+07:00", "2026-12-01"),
        ("11-12-2026", "2026-12-11"),
        (None, "tanpa-tanggal"),
        ("", "tanpa-tanggal"),
        ("bukan tanggal", "tanpa-tanggal"),
    ],
)
def test_date_folder(text, folder):
    assert date_folder(text) == folder


def test_sanitize_part_matches_old_behavior():
    assert sanitize_part("PT  Maju / Jaya\n") == "PT_Maju_Jaya"
    assert sanitize_part(None) == "unknown" and sanitize_part("") == "unknown"
