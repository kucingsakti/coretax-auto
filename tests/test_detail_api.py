"""CoreTaxDetailApi: CoreTax's <menu>/view API and reference labels through the open page.

Behaviour is described in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md.
"""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

import src.actions.detail_api as detail_mod
from src.actions.detail_api import (
    REFERENCE_TYPES,
    REFERENCE_URL,
    CoreTaxDetailApi,
    view_url,
)
from src.actions.pdf_api import SCRIPT_TIMEOUT
from src.models.enums import TaxType

HOST = "https://coretaxdjp.pajak.go.id"


def test_view_url_defaults_and_config(monkeypatch):
    monkeypatch.setattr(detail_mod.config, "get", lambda key, default=None: None)
    assert view_url(TaxType.RETUR_PAJAK_MASUKAN) == HOST + "/einvoiceportal/api/inputreturn/view"
    assert view_url(TaxType.RETUR_PAJAK_KELUARAN) == HOST + "/einvoiceportal/api/outputreturn/view"
    assert view_url(TaxType.PAJAK_MASUKAN) == HOST + "/einvoiceportal/api/inputinvoice/view"

    custom = HOST + "/einvoiceportal/api/v2/outputinvoice/view"
    configured = {"urls.CORETAX_URL_PK_DETAIL_VIEW": custom}
    monkeypatch.setattr(detail_mod.config, "get", lambda key, default=None: configured.get(key, default))
    assert view_url(TaxType.PAJAK_KELUARAN) == custom


def test_view_runs_script_with_concurrency_and_timeout():
    driver = MagicMock()
    driver.execute_async_script.return_value = [{"status": 200, "payload": {}, "error": None}]
    bodies = [{"RecordIdentifier": "r1", "TaxpayerAggregateIdentifier": "tp"}]

    result = CoreTaxDetailApi(driver).view("https://x/view", bodies)

    driver.set_script_timeout.assert_called_once_with(SCRIPT_TIMEOUT)
    driver.execute_async_script.assert_called_once_with(detail_mod.VIEW_SCRIPT, "https://x/view", bodies, 8)
    assert result == [{"status": 200, "payload": {}, "error": None}]


def test_codes_returns_map_on_200_and_empty_otherwise():
    driver = MagicMock()
    driver.execute_async_script.return_value = {"status": 200, "codes": {"TD.00304": "04 - DPP Nilai Lain"}}
    api = CoreTaxDetailApi(driver)

    assert api.codes() == {"TD.00304": "04 - DPP Nilai Lain"}
    script, url = driver.execute_async_script.call_args[0]
    assert script == detail_mod.REFERENCE_SCRIPT
    assert url == REFERENCE_URL + ",".join(REFERENCE_TYPES)
    assert url.endswith("/id-ID/TRANSACTION_CODE,EINVOICE_UNIT_MEASUREMENT,MONTH,E_INVOICE_TYPE,"
                        "E_INVOICE_IDENTIFICATION,E_INVOICE_STATUS,FACILITY_STAMP,E_ADDITIONAL_INFO,"
                        "EINVOICE_CREDITABLE_YES,EINVOICE_CREDITABLE_NO")

    driver.execute_async_script.return_value = {"status": 500, "codes": {}}
    assert api.codes() == {}


# --- VIEW_SCRIPT run in Node with a fake XMLHttpRequest ------------------------

NODE_HARNESS = """
const script = %s;
const answers = %s;
const bodies = %s;
const limit = %s;
global.window = {__coretaxAuth: {headers: {}}};
global.location = {origin: 'https://example.test'};
let open = 0, maxOpen = 0;
global.XMLHttpRequest = class {
    open() {}
    setRequestHeader() {}
    send(body) {
        const answer = answers[JSON.parse(body).RecordIdentifier];
        open += 1; maxOpen = Math.max(maxOpen, open);
        setTimeout(() => {
            open -= 1;
            this.status = answer.status;
            this.responseText = answer.text;
            try { this.onloadend(); } catch (e) { /* a browser reports it and goes on */ }
        }, 5);
    }
};
let finished = false;
new Function(script)('https://example.test/view', bodies, limit, (results) => {
    finished = true;
    console.log(JSON.stringify({results: results, maxOpen: maxOpen}));
});
process.on('exit', () => { if (!finished) { console.log('NOFINISH'); } });
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def run_view_script(answers, tmp_path, limit=8):
    bodies = [{"RecordIdentifier": rid, "TaxpayerAggregateIdentifier": "tp"} for rid in answers]
    harness = tmp_path / "harness.js"
    harness.write_text(NODE_HARNESS % (
        json.dumps(detail_mod.VIEW_SCRIPT), json.dumps(answers), json.dumps(bodies), limit,
    ))
    out = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30).stdout.strip()
    assert out != "NOFINISH"
    return json.loads(out)


def ok(record_id):
    return {"status": 200, "text": json.dumps({
        "IsSuccessful": True,
        "Payload": {"RecordId": record_id, "FormData": "{\"x\": 1}", "FormDataObj": {}},
    })}


@needs_node
def test_view_script_keeps_order_and_drops_form_data(tmp_path):
    out = run_view_script({"r0": ok("r0"), "r1": ok("r1")}, tmp_path)

    first, second = out["results"]
    assert first == {"status": 200, "payload": {"RecordId": "r0", "FormDataObj": {}}, "error": None}
    assert second["payload"]["RecordId"] == "r1"


@needs_node
def test_view_script_reports_unreadable_answers(tmp_path):
    answers = {
        "r0": {"status": 200, "text": "null"},
        "r1": {"status": 200, "text": "<html>"},
        "r2": {"status": 200, "text": json.dumps({"IsSuccessful": False, "Message": "Data tidak ditemukan"})},
        "r3": {"status": 500, "text": ""},
        "r4": {"status": 200, "text": json.dumps({"IsSuccessful": True})},
        "r5": {"status": 0, "text": ""},
    }
    results = run_view_script(answers, tmp_path)["results"]

    assert [r["error"] for r in results] == [
        "Jawaban tidak terbaca", "Jawaban tidak terbaca", "Data tidak ditemukan",
        "HTTP 500", "Detail tidak lengkap", "Network error",
    ]
    assert all(r["payload"] is None for r in results)


@needs_node
def test_view_script_runs_at_most_concurrency_requests(tmp_path):
    out = run_view_script({f"r{i}": ok(f"r{i}") for i in range(10)}, tmp_path, limit=3)

    assert out["maxOpen"] == 3
    assert [r["payload"]["RecordId"] for r in out["results"]] == [f"r{i}" for i in range(10)]


@pytest.mark.parametrize("configured", [
    "https://evil.example/einvoiceportal/api/outputinvoice/view",
    "http://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/view",
    "https://coretaxdjp.pajak.go.id.evil.example/einvoiceportal/api/outputinvoice/view",
])
def test_view_url_outside_coretax_falls_back_to_default(monkeypatch, configured):
    """The replay carries the bearer token, so it may only go to CoreTax itself."""
    monkeypatch.setattr(detail_mod.config, "get", lambda key, default=None: configured)

    assert view_url(TaxType.PAJAK_KELUARAN) == HOST + "/einvoiceportal/api/outputinvoice/view"
