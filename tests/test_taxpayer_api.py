"""Tests for the CoreTax taxpayer lookup (search/getTaxpayerDetail) run inside the page.

Spec: docs/superpowers/specs/2026-12-14-cek-nik-npwp-api-design.md. All IDs are synthetic.
"""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

import src.actions.taxpayer_api as tp_mod
from src.actions.taxpayer_api import CAPTURE_SCRIPT, LOOKUP_SCRIPT, TaxpayerApi

ID_A = "3201234567890123"
ID_B = "3201234567890124"


# --- Python side -------------------------------------------------------------

def test_batch_size_and_delay_match_measured_sweet_spot():
    # measured 2026-12-14: 500 IDs answer in ~0.16 s; 10 x 500 back-to-back in 1.1 s
    assert tp_mod.BATCH_SIZE == 500
    assert tp_mod.BATCH_DELAY == 0.2


def test_install_capture_registers_script_for_new_documents():
    d = MagicMock()
    assert TaxpayerApi(d).install_capture() is True
    d.execute_cdp_cmd.assert_called_once_with(
        "Page.addScriptToEvaluateOnNewDocument", {"source": CAPTURE_SCRIPT}
    )


def test_install_capture_false_without_cdp():
    d = MagicMock()
    d.execute_cdp_cmd.side_effect = RuntimeError("no cdp")
    assert TaxpayerApi(d).install_capture() is False


class FakeTime:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_wait_for_auth_times_out(monkeypatch):
    fake = FakeTime()
    monkeypatch.setattr(tp_mod.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(tp_mod.time, "sleep", fake.sleep)
    d = MagicMock()
    d.execute_script.return_value = False
    assert TaxpayerApi(d).wait_for_auth(timeout=3) is False
    assert fake.now >= 3


def test_wait_for_auth_true_once_captured(monkeypatch):
    fake = FakeTime()
    monkeypatch.setattr(tp_mod.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(tp_mod.time, "sleep", fake.sleep)
    d = MagicMock()
    d.execute_script.side_effect = [False, False, True]
    assert TaxpayerApi(d).wait_for_auth(timeout=15) is True


def test_lookup_none_answer_is_failure():
    d = MagicMock()
    d.execute_async_script.return_value = None
    r = TaxpayerApi(d).lookup([ID_A])
    assert TaxpayerApi.failed(r) and r["found"] == []


def test_lookup_passes_ids_and_returns_answer():
    d = MagicMock()
    answer = {"status": 200, "found": [{"id": ID_A, "name": "BUDI", "status_wp": "ACTIVE"}], "error": None}
    d.execute_async_script.return_value = answer
    r = TaxpayerApi(d).lookup([ID_A, ID_B])
    d.execute_async_script.assert_called_once_with(LOOKUP_SCRIPT, [ID_A, ID_B])
    assert r == answer and not TaxpayerApi.failed(r)


def test_failed_on_http_error_or_error_text():
    assert TaxpayerApi.failed({"status": 401, "found": [], "error": None})
    assert TaxpayerApi.failed({"status": 200, "found": [], "error": "Gagal"})
    assert not TaxpayerApi.failed({"status": 200, "found": [], "error": None})


def test_lookup_exception_is_failure():
    from selenium.common.exceptions import TimeoutException
    d = MagicMock()
    d.execute_async_script.side_effect = TimeoutException("script timeout")
    r = TaxpayerApi(d).lookup([ID_A])
    assert TaxpayerApi.failed(r) and r["found"] == [] and r["error"] == "TimeoutException"


def test_wait_for_auth_treats_script_error_as_not_ready(monkeypatch):
    fake = FakeTime()
    monkeypatch.setattr(tp_mod.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(tp_mod.time, "sleep", fake.sleep)
    d = MagicMock()
    d.execute_script.side_effect = [RuntimeError("document unloaded"), True]
    assert TaxpayerApi(d).wait_for_auth(timeout=15) is True


def test_wait_for_auth_returns_at_once_on_stop(monkeypatch):
    fake = FakeTime()
    monkeypatch.setattr(tp_mod.time, "monotonic", fake.monotonic)
    monkeypatch.setattr(tp_mod.time, "sleep", fake.sleep)
    d = MagicMock()
    d.execute_script.return_value = False
    assert TaxpayerApi(d).wait_for_auth(timeout=15, should_stop=lambda: True) is False
    assert fake.now < 1


# --- the page scripts, run in Node with a fake XMLHttpRequest -----------------

NODE_HARNESS = """
const capture = %s;
const lookup = %s;
const cfg = %s;
const requests = [];
class FakeXHR {
  open(m, u) { this._r = {method: m, url: u, headers: {}}; }
  setRequestHeader(k, v) { this._r.headers[k] = v; }
  send(body) {
    this._r.body = body; this._r.replay = !!this.__coretaxRegReplay; requests.push(this._r);
    const resp = cfg.response || {status: 200, body: ''};
    this.status = resp.status;
    this.responseText = typeof resp.body === 'string' ? resp.body : JSON.stringify(resp.body);
    if (this.onloadend) { setImmediate(() => this.onloadend()); }
  }
}
global.XMLHttpRequest = FakeXHR;
global.window = {};
global.location = {origin: 'https://coretaxdjp.pajak.go.id'};
if (cfg.mode === 'capture') {
  new Function(capture)();
  new Function(capture)();  // guarded: a second run must not hook twice
  for (const s of cfg.sends) {
    const x = new XMLHttpRequest();
    x.open('POST', s.url);
    Object.keys(s.headers).forEach(k => x.setRequestHeader(k, s.headers[k]));
    if (s.replay) x.__coretaxRegReplay = true;
    x.send('{}');
  }
  console.log(JSON.stringify({stored: window.__coretaxRegAuth || null}));
} else {
  if (cfg.auth) window.__coretaxRegAuth = cfg.auth;
  new Function(lookup).apply(null, [cfg.ids, (result) => {
    console.log(JSON.stringify({result, requests}));
  }]);
}
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

AUTH = {"Authorization": "Bearer SECRET", "X-DGT-CODE": "x", "Content-Type": "application/json"}


def run_node(tmp_path, cfg):
    harness = tmp_path / "taxpayer.js"
    harness.write_text(NODE_HARNESS % (json.dumps(CAPTURE_SCRIPT), json.dumps(LOOKUP_SCRIPT), json.dumps(cfg)))
    out = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def run_lookup(tmp_path, response, ids=(ID_A, ID_B), auth=AUTH):
    return run_node(tmp_path, {"mode": "lookup", "ids": list(ids), "auth": auth, "response": response})


def ok_body(items):
    return {"IsSuccessful": True, "Message": None, "Payload": {"Payload": items}}


@needs_node
def test_lookup_script_returns_only_id_name_status(tmp_path):
    item = {"UniqueIdentificationNumber": ID_A, "Name": "BUDI", "TaxpayerStatus": "INACTIVE",
            "PrimaryEmailAddress": "budi@example.com", "Address": "JL CONTOH", "IsValid": False}
    out = run_lookup(tmp_path, {"status": 200, "body": ok_body([item])})
    result = out["result"]
    assert result == {"status": 200, "found": [{"id": ID_A, "name": "BUDI", "status_wp": "INACTIVE"}], "error": None}
    dumped = json.dumps(result)
    assert "SECRET" not in dumped and "JL CONTOH" not in dumped and "example.com" not in dumped
    (req,) = out["requests"]
    assert req["method"] == "POST"
    assert req["url"] == "https://coretaxdjp.pajak.go.id/registrationportal/api/search/getTaxpayerDetail"
    assert json.loads(req["body"]) == {"NIKTIN": [ID_A, ID_B]}
    assert req["headers"]["Authorization"] == "Bearer SECRET" and req["replay"] is True


@needs_node
def test_lookup_script_trims_and_defaults_name(tmp_path):
    items = [
        {"UniqueIdentificationNumber": ID_A, "Name": "  BUDI  ", "TaxpayerStatus": "ACTIVE"},
        {"UniqueIdentificationNumber": ID_B},
        {"Name": "TANPA NOMOR", "TaxpayerStatus": "ACTIVE"},
    ]
    found = run_lookup(tmp_path, {"status": 200, "body": ok_body(items)})["result"]["found"]
    assert found == [
        {"id": ID_A, "name": "BUDI", "status_wp": "ACTIVE"},
        {"id": ID_B, "name": "", "status_wp": ""},
    ]


@needs_node
def test_lookup_script_empty_list_is_success(tmp_path):
    result = run_lookup(tmp_path, {"status": 200, "body": ok_body([])})["result"]
    assert result == {"status": 200, "found": [], "error": None}


@needs_node
def test_lookup_script_http_error_is_failure(tmp_path):
    result = run_lookup(tmp_path, {"status": 401, "body": ""})["result"]
    assert result["status"] == 401 and result["found"] == [] and result["error"] == "HTTP 401"


@needs_node
def test_lookup_script_network_error_is_failure(tmp_path):
    result = run_lookup(tmp_path, {"status": 0, "body": ""})["result"]
    assert result["status"] == 0 and result["error"] == "Network error"


@needs_node
def test_lookup_script_unsuccessful_is_failure(tmp_path):
    body = {"IsSuccessful": False, "Message": "Gagal", "Payload": None}
    result = run_lookup(tmp_path, {"status": 200, "body": body})["result"]
    assert result["found"] == [] and result["error"]


@needs_node
def test_lookup_script_unreadable_answer_is_failure(tmp_path):
    for body in ("<html>", {"IsSuccessful": True, "Payload": None}, {"IsSuccessful": True, "Payload": {"Payload": "x"}}):
        result = run_lookup(tmp_path, {"status": 200, "body": body})["result"]
        assert result["status"] == 200 and result["found"] == [] and result["error"], body


@needs_node
def test_lookup_script_without_headers_sends_nothing(tmp_path):
    out = run_lookup(tmp_path, {"status": 200, "body": ok_body([])}, auth=None)
    assert out["result"] == {"status": 0, "found": [], "error": "Header belum tertangkap"}
    assert out["requests"] == []


@needs_node
def test_capture_script_keeps_registration_auth_only(tmp_path):
    reg = "https://coretaxdjp.pajak.go.id/registrationportal/api/generalinformation/view"
    sends = [
        {"url": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list",
         "headers": {"Authorization": "Bearer EINV"}},
        {"url": reg, "headers": {"Content-Type": "application/json"}},
        {"url": reg, "headers": {"Authorization": "Bearer REG", "X-DGT-CODE": "x"}},
        {"url": reg, "headers": {"Authorization": "Bearer REPLAY"}, "replay": True},
    ]
    stored = run_node(tmp_path, {"mode": "capture", "sends": sends})["stored"]
    assert stored == {"Authorization": "Bearer REG", "X-DGT-CODE": "x"}


# --- full names through search/nik -------------------------------------------

from src.actions.taxpayer_api import NAME_CHUNK, NAME_SCRIPT, is_masked


def test_is_masked():
    assert is_masked("BU** SA*****") and is_masked("*")
    assert not is_masked("BUDI SANTOSO") and not is_masked("") and not is_masked(None)


def test_name_chunk_keeps_stop_responsive():
    assert NAME_CHUNK == 25


def test_full_names_passes_ids_and_returns_answer():
    d = MagicMock()
    answer = [{"id": ID_A, "name": "BUDI SANTOSO", "error": None}]
    d.execute_async_script.return_value = answer
    assert TaxpayerApi(d).full_names([ID_A]) == answer
    d.execute_async_script.assert_called_once_with(NAME_SCRIPT, [ID_A])


def test_full_names_exception_fails_every_id():
    from selenium.common.exceptions import TimeoutException
    d = MagicMock()
    d.execute_async_script.side_effect = TimeoutException("script timeout")
    assert TaxpayerApi(d).full_names([ID_A, ID_B]) == [
        {"id": ID_A, "name": "", "error": "TimeoutException"},
        {"id": ID_B, "name": "", "error": "TimeoutException"},
    ]


def test_full_names_bad_answer_fails_every_id():
    d = MagicMock()
    for bad in (None, [], [{"id": ID_A, "name": "X", "error": None}]):
        d.execute_async_script.return_value = bad
        result = TaxpayerApi(d).full_names([ID_A, ID_B])
        assert [r["id"] for r in result] == [ID_A, ID_B] and all(r["error"] for r in result), bad


NAME_HARNESS = """
const script = %s;
const cfg = %s;
const requests = [];
let active = 0, maxActive = 0;
class FakeXHR {
  open(m, u) { this._r = {method: m, url: u, headers: {}}; }
  setRequestHeader(k, v) { this._r.headers[k] = v; }
  send(body) {
    this._r.body = JSON.parse(body); this._r.replay = !!this.__coretaxRegReplay; this._r.timeout = this.timeout || 0; requests.push(this._r);
    active++; maxActive = Math.max(maxActive, active);
    const resp = cfg.responses[this._r.body.nik] || {status: 200, body: {IsSuccessful: true, Payload: null}};
    this.status = resp.status;
    this.responseText = typeof resp.body === 'string' ? resp.body : JSON.stringify(resp.body);
    setImmediate(() => { active--; this.onloadend(); });
  }
}
global.XMLHttpRequest = FakeXHR;
global.window = {};
global.location = {origin: 'https://coretaxdjp.pajak.go.id'};
if (cfg.auth) window.__coretaxRegAuth = cfg.auth;
new Function(script).apply(null, [cfg.ids, (result) => console.log(JSON.stringify({result, requests, maxActive}))]);
"""


def run_names(tmp_path, ids, responses, auth=AUTH):
    harness = tmp_path / "names.js"
    cfg = {"ids": ids, "responses": responses, "auth": auth}
    harness.write_text(NAME_HARNESS % (json.dumps(NAME_SCRIPT), json.dumps(cfg)))
    out = subprocess.run(["node", str(harness)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def nik_body(first_name, **extra):
    payload = {"FirstName": first_name, "IdNumber": "x", "MotherName": "IBU RAHASIA",
               "PhoneNumber": "0812", "Email": "a@example.com"}
    payload.update(extra)
    return {"status": 200, "body": {"IsSuccessful": True, "Payload": payload}}


@needs_node
def test_name_script_returns_only_id_name_error_in_order(tmp_path):
    out = run_names(tmp_path, [ID_A, ID_B], {ID_A: nik_body("  BUDI SANTOSO  "), ID_B: nik_body("SITI")})
    assert out["result"] == [
        {"id": ID_A, "name": "BUDI SANTOSO", "error": None},
        {"id": ID_B, "name": "SITI", "error": None},
    ]
    dumped = json.dumps(out["result"])
    assert "RAHASIA" not in dumped and "example.com" not in dumped and "SECRET" not in dumped
    assert [r["url"] for r in out["requests"]] == ["https://coretaxdjp.pajak.go.id/registrationportal/api/search/nik"] * 2
    assert [r["body"] for r in out["requests"]] == [{"nik": ID_A}, {"nik": ID_B}]
    assert all(r["headers"]["Authorization"] == "Bearer SECRET" and r["replay"] for r in out["requests"])


@needs_node
def test_name_script_sends_one_request_at_a_time(tmp_path):
    ids = ["32012345678901%02d" % i for i in range(6)]
    out = run_names(tmp_path, ids, {i: nik_body("NAMA") for i in ids})
    assert out["maxActive"] == 1 and len(out["requests"]) == 6


@needs_node
def test_name_script_failures_are_per_id(tmp_path):
    ids = ["3201234567890101", "3201234567890102", "3201234567890103", "3201234567890104", "3201234567890105"]
    responses = {
        ids[0]: {"status": 401, "body": ""},
        ids[1]: {"status": 200, "body": {"IsSuccessful": False, "Message": "Gagal", "Payload": None}},
        ids[2]: {"status": 200, "body": {"IsSuccessful": True, "Payload": None}},
        ids[3]: {"status": 200, "body": "<html>"},
        ids[4]: nik_body("ANI"),
    }
    result = run_names(tmp_path, ids, responses)["result"]
    assert [r["error"] is not None for r in result] == [True, True, True, True, False]
    assert result[0]["error"] == "HTTP 401" and result[4] == {"id": ids[4], "name": "ANI", "error": None}
    assert all(r["name"] == "" for r in result[:4])


@needs_node
def test_name_script_without_headers_sends_nothing(tmp_path):
    out = run_names(tmp_path, [ID_A], {}, auth=None)
    assert out["result"] == [{"id": ID_A, "name": "", "error": "Header belum tertangkap"}]
    assert out["requests"] == []


@needs_node
def test_name_script_requests_have_a_timeout(tmp_path):
    out = run_names(tmp_path, [ID_A], {ID_A: nik_body("BUDI")})
    assert out["requests"][0]["timeout"] == 5000


def test_full_names_script_timeout_covers_a_chunk_of_slow_requests():
    d = MagicMock()
    d.execute_async_script.return_value = [{"id": ID_A, "name": "X", "error": None}]
    TaxpayerApi(d).full_names([ID_A])
    d.set_script_timeout.assert_called_once_with(tp_mod.NAME_SCRIPT_TIMEOUT)
    assert tp_mod.NAME_SCRIPT_TIMEOUT >= tp_mod.NAME_CHUNK * tp_mod.NAME_REQUEST_TIMEOUT_MS / 1000
