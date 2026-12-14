"""GetDetailDataAction fetches invoice details through the CoreTax view API.

Behaviour is described in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md.
"""
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from openpyxl import load_workbook
from selenium.common.exceptions import WebDriverException

from src.actions import get_detail_data as detail_mod
from src.actions import invoice_list as list_mod
from src.actions.get_detail_data import (
    CAPTURE_MISSING_MESSAGE,
    CODES_WARNING,
    EMPTY_MESSAGE,
    GetDetailDataAction,
)
from src.actions.invoice_filters import InvoiceFilters
from src.actions.invoice_list import SESSION_EXPIRED_MESSAGE, STOPPED_MESSAGE
from src.models.enums import TaxType
from tests.detail_payloads import CODES, invoice_payload, return_payload

LIST_URL = "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list"
CAPTURED = {"url": LIST_URL, "body": {"TaxpayerAggregateIdentifier": "tp", "Rows": 50, "First": 0}}


def rec(i):
    return {"RecordId": f"r{i}", "TaxInvoiceNumber": f"0400{i}", "ReturnNumber": f"RET{i}"}


def page(*records, status=200):
    return {"status": status, "records": list(records)}


def answer_for(body):
    rid = body["RecordIdentifier"]
    return {"status": 200, "payload": invoice_payload(record_id=rid, number="0400" + rid[1:]), "error": None}


class FakeListApi:
    def __init__(self, pages, captured=CAPTURED, refresh_ok=True):
        self._captured = captured
        self.pages = list(pages)
        self.refresh_ok = refresh_ok
        self.refresh_calls = 0

    def install_capture(self):
        pass

    def captured(self):
        return self._captured

    def fetch_page(self, first, rows):
        return self.pages.pop(0)

    def refresh_auth(self):
        self.refresh_calls += 1
        return self.refresh_ok


class FakeDetailApi:
    def __init__(self, answers=None, codes=CODES):
        self.answers = answers or (lambda bodies: [answer_for(b) for b in bodies])
        self._codes = codes
        self.calls = []

    def view(self, url, bodies):
        self.calls.append((url, list(bodies)))
        return self.answers(bodies)

    def codes(self):
        if isinstance(self._codes, Exception):
            raise self._codes
        return self._codes


@pytest.fixture
def make_action(tmp_path, monkeypatch):
    monkeypatch.setattr(list_mod, "LIST_PAGE_ROWS", 2)
    monkeypatch.setattr(detail_mod, "DETAIL_BATCH", 2)

    def make(api, detail=None, tax_type=TaxType.PAJAK_KELUARAN, output="xlsx"):
        a = GetDetailDataAction(tax_type, MagicMock(), output_format=output, browser_controller=MagicMock())
        a.data_handler.xlsx_dir = tmp_path
        a.data_handler.json_dir = tmp_path
        a.pdf_api = api
        a.detail_api = detail or FakeDetailApi()
        a._navigate_and_filter = lambda: True
        a.messages = []
        a.set_progress_callback(lambda m, p=0: a.messages.append(m))
        return a

    return make


def three_records():
    return FakeListApi([page(rec(1), rec(2)), page(rec(3))])


def output_files(tmp_path):
    return sorted(tmp_path.glob("detail_*"))


def sheet_rows(path, name):
    ws = load_workbook(path)[name]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    return rows[0], rows[1:]


def test_xlsx_has_faktur_and_barang_in_list_order(make_action, tmp_path):
    a = make_action(three_records())

    assert a.execute() is True

    [path] = output_files(tmp_path)
    assert path.name.startswith("detail_pajak_keluaran_") and path.suffix == ".xlsx"
    assert load_workbook(path).sheetnames == ["Faktur", "Barang"]
    header, rows = sheet_rows(path, "Faktur")
    assert header[0] == "Nomor Faktur"
    assert [r[0] for r in rows] == ["04001", "04002", "04003"]
    _, barang = sheet_rows(path, "Barang")
    assert len(barang) == 6
    assert a.messages[-1] == f"Selesai! 3 faktur, 6 baris barang, 0 gagal. File: {path}"


def test_view_bodies_carry_record_and_taxpayer_only(make_action):
    detail = FakeDetailApi()
    a = make_action(three_records(), detail)

    a.execute()

    url, bodies = detail.calls[0]
    assert url.endswith("/einvoiceportal/api/outputinvoice/view")
    assert bodies[0] == {"RecordIdentifier": "r1", "TaxpayerAggregateIdentifier": "tp"}
    assert [len(b) for _, b in detail.calls] == [2, 1]


def test_json_output_is_nested(make_action, tmp_path):
    a = make_action(three_records(), output="json")

    assert a.execute() is True

    [path] = output_files(tmp_path)
    assert path.suffix == ".json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [d["nomor_faktur"] for d in data] == ["04001", "04002", "04003"]
    assert data[0]["tanggal_faktur"] == "2026-12-10"
    assert data[0]["barang"][0]["nama"] == "SABUN"
    assert "nomor_faktur" not in data[0]["barang"][0]


def failing(record_id, error="Data tidak ditemukan"):
    def answers(bodies):
        return [
            {"status": 200, "payload": None, "error": error} if b["RecordIdentifier"] == record_id else answer_for(b)
            for b in bodies
        ]
    return answers


def test_failed_detail_retried_once_then_in_gagal_sheet(make_action, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(detail_mod.log, "error", lambda m, *a, **k: errors.append(m))
    detail = FakeDetailApi(failing("r2"))
    a = make_action(three_records(), detail)

    assert a.execute() is True

    requested = [b["RecordIdentifier"] for _, bodies in detail.calls for b in bodies]
    assert requested.count("r2") == 2
    [path] = output_files(tmp_path)
    assert load_workbook(path).sheetnames == ["Faktur", "Barang", "Gagal"]
    header, rows = sheet_rows(path, "Gagal")
    assert header == ["Nomor Faktur/Retur", "RecordId", "Alasan"]
    assert rows == [["04002", "r2", "Data tidak ditemukan"]]
    _, faktur = sheet_rows(path, "Faktur")
    assert [r[0] for r in faktur] == ["04001", "04003"]
    assert "Gagal ambil detail 04002: Data tidak ditemukan" in errors
    assert a.messages[-1].startswith("Selesai! 2 faktur, 4 baris barang, 1 gagal. File: ")


def test_incomplete_payload_is_a_failure(make_action, tmp_path):
    def answers(bodies):
        return [
            {"status": 200, "payload": invoice_payload(FormDataObj=None), "error": None}
            if b["RecordIdentifier"] == "r1" else answer_for(b)
            for b in bodies
        ]

    a = make_action(three_records(), FakeDetailApi(answers))

    assert a.execute() is True

    [path] = output_files(tmp_path)
    assert sheet_rows(path, "Gagal")[1] == [["04001", "r1", "Detail tidak lengkap"]]


def test_all_failed_returns_false_and_writes_nothing(make_action, tmp_path):
    detail = FakeDetailApi(lambda bodies: [{"status": 500, "payload": None, "error": "HTTP 500"} for _ in bodies])
    a = make_action(three_records(), detail)

    assert a.execute() is False

    assert output_files(tmp_path) == []
    assert "3 gagal" in a.messages[-1]


def test_401_refreshes_and_retries_view(make_action, tmp_path):
    calls = []

    def answers(bodies):
        calls.append(bodies)
        if len(calls) == 1:
            return [{"status": 401, "payload": None, "error": "HTTP 401"} for _ in bodies]
        return [answer_for(b) for b in bodies]

    api = three_records()
    a = make_action(api, FakeDetailApi(answers))

    assert a.execute() is True

    assert api.refresh_calls == 1
    assert len(sheet_rows(output_files(tmp_path)[0], "Faktur")[1]) == 3


def test_401_twice_stops_with_session_message(make_action, tmp_path):
    detail = FakeDetailApi(lambda bodies: [{"status": 401, "payload": None, "error": "HTTP 401"} for _ in bodies])
    a = make_action(three_records(), detail)

    assert a.execute() is False

    assert a.messages[-1] == SESSION_EXPIRED_MESSAGE
    assert output_files(tmp_path) == []


def test_browser_error_reports_count_and_writes_nothing(make_action, tmp_path):
    calls = []

    def answers(bodies):
        calls.append(bodies)
        if len(calls) == 2:
            raise WebDriverException("script timeout")
        return [answer_for(b) for b in bodies]

    a = make_action(three_records(), FakeDetailApi(answers))

    assert a.execute() is False

    assert a.messages[-1] == (
        "ERROR: Pengambilan detail terhenti (script timeout). 2 faktur sudah diambil, belum disimpan; jalankan ulang."
    )
    assert output_files(tmp_path) == []


def test_stop_between_batches_writes_nothing(make_action, tmp_path):
    detail = FakeDetailApi()
    a = make_action(three_records(), detail)
    original = detail.answers

    def answers(bodies):
        a.set_stop_flag(True)
        return original(bodies)

    detail.answers = answers

    assert a.execute() is False

    assert len(detail.calls) == 1
    assert a.messages[-1] == STOPPED_MESSAGE
    assert output_files(tmp_path) == []


def test_missing_capture_is_an_error(make_action):
    detail = FakeDetailApi()
    a = make_action(FakeListApi([], captured=None), detail)

    assert a.execute() is False

    assert a.messages[-1] == CAPTURE_MISSING_MESSAGE
    assert detail.calls == []


def test_detail_falls_back_to_error_when_other_menu_captured(make_action):
    a = make_action(FakeListApi([page(rec(1))]), tax_type=TaxType.PAJAK_MASUKAN)

    assert a.execute() is False

    assert a.messages[-1] == CAPTURE_MISSING_MESSAGE


def test_empty_list_is_an_error(make_action, tmp_path):
    a = make_action(FakeListApi([page()]))

    assert a.execute() is False

    assert a.messages[-1] == EMPTY_MESSAGE
    assert output_files(tmp_path) == []


def test_codes_failure_warns_and_writes_raw_codes(make_action, tmp_path):
    a = make_action(three_records(), FakeDetailApi(codes=WebDriverException("boom")))

    assert a.execute() is True

    assert CODES_WARNING in a.messages
    header, rows = sheet_rows(output_files(tmp_path)[0], "Faktur")
    assert rows[0][header.index("Kode Transaksi")] == "TD.00304"


def test_return_menu_uses_return_columns_and_url(make_action, tmp_path):
    captured = {"url": LIST_URL.replace("outputinvoice", "outputreturn"), "body": CAPTURED["body"]}

    def answers(bodies):
        return [{"status": 200, "payload": return_payload(record_id=b["RecordIdentifier"]), "error": None}
                for b in bodies]

    detail = FakeDetailApi(answers)
    a = make_action(FakeListApi([page(rec(1))], captured=captured), detail, tax_type=TaxType.RETUR_PAJAK_KELUARAN)

    assert a.execute() is True

    assert detail.calls[0][0].endswith("/einvoiceportal/api/outputreturn/view")
    [path] = output_files(tmp_path)
    assert path.name.startswith("detail_retur_pajak_keluaran_")
    header, rows = sheet_rows(path, "Faktur")
    assert header[0] == "Nomor Retur" and rows[0][0] == "RET-001"


def test_gui_passes_filters_to_detail_action():
    pytest.importorskip("customtkinter")
    from src.gui.app import CoreTaxAutoGUI
    from src.models.enums import ActionType

    filters = InvoiceFilters(None, "2026", date(2026, 12, 1), date(2026, 12, 10))
    fake = SimpleNamespace(
        browser_controller=MagicMock(), invoice_filters=filters, mode_var=MagicMock(),
        selected_action=ActionType.GET_DETAIL_DATA_XLSX, selected_tax_type=TaxType.PAJAK_MASUKAN,
    )

    action = CoreTaxAutoGUI.create_action(fake)

    assert isinstance(action, GetDetailDataAction)
    assert action.invoice_filters == filters
    assert action.output_format == "xlsx"


def test_malformed_payload_fails_only_that_detail(make_action, tmp_path):
    def answers(bodies):
        out = []
        for b in bodies:
            if b["RecordIdentifier"] == "r2":
                out.append({"status": 200, "payload": invoice_payload(rows=[None]), "error": None})
            else:
                out.append(answer_for(b))
        return out

    a = make_action(three_records(), FakeDetailApi(answers))

    assert a.execute() is True

    [path] = output_files(tmp_path)
    assert sheet_rows(path, "Gagal")[1] == [["04002", "r2", "Detail tidak terbaca (AttributeError)"]]
    assert [r[0] for r in sheet_rows(path, "Faktur")[1]] == ["04001", "04003"]


def test_list_record_fields_reach_xlsx(make_action, tmp_path):
    signed = dict(rec(1), ESignStatus="DONE", CreationDate="2026-11-03T10:22:11+07:00")
    a = make_action(FakeListApi([page(signed)]))

    assert a.execute() is True

    [path] = output_files(tmp_path)
    header, rows = sheet_rows(path, "Faktur")
    assert rows[0][header.index("Status e-Sign")] == "DONE"
    assert rows[0][header.index("Tanggal Dibuat")] == datetime(2026, 11, 3, 10, 22, 11)
