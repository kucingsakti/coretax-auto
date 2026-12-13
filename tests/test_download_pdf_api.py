"""DownloadPDFAction downloads PDFs through the CoreTax API (pdf_api) in auto mode.

Behaviour is described in docs/superpowers/specs/2026-12-13-download-pdf-api-design.md.
"""
import base64
import time
from unittest.mock import MagicMock

from selenium.common.exceptions import WebDriverException

import pytest

from src.actions import download_pdf as pdf_mod
from src.actions import invoice_list as list_mod
from src.actions.download_pdf import DownloadPDFAction
from src.actions.pdf_api import pdf_target
from src.models.enums import TaxType

CAPTURED = {
    "url": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list",
    "body": {"TaxpayerAggregateIdentifier": "tp", "Rows": 50, "First": 0},
}


def rec(i):
    return {
        "RecordId": f"r{i}",
        "AggregateIdentifier": f"a{i}",
        "DocumentFormAggregateIdentifier": f"d{i}",
        "TaxInvoiceNumber": f"0400{i}",
        "Reference": f"REF{i}",
        "TaxInvoiceDate": f"2026-12-1{i}T00:00:00+07:00",
        "LastUpdatedDate": "2026-12-12T18:09:23+07:00",
        "TaxInvoiceStatus": "APPROVED",
        "BuyerTaxpayerNameClear": f"BUYER {i}",
    }


def pdf_bytes(body):
    return b"%PDF-1.4 " + body["LetterNumber"].encode()


def ok(body):
    return {"status": 200, "data": base64.b64encode(pdf_bytes(body)).decode(), "error": None}


def page(*records, status=200):
    return {"status": status, "records": list(records)}


class FakePdfApi:
    """Stands in for CoreTaxPdfApi: list pages in order, PDFs from download_results."""

    def __init__(self, pages, captured=CAPTURED, download_results=None, refresh_ok=True):
        self._captured = captured
        self.pages = list(pages)
        self.download_results = download_results or (lambda bodies: [ok(b) for b in bodies])
        self.refresh_ok = refresh_ok
        self.fetch_calls = []
        self.download_calls = []
        self.refresh_calls = 0

    def install_capture(self):
        pass

    def captured(self):
        return self._captured

    def fetch_page(self, first, rows):
        self.fetch_calls.append((first, rows))
        return self.pages.pop(0)

    def download(self, bodies):
        self.download_calls.append(list(bodies))
        return self.download_results(bodies)

    def refresh_auth(self):
        self.refresh_calls += 1
        return self.refresh_ok


class _NoSleep:
    def sleep(self, seconds=0):
        pass

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def make_action(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_mod, "time", _NoSleep())
    monkeypatch.setattr(list_mod, "LIST_PAGE_ROWS", 2)
    monkeypatch.setattr(pdf_mod, "DOWNLOAD_BATCH", 2)

    def make(api, tax_type=TaxType.PAJAK_KELUARAN):
        a = DownloadPDFAction(tax_type, MagicMock(), MagicMock())
        a.pdf_dir = tmp_path
        a.pdf_api = api
        a._navigate_and_filter = lambda: True
        a.messages = []
        a.set_progress_callback(lambda m, p=0: a.messages.append(m))
        return a

    return make


def target(tmp_path, i):
    return pdf_target(rec(i), TaxType.PAJAK_KELUARAN, tmp_path)


def test_downloads_all_pages_into_date_folders(make_action, tmp_path):
    api = FakePdfApi([page(rec(1), rec(2)), page(rec(3))])
    a = make_action(api)

    assert a.execute() is True

    assert api.fetch_calls == [(0, 2), (2, 2)]
    for i in (1, 2, 3):
        assert target(tmp_path, i).read_bytes() == b"%PDF-1.4 0400" + str(i).encode()
    assert target(tmp_path, 1).parent == tmp_path / "pajak_keluaran" / "2026-12-11"
    assert a.messages[-1] == "Selesai! 3 PDF diunduh, 0 dilewati (sudah ada), 0 gagal"


def test_existing_files_are_skipped(make_action, tmp_path):
    existing = target(tmp_path, 1)
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"old")
    api = FakePdfApi([page(rec(1), rec(2)), page()])
    a = make_action(api)

    assert a.execute() is True

    requested = [b["LetterNumber"] for call in api.download_calls for b in call]
    assert requested == ["04002"]
    assert existing.read_bytes() == b"old"
    assert "1 dilewati (sudah ada)" in a.messages[-1]


def test_no_part_files_left(make_action, tmp_path):
    a = make_action(FakePdfApi([page(rec(1), rec(2)), page(rec(3))]))
    a.execute()
    assert list(tmp_path.rglob("*.part")) == []


def test_duplicate_targets_download_once(make_action):
    # two records (different RecordId) whose file names are the same
    api = FakePdfApi([page(rec(1), dict(rec(1), RecordId="r1b")), page()])
    a = make_action(api)

    assert a.execute() is True

    assert sum(len(call) for call in api.download_calls) == 1
    assert a.messages[-1] == "Selesai! 1 PDF diunduh, 1 dilewati (sudah ada), 0 gagal"


def test_failed_record_retried_once_then_reported(make_action, monkeypatch):
    errors = []
    monkeypatch.setattr(pdf_mod.log, "error", lambda m, *a, **k: errors.append(m))

    def results(bodies):
        return [
            {"status": 200, "data": None, "error": "File belum siap"}
            if b["LetterNumber"] == "04002" else ok(b)
            for b in bodies
        ]

    api = FakePdfApi([page(rec(1), rec(2)), page(rec(3))], download_results=results)
    a = make_action(api)

    assert a.execute() is True

    requested = [b["LetterNumber"] for call in api.download_calls for b in call]
    assert requested.count("04002") == 2
    assert a.messages[-1] == "Selesai! 2 PDF diunduh, 0 dilewati (sudah ada), 1 gagal"
    assert any("04002" in e and "File belum siap" in e for e in errors)


def test_all_failed_returns_false(make_action):
    api = FakePdfApi(
        [page(rec(1))],
        download_results=lambda bodies: [{"status": 200, "data": None, "error": "x"} for _ in bodies],
    )
    a = make_action(api)

    assert a.execute() is False
    assert "2 PDF" not in a.messages[-1] and "1 gagal" in a.messages[-1]


def test_401_refreshes_auth_and_retries(make_action, tmp_path):
    calls = {"n": 0}

    def results(bodies):
        calls["n"] += 1
        if calls["n"] == 1:
            return [{"status": 401, "data": None, "error": "HTTP 401"} for _ in bodies]
        return [ok(b) for b in bodies]

    api = FakePdfApi([page(rec(1))], download_results=results)
    a = make_action(api)

    assert a.execute() is True

    assert api.refresh_calls == 1
    assert target(tmp_path, 1).exists()


def test_401_twice_stops_with_session_error(make_action):
    api = FakePdfApi(
        [page(rec(1))],
        download_results=lambda bodies: [{"status": 401, "data": None, "error": "HTTP 401"} for _ in bodies],
    )
    a = make_action(api)

    assert a.execute() is False
    assert a.messages[-1] == "ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi"


def test_401_on_list_refreshes_and_retries(make_action):
    api = FakePdfApi([page(status=401), page(rec(1))])
    a = make_action(api)

    assert a.execute() is True
    assert api.refresh_calls == 1 and api.fetch_calls == [(0, 2), (0, 2)]


def test_list_error_reports_http_status(make_action):
    a = make_action(FakePdfApi([page(status=500)]))

    assert a.execute() is False
    assert a.messages[-1] == "ERROR: Gagal mengambil daftar faktur (HTTP 500)"


def test_empty_list_returns_false(make_action):
    a = make_action(FakePdfApi([page()]))

    assert a.execute() is False
    assert a.messages[-1] == "ERROR: Tidak ada data untuk didownload"


def test_stop_between_batches(make_action, tmp_path):
    holder = {}

    def results(bodies):
        holder["action"].set_stop_flag(True)
        return [ok(b) for b in bodies]

    api = FakePdfApi([page(rec(1), rec(2)), page(rec(3), rec(4)), page()], download_results=results)
    a = make_action(api)
    holder["action"] = a

    assert a.execute() is False

    assert len(api.download_calls) == 1
    assert a.messages[-1] == "Proses dihentikan oleh user"
    assert list(tmp_path.rglob("*.part")) == []


def test_falls_back_to_clicking_when_not_captured(make_action, monkeypatch):
    infos = []
    monkeypatch.setattr(pdf_mod.log, "info", lambda m, *a, **k: infos.append(m))
    a = make_action(FakePdfApi([], captured=None))
    a._download_by_clicking = MagicMock(return_value=True)

    assert a.execute() is True

    a._download_by_clicking.assert_called_once_with()
    assert "Request daftar CoreTax tidak tertangkap, memakai cara klik per baris" in infos


def test_falls_back_when_captured_list_is_another_menu(make_action):
    other = {**CAPTURED, "url": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/inputinvoice/list"}
    api = FakePdfApi([page(rec(1))], captured=other)
    a = make_action(api)
    a._download_by_clicking = MagicMock(return_value=True)

    assert a.execute() is True

    a._download_by_clicking.assert_called_once_with()
    assert api.fetch_calls == []


def test_repeated_record_ids_across_pages_download_once_and_warn(make_action, tmp_path):
    # the list order shifted between two pages: r2 comes back on page 2
    api = FakePdfApi([page(rec(1), rec(2)), page(rec(2), rec(3)), page(rec(4))])
    a = make_action(api)

    assert a.execute() is True

    assert sum(len(call) for call in api.download_calls) == 4
    assert any(m.startswith("PERINGATAN") and "1 faktur" in m for m in a.messages)
    assert a.messages[-1] == "Selesai! 4 PDF diunduh, 0 dilewati (sudah ada), 0 gagal"


def test_browser_error_mid_run_reports_what_was_saved(make_action, tmp_path):
    calls = []

    def results(bodies):
        calls.append(bodies)
        if len(calls) == 2:
            raise WebDriverException("script timeout")
        return [ok(b) for b in bodies]

    api = FakePdfApi([page(rec(1), rec(2)), page(rec(3))], download_results=results)
    a = make_action(api)

    assert a.execute() is False

    assert target(tmp_path, 1).exists() and target(tmp_path, 2).exists()
    assert a.messages[-1].startswith("ERROR: Unduhan PDF terhenti")
    assert "2 PDF sudah tersimpan" in a.messages[-1]
    assert "script timeout" in a.messages[-1]


def test_failed_record_without_number_is_logged_by_record_id(make_action, monkeypatch):
    errors = []
    monkeypatch.setattr(pdf_mod.log, "error", lambda m, *a, **k: errors.append(m))
    draft = dict(rec(1), TaxInvoiceNumber=None)
    api = FakePdfApi(
        [page(draft)],
        download_results=lambda bodies: [{"status": 500, "data": None, "error": "HTTP 500"} for _ in bodies],
    )
    a = make_action(api)

    a.execute()

    assert any("Gagal unduh PDF r1:" in e for e in errors)
