"""The page hook that records CoreTax's list request and drops default filters from it.

Since 2026-12-18 CoreTax adds "Filter bawaan" (default Masa Pajak, Tahun, Status)
to a list request for the fields the filter panel leaves empty, so "Semua"
cannot be expressed in the panel. The hook removes the filters the app asked
to drop, recomputes X-DGT-CODE for the new body and records what was sent.
"""
import base64
import json
import shutil
import struct
import subprocess

import pytest

from src.actions import list_capture

LIST_URL = "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list"
PATH = "/e-invoice-portal/id-ID/output-tax"
BODY = json.dumps({
    "First": 0, "Rows": 50,
    "Filters": [
        {"PropertyName": "TaxInvoiceDate", "MatchMode": "between", "Value": ["2026/11/25", "2026/12/05"]},
        {"PropertyName": "TaxInvoicePeriod", "MatchMode": "equals", "Value": "TD.00712"},
        {"PropertyName": "TaxInvoiceYear", "MatchMode": "equals", "Value": "2026"},
    ],
})


def dgt_code(body: str) -> str:
    g, key = 0, "Test"
    for i, ch in enumerate(body):
        g = ((g ^ (31 * (ord(key[i % len(key)]) + ord(ch)))) + 2**31) % 2**32 - 2**31
    return base64.b64encode(struct.pack("<i", g)).decode()


HARNESS = """
var sent = [], clickHandlers = [];
global.window = {};
global.location = {pathname: PATHNAME};
global.document = {addEventListener: function (type, fn) { if (type === 'click') { clickHandlers.push(fn); } }};
global.btoa = function (s) { return Buffer.from(s, 'binary').toString('base64'); };
global.XMLHttpRequest = function () { this.h = []; };
XMLHttpRequest.prototype.open = function (m, u) { this.url = u; };
XMLHttpRequest.prototype.setRequestHeader = function (n, v) { this.h.push([n, v]); };
XMLHttpRequest.prototype.send = function (b) { sent.push({url: this.url, headers: this.h, body: b}); };
new Function(CAPTURE).apply(null, []);
var steps = STEPS;
steps.forEach(function (s) {
    if (s.drop !== undefined) { new Function(SET_DROP).apply(null, [s.drop]); }
    if (s.click) { clickHandlers.forEach(function (fn) { fn({isTrusted: s.click.trusted, target: {closest: function () { return s.click.inside ? {} : null; }}}); }); }
    if (s.path) { location.pathname = s.path; }
    if (s.send) {
        var x = new XMLHttpRequest();
        x.open('POST', s.send.url);
        x.setRequestHeader('Authorization', 'Bearer x');
        x.setRequestHeader('X-DGT-CODE', 'orig');
        x.send(s.send.body);
    }
});
console.log(JSON.stringify({sent: sent, list: window.__coretaxList || null, drop: window.__coretaxListDrop || null}));
"""


def run(steps, pathname=PATH):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = (
        HARNESS.replace("CAPTURE", json.dumps(list_capture.CAPTURE_SCRIPT))
        .replace("SET_DROP", json.dumps(list_capture.SET_DROP_SCRIPT))
        .replace("PATHNAME", json.dumps(pathname))
        .replace("STEPS", json.dumps(steps))
    )
    result = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def props(body):
    return [f["PropertyName"] for f in json.loads(body)["Filters"]]


def dgt_headers(request):
    return [v for n, v in request["headers"] if n.lower() == "x-dgt-code"]


def test_drop_removes_filters_and_recomputes_the_code():
    out = run([{"drop": ["TaxInvoicePeriod", "TaxInvoiceYear"]}, {"send": {"url": LIST_URL, "body": BODY}}])

    [request] = out["sent"]
    assert props(request["body"]) == ["TaxInvoiceDate"]
    assert dgt_headers(request) == [dgt_code(request["body"])]
    assert out["list"] == {"url": LIST_URL, "body": request["body"]}


def test_without_drop_the_request_is_unchanged():
    out = run([{"send": {"url": LIST_URL, "body": BODY}}])

    [request] = out["sent"]
    assert request["body"] == BODY
    assert dgt_headers(request) == ["orig"]
    assert out["list"]["body"] == BODY


def test_nothing_to_drop_keeps_the_original_code():
    body = json.dumps({"Filters": [{"PropertyName": "TaxInvoiceDate", "Value": ["a", "b"]}]})
    out = run([{"drop": ["TaxInvoicePeriod"]}, {"send": {"url": LIST_URL, "body": body}}])

    [request] = out["sent"]
    assert request["body"] == body
    assert dgt_headers(request) == ["orig"]


def test_drop_only_applies_on_the_page_it_was_set_for():
    out = run([
        {"drop": ["TaxInvoicePeriod"]},
        {"path": "/e-invoice-portal/id-ID/input-tax"},
        {"send": {"url": LIST_URL.replace("outputinvoice", "inputinvoice"), "body": BODY}},
    ])

    [request] = out["sent"]
    assert request["body"] == BODY


def test_other_requests_are_untouched():
    url = "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/submit-list"
    out = run([{"drop": ["TaxInvoicePeriod"]}, {"send": {"url": url, "body": BODY}}])

    [request] = out["sent"]
    assert request["body"] == BODY
    assert dgt_headers(request) == ["orig"]
    assert out["list"] is None


def test_a_users_own_filter_click_ends_the_drop():
    out = run([
        {"drop": ["TaxInvoicePeriod"]},
        {"click": {"trusted": False, "inside": True}},
        {"click": {"trusted": True, "inside": False}},
    ])
    assert out["drop"] is not None

    out = run([{"drop": ["TaxInvoicePeriod"]}, {"click": {"trusted": True, "inside": True}}])
    assert out["drop"] is None


def test_drop_none_clears_it():
    out = run([{"drop": ["TaxInvoicePeriod"]}, {"drop": None}, {"send": {"url": LIST_URL, "body": BODY}}])

    assert out["sent"][0]["body"] == BODY
