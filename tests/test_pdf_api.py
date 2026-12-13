"""Tests for the CoreTax PDF API helpers.

Record fields and request bodies are described in
docs/superpowers/specs/2026-12-13-download-pdf-api-design.md.
"""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

import src.actions.pdf_api as api_mod
from src.actions.invoice_filters import REFRESH_SCRIPT
from src.actions.pdf_api import (
    CoreTaxPdfApi,
    date_folder,
    download_body,
    pdf_target,
    sanitize_part,
)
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
    assert nama.startswith("PT_A_B_C_D_") and len(nama) == 50


def test_pdf_target_caps_long_reference(tmp_path):
    """Pajak Masukan references can be free text of 200+ characters (seen live 2026-12-13)."""
    reference = "INVOICE NO 8700079456 - FAKTUR PAJAK BERLAKU INVOICE " + "Y" * 200
    target = pdf_target({**PK, "Reference": reference}, TaxType.PAJAK_KELUARAN, tmp_path)
    referensi = target.name[len("pk-"):].split("-11-12-2026-")[0]
    assert referensi.startswith("INVOICE_NO_8700079456_") and len(referensi) == 50
    assert len(target.name) <= 150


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



def test_pdf_target_without_number_uses_record_id(tmp_path):
    draft = {
        "RecordId": "3f2a9c1e-77b0-4d2e-9a51-0c6f1d2e3b4a",
        "TaxInvoiceDate": "2026-12-10T00:00:00+07:00",
        "BuyerTaxpayerNameClear": "PT ABC",
    }
    other = dict(draft, RecordId="8d01b4c2-1111-4d2e-9a51-0c6f1d2e3b4a")

    first = pdf_target(draft, TaxType.PAJAK_KELUARAN, tmp_path)
    second = pdf_target(other, TaxType.PAJAK_KELUARAN, tmp_path)

    assert first.name == "pk-unknown-10-12-2026-PT_ABC-3f2a9c1e-77b.pdf"
    assert first != second


# --- CoreTaxPdfApi against a fake page ----------------------------------------


class FakeApiPage:
    """Answers the page scripts of CoreTaxPdfApi the way the live page does."""

    def __init__(self, list_request=None, stamp=1, bump_on_refresh=True):
        self.list_request = list_request
        self.stamp = stamp
        self.bump_on_refresh = bump_on_refresh
        self.calls = []
        self.driver = MagicMock()
        self.driver.execute_script.side_effect = self.run
        self.driver.execute_async_script.side_effect = self.run_async

    def run(self, script, *args):
        self.calls.append((script, args))
        if script == api_mod.CAPTURE_SCRIPT:
            return None
        if script == api_mod.CAPTURED_SCRIPT:
            return self.list_request
        if script == api_mod.AUTH_STAMP_SCRIPT:
            return self.stamp
        if script == REFRESH_SCRIPT:
            if self.bump_on_refresh:
                self.stamp += 1
            return True
        raise AssertionError(f"unexpected script: {script[:80]}")

    def run_async(self, script, *args):
        self.calls.append((script, args))
        if script == api_mod.FETCH_PAGE_SCRIPT:
            first, rows = args
            return {"status": 200, "records": [{"RecordId": f"r{first + i}"} for i in range(2)]}
        if script == api_mod.DOWNLOAD_SCRIPT:
            bodies, concurrency = args
            return [{"status": 200, "data": "JVBERi0x" + b["LetterNumber"], "error": None} for b in bodies]
        raise AssertionError(f"unexpected async script: {script[:80]}")


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(api_mod.time, "sleep", lambda s: None)


def test_install_capture_runs_capture_script():
    page = FakeApiPage()
    CoreTaxPdfApi(page.driver).install_capture()
    assert page.calls == [(api_mod.CAPTURE_SCRIPT, ())]


def test_captured_is_none_before_any_list_request():
    assert CoreTaxPdfApi(FakeApiPage().driver).captured() is None


def test_fetch_page_sends_first_and_rows():
    page = FakeApiPage()
    result = CoreTaxPdfApi(page.driver).fetch_page(500, 500)
    assert page.calls[-1] == (api_mod.FETCH_PAGE_SCRIPT, (500, 500))
    assert result == {"status": 200, "records": [{"RecordId": "r500"}, {"RecordId": "r501"}]}


def test_download_keeps_input_order_and_concurrency():
    page = FakeApiPage()
    bodies = [{"LetterNumber": "A"}, {"LetterNumber": "B"}]
    results = CoreTaxPdfApi(page.driver).download(bodies)
    assert page.calls[-1] == (api_mod.DOWNLOAD_SCRIPT, (bodies, 4))
    assert [r["data"] for r in results] == ["JVBERi0xA", "JVBERi0xB"]


def test_async_calls_set_script_timeout():
    page = FakeApiPage()
    CoreTaxPdfApi(page.driver).fetch_page(0, 500)
    page.driver.set_script_timeout.assert_called_with(300)


def test_refresh_auth_waits_for_newer_stamp(no_sleep):
    page = FakeApiPage(stamp=3)
    assert CoreTaxPdfApi(page.driver).refresh_auth() is True
    assert (REFRESH_SCRIPT, ()) in page.calls


def test_refresh_auth_times_out(no_sleep):
    page = FakeApiPage(bump_on_refresh=False)
    assert CoreTaxPdfApi(page.driver).refresh_auth(timeout=0.05) is False


# --- DOWNLOAD_SCRIPT run in Node with a fake XMLHttpRequest ---------------------

NODE_HARNESS = """
const script = %s;
const answers = %s;
global.window = {__coretaxAuth: {headers: {}}};
global.location = {origin: 'https://example.test'};
global.XMLHttpRequest = class {
    open() {}
    setRequestHeader() {}
    send(body) {
        const answer = answers[JSON.parse(body).i];
        setTimeout(() => {
            this.status = answer.status;
            this.responseText = answer.text;
            try { this.onloadend(); } catch (e) { /* a browser reports it and goes on */ }
        }, 0);
    }
};
let finished = false;
new Function(script)([{i: 0}, {i: 1}], 4, (results) => {
    finished = true;
    console.log(JSON.stringify(results));
});
process.on('exit', () => { if (!finished) { console.log('NOFINISH'); } });
"""


def run_download_script(answers, tmp_path):
    harness = tmp_path / "harness.js"
    harness.write_text(NODE_HARNESS % (json.dumps(api_mod.DOWNLOAD_SCRIPT), json.dumps(answers)))
    out = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30)
    return out.stdout.strip()


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_download_script_finishes_when_an_answer_is_null(tmp_path):
    pdf = json.dumps({
        "IsSuccessful": True,
        "Payload": {"Message": {"IsSuccessful": True, "FileIsReady": True, "Data": "JVBERi0xLjQK"}},
    })
    out = run_download_script([{"status": 200, "text": "null"}, {"status": 200, "text": pdf}], tmp_path)

    assert out != "NOFINISH"
    first, second = json.loads(out)
    assert first["data"] is None and first["error"]
    assert second == {"status": 200, "data": "JVBERi0xLjQK", "error": None}
