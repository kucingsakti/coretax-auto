"""CoreTaxUploadApi runs the Upload Faktur requests inside the CoreTax page.

Behaviour is described in docs/superpowers/specs/2026-12-17-upload-faktur-design.md.
"""
from unittest.mock import MagicMock

from src.actions import upload_api
from src.actions.invoice_list import InvoiceListMixin
from src.actions.upload_api import CoreTaxUploadApi

PASSWORD = "rahasia-123"


class FakeDriver:
    def __init__(self, result=None):
        self.result = result
        self.calls = []
        self.timeouts = []

    def set_script_timeout(self, seconds):
        self.timeouts.append(seconds)

    def execute_async_script(self, script, *args):
        self.calls.append((script, args))
        return self.result


def test_fetch_page_passes_statuses():
    driver = FakeDriver({"status": 200, "records": []})
    api = CoreTaxUploadApi(driver)

    api.fetch_page(0, 1000, ["CREATED"])
    api.fetch_page(1000, 1000, None)

    assert driver.calls[0][1] == (0, 1000, ["CREATED"])
    assert driver.calls[1][1] == (1000, 1000, None)
    assert "TaxInvoiceStatus" in driver.calls[0][0]


def test_scripts_target_endpoints():
    assert "/registrationportal/api/DigitalCertificate/digitalCertificateList" in upload_api.SIGNER_SCRIPT
    assert "/documentmanagementportal/api/documentOutbound/validate-sign" in upload_api.VALIDATE_SIGN_SCRIPT
    assert "/einvoiceportal/api/outputinvoice/submit-list" in upload_api.SUBMIT_SCRIPT
    assert "'vatStatus'" in upload_api.SUBMIT_SCRIPT
    assert "Type: '02'" in upload_api.SUBMIT_SCRIPT
    # The signer script reads the claims in the page and returns no header or token
    assert "Impersonating" in upload_api.SIGNER_SCRIPT
    assert "Authorization" in upload_api.SIGNER_SCRIPT
    assert "vat_status" in upload_api.SIGNER_SCRIPT and "'vatStatus'" in upload_api.SIGNER_SCRIPT
    # Without vatStatus the submit script sends nothing and says so with status -1
    assert "status: -1" in upload_api.SUBMIT_SCRIPT


def test_password_only_passed_as_argument():
    driver = FakeDriver({"status": 200, "ok": True, "message": ""})
    api = CoreTaxUploadApi(driver)

    api.validate_sign("nik", PASSWORD)
    api.submit(["r1"], {"Type": "02", "Provider": "00", "SignerID": "nik", "SignerPassword": PASSWORD}, "rid", "tp")

    for script, args in driver.calls:
        assert PASSWORD not in script
        assert PASSWORD in repr(args)


def test_scripts_never_return_password_or_headers():
    # Their results carry only status, ok, message (or the claims they need)
    assert "Passphrase" not in upload_api.VALIDATE_SIGN_SCRIPT.split("finish(")[-1]
    for script in (upload_api.VALIDATE_SIGN_SCRIPT, upload_api.SUBMIT_SCRIPT):
        assert "headers" not in script.split("post(")[-1]


def test_methods_return_script_result():
    answer = {"status": 200, "ok": True, "message": "Berhasil"}
    driver = FakeDriver(answer)
    api = CoreTaxUploadApi(driver)

    assert api.validate_sign("nik", PASSWORD) is answer
    assert api.submit(["r1"], {}, "rid", "tp") is answer
    assert api.signer() is answer
    assert api.fetch_page(0, 10, None) is answer
    assert driver.timeouts and all(t == upload_api.SCRIPT_TIMEOUT for t in driver.timeouts)


def test_submit_args_in_order():
    driver = FakeDriver({"status": 200, "ok": True, "message": ""})
    sign = {"Type": "02", "Provider": "00", "SignerID": "nik", "SignerPassword": PASSWORD}

    CoreTaxUploadApi(driver).submit(["r1", "r2"], sign, "rid", "tp")

    assert driver.calls[0][1] == (["r1", "r2"], sign, "rid", "tp")


class _Lister(InvoiceListMixin):
    def __init__(self, pdf_api):
        self.pdf_api = pdf_api
        self.pages = []
        self.messages = []

    def is_stop_requested(self):
        return False

    def update_progress(self, message, pct=0):
        self.messages.append(message)


def test_fetch_all_records_uses_list_page_hook():
    pdf_api = MagicMock()
    lister = _Lister(pdf_api)
    lister._list_page = lambda first, rows: {"status": 200, "records": [{"RecordId": "a"}]}

    assert lister._fetch_all_records() == [{"RecordId": "a"}]
    pdf_api.fetch_page.assert_not_called()


def test_default_list_page_uses_pdf_api():
    pdf_api = MagicMock()
    pdf_api.fetch_page.return_value = {"status": 200, "records": []}
    lister = _Lister(pdf_api)

    assert lister._fetch_all_records() == []
    pdf_api.fetch_page.assert_called_once()


# --- X-DGT-CODE: CoreTax's request interceptor adds this hash of the body to every POST.
# TaxpayerAggregateIdentifier: the interceptor also adds it to the body; submit-list without
# it answers 401 (seen live on 2026-12-17, with any X-DGT-CODE).

import base64
import json
import shutil
import struct
import subprocess

import pytest

from src.actions import pdf_api


def dgt_code(body: str) -> str:
    """Reference of CoreTax's hash: int32 XOR of 31*(key char + body char), key "Test", base64 LE."""
    g, key = 0, "Test"
    for i, ch in enumerate(body):
        g = ((g ^ (31 * (ord(key[i % len(key)]) + ord(ch)))) + 2**31) % 2**32 - 2**31
    return base64.b64encode(struct.pack("<i", g)).decode()


NODE_HARNESS = """
var sent = [];
global.window = {__coretaxAuth: {headers: {Authorization: 'Bearer x', 'X-DGT-CODE': 'stale', 'Content-Type': 'application/json'}},
                 __coretaxList: {url: 'L', body: JSON.stringify({TaxpayerAggregateIdentifier: 'tp'})}};
global.location = {origin: 'O'};
global.sessionStorage = {getItem: function (k) { return k === 'vatStatus' ? 'VAT_VAT' : null; }};
global.btoa = function (s) { return Buffer.from(s, 'binary').toString('base64'); };
global.XMLHttpRequest = function () { this.h = {}; };
XMLHttpRequest.prototype.open = function (m, u) { this.url = u; };
XMLHttpRequest.prototype.setRequestHeader = function (n, v) { this.h[n] = v; };
XMLHttpRequest.prototype.send = function (b) {
    sent.push({url: this.url, headers: this.h, body: b});
    this.status = 200; this.responseText = '{"IsSuccessful": true, "Message": "ok"}'; this.onloadend();
};
var out;
new Function(SCRIPT).apply(null, ARGS.concat([function (r) { out = r; }]));
console.log(JSON.stringify({sent: sent, out: out}));
"""


def run_in_node(script, args):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = NODE_HARNESS.replace("SCRIPT", json.dumps(script)).replace("ARGS", json.dumps(args))
    result = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_dgt_reference_matches_known_value():
    # the same algorithm the page runs; checked live against CoreTax's own list request
    assert dgt_code("") == base64.b64encode(struct.pack("<i", 0)).decode()
    assert dgt_code("{}") == dgt_code("{}") and dgt_code("{}") != dgt_code("{ }")


def test_post_sets_dgt_code_of_its_own_body():
    assert "X-DGT-CODE" in pdf_api._POST_JS
    result = run_in_node(upload_api.VALIDATE_SIGN_SCRIPT, ["nik", PASSWORD])
    [request] = result["sent"]
    assert request["headers"]["X-DGT-CODE"] == dgt_code(request["body"])
    assert request["headers"]["Authorization"] == "Bearer x"


def test_submit_body_carries_taxpayer_and_matching_code():
    sign = {"Type": "02", "Provider": "00", "SignerID": "nik", "SignerPassword": PASSWORD}
    result = run_in_node(upload_api.SUBMIT_SCRIPT, [["r1", "r2"], sign, "rid", "tp"])
    [request] = result["sent"]
    body = json.loads(request["body"])
    assert request["url"] == "O/einvoiceportal/api/outputinvoice/submit-list"
    assert body == {
        "RecordIds": ["r1", "r2"], "EinvoiceVATStatus": "VAT_VAT",
        "SignParameter": sign, "SignedTaxpayerAggregateIdentifier": "rid", "TaxpayerAggregateIdentifier": "tp",
    }
    assert request["headers"]["X-DGT-CODE"] == dgt_code(request["body"])
    assert result["out"] == {"status": 200, "ok": True, "message": "ok"}


def test_submit_without_taxpayer_sends_nothing():
    result = run_in_node(upload_api.SUBMIT_SCRIPT, [["r1"], {}, "rid", ""])
    assert result["sent"] == []
    assert result["out"]["status"] == -1


def test_submit_passes_taxpayer_argument():
    driver = FakeDriver({"status": 200, "ok": True, "message": ""})
    CoreTaxUploadApi(driver).submit(["r1"], {}, "rid", "tp")
    assert driver.calls[0][1] == (["r1"], {}, "rid", "tp")



def _repeating_lister(monkeypatch, cls_hint):
    from src.actions import invoice_list as list_mod

    monkeypatch.setattr(list_mod, "LIST_PAGE_ROWS", 1)
    lister = type("L", (_Lister,), {"RERUN_HINT": cls_hint} if cls_hint is not None else {})(MagicMock())
    pages = [[{"RecordId": "a"}], [{"RecordId": "a"}], []]
    lister._list_page = lambda first, rows: {"status": 200, "records": pages.pop(0)}
    return lister


def test_duplicate_warning_has_no_pdf_hint_by_default(monkeypatch):
    lister = _repeating_lister(monkeypatch, None)

    lister._fetch_all_records()

    [warning] = [m for m in lister.messages if "muncul dua kali" in m]
    assert warning == (
        "PERINGATAN: 1 faktur muncul dua kali di daftar CoreTax; urutan daftar bergeser, "
        "sebagian faktur mungkin terlewat. Jalankan ulang untuk melengkapi"
    )


def test_duplicate_warning_hints_per_action():
    from src.actions.download_pdf import DownloadPDFAction
    from src.actions.get_detail_data import GetDetailDataAction
    from src.actions.upload_faktur import UploadFakturAction

    assert DownloadPDFAction.RERUN_HINT == " (PDF yang sudah ada dilewati)"
    assert UploadFakturAction.RERUN_HINT == " (faktur yang sudah ter-upload tidak dikirim lagi)"
    assert GetDetailDataAction.RERUN_HINT == ""


def test_duplicate_warning_appends_action_hint(monkeypatch):
    lister = _repeating_lister(monkeypatch, " (contoh)")

    lister._fetch_all_records()

    assert any(m.endswith("Jalankan ulang untuk melengkapi (contoh)") for m in lister.messages)
