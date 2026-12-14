"""NIK/NPWP lookup through CoreTax search/getTaxpayerDetail, inside the browser session.

The endpoint, its answer and the reasons for using it are described in
docs/superpowers/specs/2026-12-14-cek-nik-npwp-api-design.md.

The page keeps the headers of its own registrationportal request and replays them;
the token never leaves the page. Only {id, name, status_wp} of each found taxpayer
come back to Python: the rest of the answer (contact details, address, family) is
dropped inside the page.
"""
import time
from typing import Callable, Optional

BATCH_SIZE = 500  # IDs per request: ~0.16 s each; above 1000 the time grows faster than the count
BATCH_DELAY = 0.2  # seconds between requests (10 x 500 back-to-back were answered without throttling)
AUTH_TIMEOUT = 15.0  # seconds to wait for the page's own registrationportal request
AUTH_POLL = 0.5
SCRIPT_TIMEOUT = 60  # seconds for one lookup request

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

    @staticmethod
    def failed(result: Optional[dict]) -> bool:
        return not result or result.get("status") != 200 or bool(result.get("error"))
