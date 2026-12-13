"""Invoice details from CoreTax's <menu>/view API and reference-code labels, through the open page.

The view endpoints, their request body, the response fields and the reference data
are described in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md.
Like pdf_api, the scripts replay requests with the headers of CoreTax's own last
request and return payloads only, never the headers.
"""
from src.actions.pdf_api import _POST_JS, SCRIPT_TIMEOUT
from src.core.config import config
from src.models.enums import TaxType
from src.utils.logger import log

DETAIL_BATCH = 40  # view requests per script call
DETAIL_CONCURRENCY = 8  # parallel view requests; 16 was barely faster with higher latency

_CORETAX = "https://coretaxdjp.pajak.go.id/"
_API = _CORETAX + "einvoiceportal/api/"

VIEW_URL_KEYS = {
    TaxType.PAJAK_KELUARAN: ("urls.CORETAX_URL_PK_DETAIL_VIEW", _API + "outputinvoice/view"),
    TaxType.PAJAK_MASUKAN: ("urls.CORETAX_URL_PM_DETAIL_VIEW", _API + "inputinvoice/view"),
    TaxType.RETUR_PAJAK_KELUARAN: ("urls.CORETAX_URL_RPK_DETAIL_VIEW", _API + "outputreturn/view"),
    TaxType.RETUR_PAJAK_MASUKAN: ("urls.CORETAX_URL_RPM_DETAIL_VIEW", _API + "inputreturn/view"),
}

REFERENCE_TYPES = (
    "TRANSACTION_CODE",
    "EINVOICE_UNIT_MEASUREMENT",
    "MONTH",
    "E_INVOICE_TYPE",
    "E_INVOICE_IDENTIFICATION",
    "E_INVOICE_STATUS",
    "FACILITY_STAMP",
    "E_ADDITIONAL_INFO",
    "EINVOICE_CREDITABLE_YES",
    "EINVOICE_CREDITABLE_NO",
)
REFERENCE_URL = "https://coretaxdjp.pajak.go.id/referencedata/api/currentreferencedata/id-ID/"


def view_url(tax_type: TaxType) -> str:
    """The view endpoint of a tax type's menu; unknown types use Pajak Keluaran.

    The replay carries the bearer token, so a configured URL outside CoreTax is ignored.
    """
    key, default = VIEW_URL_KEYS.get(tax_type, VIEW_URL_KEYS[TaxType.PAJAK_KELUARAN])
    configured = config.get(key)
    if not configured:
        return default
    if not str(configured).startswith(_CORETAX):
        log.warning(f"{key} bukan alamat CoreTax, memakai {default}")
        return default
    return configured


# arguments: url, request bodies, concurrency. Returns one {status, payload, error} per body, in order.
VIEW_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var url = arguments[0], bodies = arguments[1], limit = arguments[2];
    var results = new Array(bodies.length), next = 0, active = 0, ended = 0;
    if (!bodies.length) { finish([]); return; }
    var fail = function (status, error) { return {status: status, payload: null, error: error}; };
    var judge = function (x) {
        if (x.status !== 200) { return fail(x.status, x.status ? 'HTTP ' + x.status : 'Network error'); }
        var j;
        try { j = JSON.parse(x.responseText); } catch (e) { return fail(200, 'Jawaban tidak terbaca'); }
        if (!j) { return fail(200, 'Jawaban tidak terbaca'); }
        if (j.IsSuccessful !== true) { return fail(200, j.Message || 'Gagal di server'); }
        if (!j.Payload) { return fail(200, 'Detail tidak lengkap'); }
        delete j.Payload.FormData;  // the same data as FormDataObj, as a string
        return {status: 200, payload: j.Payload, error: null};
    };
    // Every request must end, or the batch never finishes.
    var outcome = function (x) {
        try { return judge(x); } catch (e) { return fail(x.status || 0, 'Jawaban tidak terbaca'); }
    };
    var pump = function () {
        while (active < limit && next < bodies.length) {
            (function (i) {
                active += 1;
                post(url, bodies[i], function (x) {
                    results[i] = outcome(x);
                    active -= 1;
                    ended += 1;
                    if (ended === bodies.length) { finish(results); } else { pump(); }
                });
            })(next);
            next += 1;
        }
    };
    pump();
"""

# argument: the full GET URL. Reference data needs no token. Returns {status, codes: {Code: CodeDescription}}.
REFERENCE_SCRIPT = """
    var finish = arguments[arguments.length - 1];
    var x = new XMLHttpRequest();
    x.open('GET', arguments[0]);
    x.setRequestHeader('Content-Type', 'application/json');
    x.setRequestHeader('Accept', 'application/json');
    x.onloadend = function () {
        var codes = {};
        try {
            var j = JSON.parse(x.responseText);
            ((j && j.Payload) || []).forEach(function (t) {
                (t.Details || []).forEach(function (d) { codes[d.Code] = d.CodeDescription; });
            });
        } catch (e) { codes = {}; }
        finish({status: x.status, codes: codes});
    };
    x.send();
"""


class CoreTaxDetailApi:
    """Fetches invoice details and code labels with the session of the open CoreTax page."""

    def __init__(self, driver):
        self.driver = driver

    def view(self, url: str, bodies: list) -> list:
        """One {"status", "payload", "error"} per request body, in order."""
        self.driver.set_script_timeout(SCRIPT_TIMEOUT)
        return self.driver.execute_async_script(VIEW_SCRIPT, url, bodies, DETAIL_CONCURRENCY)

    def codes(self) -> dict:
        """{code: label} of the reference types the detail rows use; {} when not loaded."""
        self.driver.set_script_timeout(SCRIPT_TIMEOUT)
        answer = self.driver.execute_async_script(REFERENCE_SCRIPT, REFERENCE_URL + ",".join(REFERENCE_TYPES))
        if not answer or answer.get("status") != 200:
            return {}
        return answer.get("codes") or {}
