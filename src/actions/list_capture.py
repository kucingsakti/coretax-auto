"""Page hook on CoreTax's invoice list requests: records them and drops default filters.

The hook wraps XMLHttpRequest once per page. For each list request of an
e-Faktur invoice menu it records {url, body} in window.__coretaxList, which the
API download path replays (see pdf_api), and the headers of every e-Faktur API
request in window.__coretaxAuth. Headers never leave the page.

Since 2026-12-18 CoreTax adds "Filter bawaan" to a list request for the filter
fields the panel leaves empty: the current Masa Pajak and Tahun, and on Pajak
Keluaran also Status Faktur (checked live). A filter set to "Semua" therefore
cannot be expressed in the panel. SET_DROP_SCRIPT names PropertyNames to remove
from the list requests of the current page; the hook removes them, recomputes
X-DGT-CODE for the new body and records the body that was sent. A trusted
(user's own) click in the filter panel or the filter chips ends the drop, so a
user who filters by hand afterwards gets what CoreTax shows.
"""

# CoreTax's request interceptor adds X-DGT-CODE (an int32 hash of the JSON text,
# key "Test", base64 little-endian) to every POST.
DGT_JS = """
    var dgtCode = function (text) {
        var g = new Int32Array(1), key = 'Test';
        for (var i = 0; i < text.length; i++) {
            g[0] ^= 31 * (key.charCodeAt(i % key.length) + text.charCodeAt(i));
        }
        var bytes = new Uint8Array(4);
        new DataView(bytes.buffer).setInt32(0, g[0], true);
        return btoa(String.fromCharCode.apply(null, bytes));
    };
"""

LIST_URL_PATTERN = r"\/(outputinvoice|inputinvoice|outputreturn|inputreturn)\/list(\?|$)"

# Hooks XMLHttpRequest once; every call also forgets the last captured list request,
# so a list from another menu is never reused.
CAPTURE_SCRIPT = DGT_JS + """
    window.__coretaxList = null;
    if (window.__coretaxPdfCapture) { return; }
    window.__coretaxPdfCapture = true;
    window.__coretaxAuthStamp = window.__coretaxAuthStamp || 0;
    var LIST = /%s/;
    var dropFilters = function (text) {
        var d = window.__coretaxListDrop;
        if (!d || d.path !== location.pathname || !d.props || !d.props.length) { return text; }
        var body;
        try { body = JSON.parse(text); } catch (e) { return text; }
        if (!body || !Array.isArray(body.Filters)) { return text; }
        var kept = body.Filters.filter(function (f) { return d.props.indexOf(f.PropertyName) === -1; });
        if (kept.length === body.Filters.length) { return text; }
        body.Filters = kept;
        return JSON.stringify(body);
    };
    document.addEventListener('click', function (e) {
        var t = e.target;
        if (e.isTrusted && t && t.closest && t.closest('nui-grid-filter-panel, .ng-chips')) {
            window.__coretaxListDrop = null;
        }
    }, true);
    var proto = XMLHttpRequest.prototype;
    var open = proto.open, setHeader = proto.setRequestHeader, send = proto.send;
    proto.open = function (method, url) {
        this.__coretaxUrl = String(url);
        this.__coretaxHeaders = {};
        this.__coretaxDgt = undefined;
        return open.apply(this, arguments);
    };
    proto.setRequestHeader = function (name, value) {
        if (this.__coretaxHeaders) { this.__coretaxHeaders[name] = value; }
        // A list request's code is set in send(), once its body is final
        if (!this.__coretaxReplay && String(name).toLowerCase() === 'x-dgt-code'
                && LIST.test(this.__coretaxUrl || '')) {
            this.__coretaxDgt = value;
            return;
        }
        return setHeader.apply(this, arguments);
    };
    proto.send = function (body) {
        var url = this.__coretaxUrl || '';
        var headers = this.__coretaxHeaders;
        if (!this.__coretaxReplay && LIST.test(url) && typeof body === 'string') {
            var sent = dropFilters(body);
            if (this.__coretaxDgt !== undefined) {
                setHeader.call(this, 'X-DGT-CODE', sent === body ? this.__coretaxDgt : dgtCode(sent));
            }
            body = sent;
        }
        if (!this.__coretaxReplay && url.indexOf('/einvoiceportal/api/') !== -1
                && headers && headers['Authorization']) {
            window.__coretaxAuthStamp += 1;
            window.__coretaxAuth = {headers: headers, stamp: window.__coretaxAuthStamp};
            if (LIST.test(url) && typeof body === 'string') {
                window.__coretaxList = {url: url, body: body};
            }
        }
        return send.call(this, body);
    };
""" % LIST_URL_PATTERN

# The captured list request without its headers, or null
CAPTURED_SCRIPT = """
    var c = window.__coretaxList;
    if (!c) { return null; }
    try { return {url: c.url, body: JSON.parse(c.body)}; } catch (e) { return null; }
"""

# arguments[0]: PropertyNames to drop from the list requests of the current page, or null
SET_DROP_SCRIPT = """
    var props = arguments[0];
    window.__coretaxListDrop = props && props.length ? {path: location.pathname, props: props} : null;
"""
