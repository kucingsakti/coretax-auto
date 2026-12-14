"""NIK/NPWP lookup through CoreTax search/getTaxpayerDetail, inside the browser session.

The endpoint, its answer and the reasons for using it are described in
docs/superpowers/specs/2026-12-14-cek-nik-npwp-api-design.md.

The page keeps the headers of its own registrationportal request and replays them;
the token never leaves the page. Only {id, name, status_wp} of each found taxpayer
come back to Python: the rest of the answer (contact details, address, family) is
dropped inside the page.

getTaxpayerDetail masks the names of individuals with "*". Their full name comes
from search/nik (FirstName, as CoreTax's own pages use it), one ID per request;
only {id, name, error} come back from that call.
"""
import time
from typing import Callable, Optional

BATCH_SIZE = 500  # IDs per request: ~0.16 s each; above 1000 the time grows faster than the count
BATCH_DELAY = 0.2  # seconds between requests (10 x 500 back-to-back were answered without throttling)
AUTH_TIMEOUT = 15.0  # seconds to wait for the page's own registrationportal request
AUTH_POLL = 0.5
SCRIPT_TIMEOUT = 60  # seconds for one lookup request
NAME_CHUNK = 25  # IDs per search/nik script call (~50 ms each, sent one after another)
NAME_REQUEST_TIMEOUT_MS = 5000  # one search/nik request; a hung request ends as an error
NAME_SCRIPT_TIMEOUT = NAME_CHUNK * NAME_REQUEST_TIMEOUT_MS // 1000 + 15  # seconds for one call

# Registered for every new document (CDP), so the requests the e-Bupot page sends
# while it loads are seen. Replays made by LOOKUP_SCRIPT are never captured.
CAPTURE_SCRIPT = """
(function () {
    if (window.__coretaxRegCapture) { return; }
    window.__coretaxRegCapture = true;
    var proto = XMLHttpRequest.prototype;
    var open = proto.open, setHeader = proto.setRequestHeader, send = proto.send;
    proto.open = function (method, url) {
        this.__coretaxRegUrl = String(url);
        this.__coretaxRegHeaders = {};
        return open.apply(this, arguments);
    };
    proto.setRequestHeader = function (name, value) {
        if (this.__coretaxRegHeaders) { this.__coretaxRegHeaders[name] = value; }
        return setHeader.apply(this, arguments);
    };
    proto.send = function () {
        var url = this.__coretaxRegUrl || '';
        var headers = this.__coretaxRegHeaders;
        if (!this.__coretaxRegReplay && url.indexOf('/registrationportal/api/') !== -1
                && headers && headers['Authorization']) {
            window.__coretaxRegAuth = headers;
        }
        return send.apply(this, arguments);
    };
})();
"""

HAS_AUTH_SCRIPT = "return !!window.__coretaxRegAuth;"

# argument: list of IDs. Returns {status, found: [{id, name, status_wp}], error}.
LOOKUP_SCRIPT = """
    var finish = arguments[arguments.length - 1];
    var ids = arguments[0];
    var headers = window.__coretaxRegAuth;
    if (!headers) { finish({status: 0, found: [], error: 'Header belum tertangkap'}); return; }
    var judge = function (x) {
        if (x.status !== 200) {
            return {status: x.status, found: [], error: x.status ? 'HTTP ' + x.status : 'Network error'};
        }
        var j;
        try { j = JSON.parse(x.responseText); } catch (e) { return {status: 200, found: [], error: 'Jawaban tidak terbaca'}; }
        if (!j || j.IsSuccessful !== true) {
            return {status: 200, found: [], error: (j && j.Message) || 'Gagal di server'};
        }
        var list = j.Payload && j.Payload.Payload;
        if (!Array.isArray(list)) { return {status: 200, found: [], error: 'Jawaban tidak lengkap'}; }
        var found = [];
        list.forEach(function (it) {
            var id = String((it && it.UniqueIdentificationNumber) || '');
            if (!id) { return; }
            found.push({id: id, name: String(it.Name || '').trim(), status_wp: String(it.TaxpayerStatus || '')});
        });
        return {status: 200, found: found, error: null};
    };
    try {
        var x = new XMLHttpRequest();
        x.__coretaxRegReplay = true;
        x.open('POST', location.origin + '/registrationportal/api/search/getTaxpayerDetail');
        Object.keys(headers).forEach(function (k) { x.setRequestHeader(k, headers[k]); });
        x.onloadend = function () {
            var result;
            try { result = judge(x); } catch (e) { result = {status: x.status || 0, found: [], error: 'Jawaban tidak terbaca'}; }
            finish(result);
        };
        x.send(JSON.stringify({NIKTIN: ids}));
    } catch (e) {
        finish({status: 0, found: [], error: 'Permintaan gagal dikirim'});
    }
"""


# argument: list of IDs. search/nik one ID at a time (parallel requests were not
# faster when measured). Returns [{id, name, error}] in the order of the IDs.
NAME_SCRIPT = """
    var finish = arguments[arguments.length - 1];
    var ids = arguments[0];
    var headers = window.__coretaxRegAuth;
    var results = [];
    if (!headers) {
        ids.forEach(function (id) { results.push({id: id, name: '', error: 'Header belum tertangkap'}); });
        finish(results);
        return;
    }
    var judge = function (id, x) {
        if (x.status !== 200) {
            return {id: id, name: '', error: x.status ? 'HTTP ' + x.status : 'Network error'};
        }
        var j;
        try { j = JSON.parse(x.responseText); } catch (e) { return {id: id, name: '', error: 'Jawaban tidak terbaca'}; }
        if (!j || j.IsSuccessful !== true) { return {id: id, name: '', error: (j && j.Message) || 'Gagal di server'}; }
        var name = String((j.Payload && j.Payload.FirstName) || '').trim();
        if (!name) { return {id: id, name: '', error: 'Nama tidak ada'}; }
        return {id: id, name: name, error: null};
    };
    var next = function (i) {
        if (i >= ids.length) { finish(results); return; }
        var id = ids[i];
        try {
            var x = new XMLHttpRequest();
            x.__coretaxRegReplay = true;
            x.open('POST', location.origin + '/registrationportal/api/search/nik');
            x.timeout = __TIMEOUT_MS__;
            Object.keys(headers).forEach(function (k) { x.setRequestHeader(k, headers[k]); });
            x.onloadend = function () {
                var r;
                try { r = judge(id, x); } catch (e) { r = {id: id, name: '', error: 'Jawaban tidak terbaca'}; }
                results.push(r);
                next(i + 1);
            };
            x.send(JSON.stringify({nik: id}));
        } catch (e) {
            results.push({id: id, name: '', error: 'Permintaan gagal dikirim'});
            next(i + 1);
        }
    };
    next(0);
""".replace("__TIMEOUT_MS__", str(NAME_REQUEST_TIMEOUT_MS))


def is_masked(name: Optional[str]) -> bool:
    """True for a name CoreTax censored with "*"."""
    return "*" in (name or "")


class TaxpayerApi:
    """Looks up NIK/NPWP numbers with the session of the open CoreTax page."""

    def __init__(self, driver):
        self.driver = driver

    def install_capture(self) -> bool:
        """Capture registrationportal headers on every page opened from now on."""
        try:
            self.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": CAPTURE_SCRIPT})
            return True
        except Exception:
            return False

    def has_auth(self) -> bool:
        """True once headers were captured; False also while the page cannot run scripts."""
        try:
            return bool(self.driver.execute_script(HAS_AUTH_SCRIPT))
        except Exception:
            return False

    def wait_for_auth(self, timeout: float = AUTH_TIMEOUT,
                      should_stop: Optional[Callable[[], bool]] = None) -> bool:
        """True once the page has sent a registrationportal request with a token.

        False after `timeout` seconds, or at once when `should_stop()` is True.
        """
        deadline = time.monotonic() + timeout
        while True:
            if should_stop is not None and should_stop():
                return False
            if self.has_auth():
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(AUTH_POLL)

    def lookup(self, ids: list) -> dict:
        """{"status", "found": [{"id", "name", "status_wp"}], "error"} for one request."""
        try:
            self.driver.set_script_timeout(SCRIPT_TIMEOUT)
            answer = self.driver.execute_async_script(LOOKUP_SCRIPT, ids)
        except Exception as e:  # script timeout, page unloaded by a redirect, ...
            return {"status": 0, "found": [], "error": type(e).__name__}
        if not answer:
            return {"status": 0, "found": [], "error": "Tidak ada jawaban"}
        return answer

    def full_names(self, ids: list) -> list:
        """One {"id", "name", "error"} per ID, in order, from search/nik.

        Every ID gets an error when the script fails or answers out of shape.
        """
        try:
            self.driver.set_script_timeout(NAME_SCRIPT_TIMEOUT)
            answer = self.driver.execute_async_script(NAME_SCRIPT, ids)
        except Exception as e:  # script timeout, page unloaded by a redirect, ...
            return [{"id": i, "name": "", "error": type(e).__name__} for i in ids]
        if not isinstance(answer, list) or [a.get("id") for a in answer if isinstance(a, dict)] != list(ids):
            return [{"id": i, "name": "", "error": "Tidak ada jawaban"} for i in ids]
        return answer

    @staticmethod
    def failed(result: Optional[dict]) -> bool:
        return not result or result.get("status") != 200 or bool(result.get("error"))
