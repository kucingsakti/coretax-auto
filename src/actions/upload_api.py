"""Upload Faktur (submit and sign) through the CoreTax API of the logged-in page.

The endpoints, bodies and claims are described in
docs/superpowers/specs/2026-12-17-upload-faktur-design.md.

Like pdf_api, these scripts replay the headers of CoreTax's own latest request and
keep them in the page. The signer password is passed as a script argument only;
no script returns it, and no script returns a header or the token.
"""
from typing import Optional

from src.actions.pdf_api import _POST_JS, SCRIPT_TIMEOUT

# arguments: first, rows, statuses (a list, or null for every status).
# Returns {status, records}; status 0 means no usable answer.
FETCH_PAGE_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var c = window.__coretaxList;
    if (!c) { finish({status: 0, records: []}); return; }
    var body = JSON.parse(c.body);
    body.First = arguments[0];
    body.Rows = arguments[1];
    var statuses = arguments[2];
    var filters = (body.Filters || []).filter(function (f) { return f.PropertyName !== 'TaxInvoiceStatus'; });
    if (statuses) {
        filters.push({AsString: false, CaseSensitive: true, MatchMode: 'contains',
                      PropertyName: 'TaxInvoiceStatus', Value: statuses});
    }
    body.Filters = filters;
    post(c.url, body, function (x) {
        if (x.status !== 200) { finish({status: x.status, records: []}); return; }
        try {
            var j = JSON.parse(x.responseText);
            if (j.IsSuccessful === false) { finish({status: 0, records: []}); return; }
            finish({status: 200, records: (j.Payload && j.Payload.Data) || []});
        } catch (e) { finish({status: 0, records: []}); }
    });
"""

# Reads the claims of the page's token and lists the signer's digital certificates.
# Returns {status, signer_id, signed_taxpayer_id, providers: [{Code, CodeDescription}], error,
# vat_status: whether the page holds the VAT status submit-list sends}.
SIGNER_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var fail = function (status, error) {
        finish({status: status, signer_id: null, signed_taxpayer_id: null, providers: [], error: error,
                vat_status: false});
    };
    var auth = window.__coretaxAuth;
    var bearer = auth && auth.headers && auth.headers['Authorization'];
    if (!bearer) { fail(0, 'Sesi CoreTax belum tertangkap'); return; }
    var claims;
    try {
        var part = String(bearer).replace(/^Bearer\\s+/i, '').split('.')[1];
        part = part.replace(/-/g, '+').replace(/_/g, '/');
        while (part.length % 4) { part += '='; }
        claims = JSON.parse(decodeURIComponent(escape(atob(part))));
    } catch (e) { fail(0, 'Token CoreTax tidak terbaca'); return; }
    var impersonating = String(claims.Impersonating).toLowerCase() === 'true';
    var signer = impersonating ? claims.RepresentativeTin : claims.user_name;
    var taxpayer = impersonating ? claims.RepresentativeId : claims.taxpayer_id;
    if (!signer || !taxpayer) { fail(0, 'Data penanda tangan tidak ada di token CoreTax'); return; }
    var url = location.origin + '/registrationportal/api/DigitalCertificate/digitalCertificateList';
    post(url, {SignerId: signer}, function (x) {
        if (x.status !== 200) { fail(x.status, 'HTTP ' + x.status); return; }
        try {
            var j = JSON.parse(x.responseText);
            var list = (j && j.IsSuccessful !== false && j.Payload) || [];
            finish({
                status: 200, signer_id: signer, signed_taxpayer_id: taxpayer,
                providers: list.map(function (p) { return {Code: p.Code, CodeDescription: p.CodeDescription}; }),
                error: j && j.IsSuccessful === false ? (j.Message || 'Gagal di server') : null,
                vat_status: !!sessionStorage.getItem('vatStatus')
            });
        } catch (e) { fail(0, 'Jawaban tidak terbaca'); }
    });
"""

# arguments: nik, password. Returns {status, ok, message}; status 0 means no usable answer.
VALIDATE_SIGN_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var url = location.origin + '/documentmanagementportal/api/documentOutbound/validate-sign';
    var body = {Nik: arguments[0], Passphrase: arguments[1]};
    post(url, body, function (x) {
        var j = null;
        try { j = JSON.parse(x.responseText); } catch (e) { j = null; }
        if (x.status !== 200 || !j) { finish({status: x.status === 200 ? 0 : x.status, ok: false, message: ''}); return; }
        var p = j.Payload || {};
        finish({status: 200, ok: p.KodeResponse === 1 || p.KodeResponse === '1',
                message: String(p.ErrMessage || j.Message || '')});
    });
"""

# arguments: record ids, sign parameter, signed taxpayer id, represented taxpayer id
# (TaxpayerAggregateIdentifier, which CoreTax's interceptor adds to every POST body;
# without it submit-list answers 401).
# Returns {status, ok, message}; status 0 means no readable answer, status -1 that nothing
# was sent because the page holds no VAT status or no taxpayer id was given.
SUBMIT_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var s = arguments[1] || {};
    var vat = sessionStorage.getItem('vatStatus');
    var taxpayer = arguments[3];
    if (!vat || !taxpayer) { finish({status: -1, ok: false, message: ''}); return; }
    var url = location.origin + '/einvoiceportal/api/outputinvoice/submit-list';
    var body = {
        RecordIds: arguments[0],
        EinvoiceVATStatus: vat,
        SignParameter: {Type: '02', Provider: s.Provider, SignerID: s.SignerID, SignerPassword: s.SignerPassword},
        SignedTaxpayerAggregateIdentifier: arguments[2],
        TaxpayerAggregateIdentifier: taxpayer
    };
    post(url, body, function (x) {
        var j = null;
        try { j = JSON.parse(x.responseText); } catch (e) { j = null; }
        var message = j ? String(j.Message || '') : '';
        if (x.status !== 200 || !j) { finish({status: x.status === 200 ? 0 : x.status, ok: false, message: message}); return; }
        finish({status: 200, ok: j.IsSuccessful === true, message: message});
    });
"""


class CoreTaxUploadApi:
    """Lists, checks the signer and submits Pajak Keluaran invoices with the open page's session."""

    def __init__(self, driver):
        self.driver = driver

    def _run_async(self, script, *args):
        self.driver.set_script_timeout(SCRIPT_TIMEOUT)
        return self.driver.execute_async_script(script, *args)

    def fetch_page(self, first: int, rows: int, statuses: Optional[list]) -> dict:
        """{"status", "records"} of the captured list request with its status filter replaced."""
        return self._run_async(FETCH_PAGE_SCRIPT, first, rows, statuses)

    def signer(self) -> dict:
        """{"status", "signer_id", "signed_taxpayer_id", "providers", "error"} of the logged-in session."""
        return self._run_async(SIGNER_SCRIPT)

    def validate_sign(self, nik: str, password: str) -> dict:
        """{"status", "ok", "message"}: whether CoreTax accepts the signer password."""
        return self._run_async(VALIDATE_SIGN_SCRIPT, nik, password)

    def submit(self, record_ids: list, sign_parameter: dict, signed_taxpayer_id: str, taxpayer_id: str) -> dict:
        """{"status", "ok", "message"} of one submit-list request (upload and sign)."""
        return self._run_async(SUBMIT_SCRIPT, record_ids, sign_parameter, signed_taxpayer_id, taxpayer_id)
