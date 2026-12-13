"""Synthetic CoreTax <menu>/view payloads (same shape as the live answers, made-up data)."""
import copy

BUYER_TIN = "0012345678901000"
SELLER_TIN = "0098765432109000"
INVOICE_NUMBER = "04002600000000001"


def item(name="SABUN", kind="GOODS", quantity=2.0, price=250000.0, **over):
    row = {
        "Type": kind, "Name": name, "Code": "000000", "Quantity": quantity, "OriginalQuantity": None,
        "Unit": "UM.0033", "UnitPrice": price, "TotalPrice": quantity * price, "Discount": 0.0,
        "VATRate": 0.12, "TaxBase": quantity * price, "OtherTaxBaseCheck": True,
        "OtherTaxBase": round(quantity * price * 11 / 12, 2), "VAT": round(quantity * price * 0.11, 2),
        "STLGRate": 0.0, "STLG": 0.0,
    }
    row.update(over)
    return row


def invoice_payload(record_id="r1", number=INVOICE_NUMBER, rows=None, **over):
    rows = [item(), item("JASA KIRIM", "SERVICES", 1.0, 500000.0)] if rows is None else rows
    payload = {
        "RecordId": record_id, "InvoiceStatus": "APPROVED",
        "SellerTIN": SELLER_TIN, "SellerName": "PT PENJUAL CONTOH",
        "BuyerTIN": BUYER_TIN, "BuyerName": "PT C*****",
        "TaxInvoiceNumber": number, "TaxInvoiceDate": "2026-12-10T00:00:00+07:00",
        "FormDataObj": {
            "TransactionDocumentData": {
                "TaxInvoiceNumber": number, "TransactionCode": "TD.00304", "InvoiceDate": "2026-12-10T00:00:00",
                "InvoiceType": "TD.00400", "AdditionalInformation": "", "Period": "TD.00712", "Year": "2026",
                "Reference": "INV-001", "FacilityStamp": "", "SellerAddress": "JL PENJUAL 1",
            },
            "BuyerInformationData": {
                "BuyerTIN": BUYER_TIN, "BuyerTaxpayerName": "PT C*****",
                "BuyerTaxpayerNameInClear": "PT CONTOH", "BuyerTaxpayerAddress": "JL PEMBELI 2",
            },
            "TransactionDetailsData": {
                "Rows": rows,
                "FooterRow": {
                    "TotalPrice": 1000000.0, "TotalDiscount": 0.0, "TaxBaseTotal": 1000000.0,
                    "OtherTaxBaseTotal": 916667.0, "VATTotal": 110000.0, "STLGTotal": 0.0,
                },
            },
        },
    }
    payload.update(over)
    return payload


def return_item(**over):
    row = item(quantity=2.0, price=250000.0)
    row.update({
        "ReturnQuantity": 1.0, "ReturnDiscount": 0.0, "ReturnTaxBase": 250000.0,
        "ReturnOtherTaxBase": 229166.67, "ReturnOtherTaxBaseCheck": True, "ReturnVAT": 27500.0, "ReturnSTLG": 0.0,
    })
    row.update(over)
    return row


def return_payload(record_id="rr1", return_number="RET-001", rows=None, reporting="2026-12-12T07:00:00+07:00", **over):
    rows = [return_item()] if rows is None else rows
    payload = {
        "RecordId": record_id, "InvoiceStatus": "APPROVED",
        "ReturnNumber": return_number, "ReturnDate": "2026-12-12T00:00:00+07:00",
        "TaxInvoiceNumber": INVOICE_NUMBER, "TaxInvoiceDate": "2026-12-10T00:00:00+07:00",
        "SellerTaxpayerName": "PT PENJUAL CONTOH", "BuyerTaxpayerName": "PT CONTOH",
        "FormDataObj": {
            "TransactionDocumentData": {
                "InvoiceNumber": INVOICE_NUMBER, "InvoiceDate": "2026-12-10T00:00:00",
                "TIN": SELLER_TIN, "Name": "PT PENJUAL CONTOH",
                "BuyerTIN": BUYER_TIN, "BuyerName": "PT CONTOH", "BuyerAddress": "JL PEMBELI 2",
                "TransactionCode": "TD.00304", "ReturnDocumentNumber": return_number,
                "ReturnDate": "2026-12-12T00:00:00", "ReportingPeriod": reporting,
                "Creditable": "EINVOICE_CREDITABLE_YES", "TaxInvoiceYear": "2026", "TaxInvoicePeriod": "TD.00712",
            },
            "TransactionDetailsData": {
                "Rows": rows,
                "FooterRow": {
                    "ReturnTaxBaseTotal": 250000.0, "ReturnOtherTaxBaseTotal": 229167.0,
                    "ReturnVATTotal": 27500.0, "ReturnSTLGTotal": 0.0, "ReturnDiscountTotal": 0.0,
                    "TotalPrice": 500000.0, "TotalDiscount": 0.0, "TaxBaseTotal": 500000.0,
                    "OtherTaxBaseTotal": 458333.0, "VATTotal": 55000.0, "STLGTotal": 0.0,
                },
            },
        },
    }
    payload.update(over)
    return copy.deepcopy(payload)


CODES = {
    "TD.00304": "04 - DPP Nilai Lain", "TD.00712": "Desember", "TD.00400": "Normal",
    "UM.0033": "Lainnya", "EINVOICE_CREDITABLE_YES": "Ya",
}
