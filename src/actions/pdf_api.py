"""Tax invoice PDFs straight from the CoreTax e-Faktur API, through the browser session.

The list and download endpoints, their request bodies and the record fields are
described in docs/superpowers/specs/2026-12-13-download-pdf-api-design.md.
"""
import re
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

from src.actions.invoice_filters import REFRESH_SCRIPT
from src.models.enums import TaxType


class PdfMenu(NamedTuple):
    list_path: str  # under /einvoiceportal/api/
    menu_type: str  # EInvoiceMenuType of the download request
    letter_field: str  # record field sent as LetterNumber
    name_field: str  # counterparty name in the file name
    folder: str  # folder under data/pdf
    prefix: str  # file name prefix


PDF_MENUS = {
    TaxType.PAJAK_KELUARAN: PdfMenu(
        "outputinvoice/list", "Outgoing", "TaxInvoiceNumber", "BuyerTaxpayerNameClear",
        "pajak_keluaran", "pk",
    ),
    TaxType.PAJAK_MASUKAN: PdfMenu(
        "inputinvoice/list", "Input", "TaxInvoiceNumber", "SellerTaxpayerName",
        "pajak_masukan", "pm",
    ),
    TaxType.RETUR_PAJAK_KELUARAN: PdfMenu(
        "outputreturn/list", "OutgoingReturn", "ReturnNumber", "BuyerTaxpayerNameClear",
        "retur_pajak_keluaran", "rpk",
    ),
    TaxType.RETUR_PAJAK_MASUKAN: PdfMenu(
        "inputreturn/list", "InputReturn", "ReturnNumber", "SellerTaxpayerName",
        "retur_pajak_masukan", "rpm",
    ),
}

# Characters of a free-text file name component. Pajak Masukan references can hold
# 200+ characters, which pushed paths past Windows' 260-character limit.
NAME_MAX = 50
REFERENCE_MAX = 50
RECORD_ID_CHARS = 12  # stands in for the invoice number of a record that has none (a draft)
NO_DATE_FOLDER = "tanpa-tanggal"
UNKNOWN = "unknown"


def menu_for(tax_type: TaxType) -> PdfMenu:
    """The PDF menu of a tax type; unknown types use Pajak Keluaran, like the old prefix default."""
    return PDF_MENUS.get(tax_type, PDF_MENUS[TaxType.PAJAK_KELUARAN])


def sanitize_part(text: Optional[str]) -> str:
    """One file name component: no characters Windows forbids, single underscores for spaces."""
    if not text:
        return UNKNOWN
    sanitized = re.sub(r'[<>:"/\\|?*]', "_", str(text))
    sanitized = sanitized.replace("\n", " ").replace("\r", "").strip()
    sanitized = re.sub(r"[\s_]+", "_", sanitized).strip("_")
    return sanitized or UNKNOWN


def capped_part(text: Optional[str], limit: int) -> str:
    """sanitize_part cut to `limit` characters."""
    return sanitize_part(text)[:limit].rstrip("_") or UNKNOWN


def _parse_date(text: Optional[str]) -> Optional[datetime]:
    """Date part of an API timestamp (YYYY-MM-DD...) or a table cell (dd-mm-yyyy), as written."""
    if not text:
        return None
    text = str(text).strip()
    for value, fmt in ((text[:10], "%Y-%m-%d"), (text[:10], "%d-%m-%Y")):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def date_folder(text: Optional[str]) -> str:
    """YYYY-MM-DD folder for a Tanggal Faktur; the time zone is not converted."""
    parsed = _parse_date(text)
    return parsed.strftime("%Y-%m-%d") if parsed else NO_DATE_FOLDER


def download_body(record: dict, tax_type: TaxType, taxpayer_id: str) -> dict:
    """Request body of DownloadInvoice/download-invoice-document for one list record."""
    menu = menu_for(tax_type)
    updated = record.get("LastUpdatedDate")
    return {
        "EInvoiceRecordIdentifier": record.get("RecordId"),
        "EInvoiceAggregateIdentifier": record.get("AggregateIdentifier"),
        "DocumentAggregateIdentifier": record.get("DocumentFormAggregateIdentifier"),
        "TaxpayerAggregateIdentifier": taxpayer_id,
        "LetterNumber": record.get(menu.letter_field),
        "DocumentDate": updated[:19] if updated else None,
        "EInvoiceMenuType": menu.menu_type,
        "TaxInvoiceStatus": record.get("TaxInvoiceStatus"),
    }


def pdf_target(record: dict, tax_type: TaxType, base_dir: Path) -> Path:
    """Where one record's PDF goes: <base>/<jenis>/<YYYY-MM-DD>/<prefix>-<ref>-<tgl>-<nama>-<nomor>.pdf."""
    menu = menu_for(tax_type)
    parsed = _parse_date(record.get("TaxInvoiceDate"))
    folder = parsed.strftime("%Y-%m-%d") if parsed else NO_DATE_FOLDER
    tanggal = parsed.strftime("%d-%m-%Y") if parsed else UNKNOWN
    is_return = menu.letter_field == "ReturnNumber"
    referensi = capped_part(
        record.get("ReturnNumber") if is_return else record.get("Reference"), REFERENCE_MAX
    )
    nama = capped_part(record.get(menu.name_field), NAME_MAX)
    number = record.get("TaxInvoiceNumber")
    nomor = sanitize_part(number) if number else capped_part(record.get("RecordId"), RECORD_ID_CHARS)
    return Path(base_dir) / menu.folder / folder / f"{menu.prefix}-{referensi}-{tanggal}-{nama}-{nomor}.pdf"


# --- Page side: the CoreTax API through the logged-in browser ----------------
#
# The bearer token lives only in the page. These scripts keep it there: they copy
# the headers of CoreTax's own requests and replay them, and return records, PDF
# data and status codes to Python, never the headers.

LIST_PAGE_ROWS = 1000  # records per list request (the UI asks for 50; 1000 answers in ~0.6 s)
DOWNLOAD_BATCH = 12  # PDFs per script call
DOWNLOAD_CONCURRENCY = 4  # parallel PDF requests; CoreTax is not faster above this
AUTH_REFRESH_TIMEOUT = 15.0  # seconds to wait for a request with fresh headers
AUTH_POLL = 0.5
SCRIPT_TIMEOUT = 300  # seconds for one async script (a list page or a PDF batch)

# Hooks XMLHttpRequest once; every call also forgets the last captured list request,
# so a list from another menu is never reused.
CAPTURE_SCRIPT = """
    window.__coretaxList = null;
    if (window.__coretaxPdfCapture) { return; }
    window.__coretaxPdfCapture = true;
    window.__coretaxAuthStamp = window.__coretaxAuthStamp || 0;
    var proto = XMLHttpRequest.prototype;
    var open = proto.open, setHeader = proto.setRequestHeader, send = proto.send;
    proto.open = function (method, url) {
        this.__coretaxUrl = String(url);
        this.__coretaxHeaders = {};
        return open.apply(this, arguments);
    };
    proto.setRequestHeader = function (name, value) {
        if (this.__coretaxHeaders) { this.__coretaxHeaders[name] = value; }
        return setHeader.apply(this, arguments);
    };
    proto.send = function (body) {
        var url = this.__coretaxUrl || '';
        var headers = this.__coretaxHeaders;
        if (!this.__coretaxReplay && url.indexOf('/einvoiceportal/api/') !== -1
                && headers && headers['Authorization']) {
            window.__coretaxAuthStamp += 1;
            window.__coretaxAuth = {headers: headers, stamp: window.__coretaxAuthStamp};
            if (/\\/(outputinvoice|inputinvoice|outputreturn|inputreturn)\\/list(\\?|$)/.test(url)
                    && typeof body === 'string') {
                window.__coretaxList = {url: url, body: body};
            }
        }
        return send.apply(this, arguments);
    };
"""

# The captured list request without its headers, or null
CAPTURED_SCRIPT = """
    var c = window.__coretaxList;
    if (!c) { return null; }
    try { return {url: c.url, body: JSON.parse(c.body)}; } catch (e) { return null; }
"""

AUTH_STAMP_SCRIPT = "return window.__coretaxAuth ? window.__coretaxAuth.stamp : 0;"

# POST with the headers of CoreTax's latest request; done(xhr) when it ends.
# CoreTax's request interceptor adds X-DGT-CODE (an int32 hash of the JSON text, key "Test",
# base64 little-endian) to every POST. The server did not check it on 2026-12-17, but the
# copied header is replaced by the hash of the body sent so replays match CoreTax's own.
_POST_JS = """
    var dgtCode = function (text) {
        var g = new Int32Array(1), key = 'Test';
        for (var i = 0; i < text.length; i++) {
            g[0] ^= 31 * (key.charCodeAt(i % key.length) + text.charCodeAt(i));
        }
        var bytes = new Uint8Array(4);
        new DataView(bytes.buffer).setInt32(0, g[0], true);
        return btoa(String.fromCharCode.apply(null, bytes));
    };
    var post = function (url, body, done) {
        var auth = window.__coretaxAuth;
        var headers = auth ? auth.headers : {};
        var text = JSON.stringify(body);
        var x = new XMLHttpRequest();
        x.__coretaxReplay = true;
        x.open('POST', url);
        Object.keys(headers).forEach(function (k) {
            if (k.toLowerCase() !== 'x-dgt-code') { x.setRequestHeader(k, headers[k]); }
        });
        x.setRequestHeader('X-DGT-CODE', dgtCode(text));
        x.onloadend = function () { done(x); };
        x.send(text);
    };
"""

# arguments: first, rows. Returns {status, records}; status 0 means no usable answer.
FETCH_PAGE_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var c = window.__coretaxList;
    if (!c) { finish({status: 0, records: []}); return; }
    var body = JSON.parse(c.body);
    body.First = arguments[0];
    body.Rows = arguments[1];
    post(c.url, body, function (x) {
        if (x.status !== 200) { finish({status: x.status, records: []}); return; }
        try {
            var j = JSON.parse(x.responseText);
            if (j.IsSuccessful === false) { finish({status: 0, records: []}); return; }
            finish({status: 200, records: (j.Payload && j.Payload.Data) || []});
        } catch (e) { finish({status: 0, records: []}); }
    });
"""

# arguments: request bodies, concurrency. Returns one {status, data, error} per body, in order.
DOWNLOAD_SCRIPT = _POST_JS + """
    var finish = arguments[arguments.length - 1];
    var bodies = arguments[0], limit = arguments[1];
    var url = location.origin + '/einvoiceportal/api/DownloadInvoice/download-invoice-document';
    var results = new Array(bodies.length), next = 0, active = 0, ended = 0;
    if (!bodies.length) { finish([]); return; }
    var judge = function (x) {
        if (x.status !== 200) {
            return {status: x.status, data: null, error: x.status ? 'HTTP ' + x.status : 'Network error'};
        }
        var j;
        try { j = JSON.parse(x.responseText); } catch (e) { return {status: 200, data: null, error: 'Bukan PDF'}; }
        var m = j && j.Payload && j.Payload.Message;
        if (!j.IsSuccessful || !m || !m.IsSuccessful) {
            return {status: 200, data: null, error: (m && m.ErrorMessage) || j.Message || 'Gagal di server'};
        }
        if (!m.FileIsReady) { return {status: 200, data: null, error: 'File belum siap'}; }
        if (!m.Data || m.Data.slice(0, 8) !== 'JVBERi0x') { return {status: 200, data: null, error: 'Bukan PDF'}; }
        return {status: 200, data: m.Data, error: null};
    };
    // An answer judge() cannot read (a null body) must still end its request,
    // or the batch never finishes.
    var outcome = function (x) {
        try { return judge(x); } catch (e) { return {status: x.status || 0, data: null, error: 'Jawaban tidak terbaca'}; }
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


class CoreTaxPdfApi:
    """Lists invoices and fetches their PDFs with the session of the open CoreTax page."""

    def __init__(self, driver):
        self.driver = driver

    def install_capture(self) -> None:
        """Start recording CoreTax's list request; call before the list is refreshed."""
        self.driver.execute_script(CAPTURE_SCRIPT)

    def captured(self) -> Optional[dict]:
        """{"url", "body"} of the last list request CoreTax sent, or None."""
        return self.driver.execute_script(CAPTURED_SCRIPT)

    def _run_async(self, script, *args):
        self.driver.set_script_timeout(SCRIPT_TIMEOUT)
        return self.driver.execute_async_script(script, *args)

    def fetch_page(self, first: int, rows: int) -> dict:
        """{"status", "records"} of the captured list request from record `first`."""
        return self._run_async(FETCH_PAGE_SCRIPT, first, rows)

    def download(self, bodies: list) -> list:
        """One {"status", "data" (base64 PDF), "error"} per request body, in order."""
        return self._run_async(DOWNLOAD_SCRIPT, bodies, DOWNLOAD_CONCURRENCY)

    def refresh_auth(self, timeout: float = AUTH_REFRESH_TIMEOUT) -> bool:
        """Refresh the list so CoreTax sends a request with current headers; True once seen."""
        before = self.driver.execute_script(AUTH_STAMP_SCRIPT) or 0
        self.driver.execute_script(REFRESH_SCRIPT)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(AUTH_POLL)
            if (self.driver.execute_script(AUTH_STAMP_SCRIPT) or 0) > before:
                return True
        return False
