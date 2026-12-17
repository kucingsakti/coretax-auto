"""UploadFakturAction uploads (submits and signs) the CREATED Pajak Keluaran invoices.

Behaviour is described in docs/superpowers/specs/2026-12-17-upload-faktur-design.md.
"""
from unittest.mock import MagicMock

import pytest
from openpyxl import load_workbook

from src.actions import upload_faktur as upload_mod
from src.actions.upload_faktur import REPORT_COLUMNS, UploadFakturAction
from src.models.enums import TaxType

PASSWORD = "rahasia-123"
NIK = "nik-penanda-tangan"
LIST_URL = "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/list"
CAPTURED = {"url": LIST_URL, "body": {"TaxpayerAggregateIdentifier": "tp", "Rows": 50, "First": 0}}
SIGNER = {"status": 200, "signer_id": NIK, "signed_taxpayer_id": "rid", "error": None, "vat_status": True,
          "providers": [{"Code": "08", "CodeDescription": "Lain"}, {"Code": "00", "CodeDescription": "Kode Otorisasi DJP"}]}


def rec(i, status="CREATED", number=""):
    return {
        "RecordId": f"r{i}", "TaxInvoiceStatus": status, "ESignStatus": "", "TaxInvoiceNumber": number,
        "TaxInvoiceDate": f"2026-12-0{i}T00:00:00", "BuyerTIN": "0001", "BuyerTaxpayerNameClear": f"PT {i}",
        "Reference": f"INV{i}", "SellingPrice": 1000, "OtherTaxBase": 900, "VAT": 108, "STLG": 0,
    }


def approved(records):
    return [dict(r, TaxInvoiceStatus="APPROVED", ESignStatus="SIGNED", TaxInvoiceNumber="0400" + r["RecordId"][1:])
            for r in records]


class FakePdfApi:
    def __init__(self, refresh_ok=True, captured=CAPTURED):
        self.refresh_ok = refresh_ok
        self.refresh_calls = 0
        self._captured = captured

    def install_capture(self):
        pass

    def captured(self):
        return self._captured

    def refresh_auth(self):
        self.refresh_calls += 1
        return self.refresh_ok


class FakeUploadApi:
    def __init__(self, records, after=None, submit=None, validate=None, signer=None):
        self.records = records
        # after: list of record lists, one per re-fetch (the last repeats); default: all APPROVED
        self.after = after
        self.submit_answer = submit or (lambda ids, n: {"status": 200, "ok": True, "message": "Berhasil"})
        self.validate_answer = validate or {"status": 200, "ok": True, "message": ""}
        self.signer_answer = signer or SIGNER
        self.fetch_statuses = []
        self.submits = []
        self.validate_calls = []
        self.signer_calls = 0
        self.taxpayer_ids = []

    def fetch_page(self, first, rows, statuses):
        self.fetch_statuses.append(statuses)
        if statuses:
            return {"status": 200, "records": list(self.records)}
        if self.after is None:
            return {"status": 200, "records": approved(self.records)}
        batch = self.after.pop(0) if len(self.after) > 1 else self.after[0]
        if isinstance(batch, Exception):
            raise batch
        return {"status": 200, "records": list(batch)}

    def signer(self):
        self.signer_calls += 1
        return self.signer_answer

    def validate_sign(self, nik, password):
        self.validate_calls.append((nik, password))
        return self.validate_answer

    def submit(self, record_ids, sign_parameter, signed_taxpayer_id, taxpayer_id):
        self.submits.append((list(record_ids), sign_parameter, signed_taxpayer_id))
        self.taxpayer_ids.append(taxpayer_id)
        answer = self.submit_answer(record_ids, len(self.submits))
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def make_action(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_mod, "UPLOAD_BATCH", 2)
    monkeypatch.setattr(upload_mod, "REJECTED_PASSWORDS", set())
    monkeypatch.setattr(upload_mod.time, "sleep", lambda s: None)
    logger = MagicMock()
    monkeypatch.setattr(upload_mod, "log", logger)
    made = []

    def make(api, confirm=lambda m: True, password=PASSWORD, account="CAP", preview=False, pdf=None,
             bulan="Desember", tahun="2026", dari=None, sampai=None):
        a = UploadFakturAction(
            TaxType.PAJAK_KELUARAN, MagicMock(), browser_controller=MagicMock(),
            masa_pajak_bulan=bulan, masa_pajak_tahun=tahun, preview=preview,
            tanggal_faktur_dari=dari, tanggal_faktur_sampai=sampai,
            sign_password=password, account_name=account, confirm=confirm,
        )
        a.data_handler.xlsx_dir = tmp_path
        a.pdf_api = pdf or FakePdfApi()
        a.upload_api = api
        a.navigated = 0

        def navigate():
            a.navigated += 1
            return True

        a._navigate_and_filter = navigate
        a.messages = []
        a.set_progress_callback(lambda m, p=0: a.messages.append(m))
        a.logger = logger
        made.append(a)
        return a

    yield make
    # The signer password never reaches a progress message or a log line
    for a in made:
        assert not any(PASSWORD in m for m in a.messages)
        assert PASSWORD not in repr(logger.mock_calls)


def reports(tmp_path, prefix="upload_faktur_"):
    return sorted(p for p in tmp_path.glob("*.xlsx") if p.name.startswith(prefix))


def sheet(path):
    ws = load_workbook(path)["Upload Faktur"]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    header = rows[0]
    return header, [dict(zip(header, r)) for r in rows[1:]]


def three():
    return [rec(1), rec(2), rec(3)]


def test_empty_password_stops_before_navigation(make_action):
    api = FakeUploadApi(three())
    a = make_action(api, password="")

    assert a.execute() is False
    assert a.navigated == 0
    assert a.messages[-1] == "ERROR: Kata sandi penanda tangan untuk akun CAP belum diisi (tab Settings)"


def test_only_created_records_are_sent(make_action):
    api = FakeUploadApi([rec(1), rec(2, status="APPROVED")])
    a = make_action(api)

    a.execute()

    assert api.fetch_statuses[0] == ["CREATED"]
    assert [ids for ids, _, _ in api.submits] == [["r1"]]


def test_no_created_records_is_success(make_action):
    api = FakeUploadApi([])
    a = make_action(api)

    assert a.execute() is True
    assert a.messages[-1] == "Tidak ada faktur CREATED pada Masa Pajak Desember 2026"
    assert api.signer_calls == 0 and not api.validate_calls and not api.submits


def test_confirm_no_sends_nothing(make_action):
    api = FakeUploadApi(three())
    a = make_action(api, confirm=lambda m: False)

    assert a.execute() is False
    assert not api.validate_calls and not api.submits and api.signer_calls == 0
    assert a.messages[-1] == "Upload dibatalkan, tidak ada faktur yang dikirim"


def test_missing_confirm_callback_sends_nothing(make_action):
    api = FakeUploadApi(three())
    a = make_action(api, confirm=None)

    assert a.execute() is False
    assert not api.submits


def test_stop_during_confirm_sends_nothing(make_action):
    api = FakeUploadApi(three())
    holder = {}

    def confirm(message):
        holder["a"].set_stop_flag(True)
        return True

    a = make_action(api, confirm=confirm)
    holder["a"] = a

    assert a.execute() is False
    assert not api.validate_calls and not api.submits
    assert a.messages[-1] == "Upload dibatalkan, tidak ada faktur yang dikirim"


def test_confirm_message_counts_and_names_account(make_action):
    asked = []
    api = FakeUploadApi(three())
    a = make_action(api, confirm=lambda m: asked.append(m) or False)

    a.execute()

    assert asked == [
        "3 faktur CREATED Masa Pajak Desember 2026 akan di-upload dan ditandatangani atas nama akun CAP. "
        "Tindakan ini tidak bisa dibatalkan. Lanjutkan?"
    ]


def test_unsupported_provider_stops(make_action):
    signer = dict(SIGNER, providers=[{"Code": "02", "CodeDescription": "OTP"}])
    api = FakeUploadApi(three(), signer=signer)
    a = make_action(api)

    assert a.execute() is False
    assert not api.validate_calls and not api.submits
    assert a.messages[-1] == "ERROR: Penyedia tanda tangan 02 OTP tidak didukung (perlu OTP)"


def test_no_certificate_stops(make_action):
    api = FakeUploadApi(three(), signer=dict(SIGNER, providers=[]))
    a = make_action(api)

    assert a.execute() is False
    assert not api.validate_calls
    assert a.messages[-1] == "ERROR: Sertifikat digital penanda tangan tidak ditemukan"


def test_rejected_password_validates_once_and_is_remembered(make_action):
    rejected = {"status": 200, "ok": False, "message": "Passphrase salah"}
    api = FakeUploadApi(three(), validate=rejected)
    a = make_action(api)

    assert a.execute() is False
    assert a.messages[-1] == "ERROR: Kata sandi penanda tangan ditolak CoreTax: Passphrase salah"
    assert len(api.validate_calls) == 1 and not api.submits

    again = make_action(api)
    assert again.execute() is False
    assert len(api.validate_calls) == 1
    assert again.navigated == 0
    assert again.messages[-1] == (
        "ERROR: Kata sandi penanda tangan akun CAP sudah ditolak CoreTax; perbaiki di tab Settings"
    )


def test_changed_password_is_tried_again(make_action):
    api = FakeUploadApi(three(), validate={"status": 200, "ok": False, "message": "salah"})
    make_action(api).execute()

    api.validate_answer = {"status": 200, "ok": True, "message": ""}
    a = make_action(api, password="rahasia-baru")

    assert a.execute() is True
    assert len(api.validate_calls) == 2


def test_validate_http_error_is_not_remembered(make_action):
    api = FakeUploadApi(three(), validate={"status": 500, "ok": False, "message": ""})
    a = make_action(api)

    assert a.execute() is False
    assert not upload_mod.REJECTED_PASSWORDS
    assert "HTTP 500" in a.messages[-1]


def test_batches_in_order_with_sign_parameter(make_action):
    records = [rec(i) for i in range(1, 6)]
    api = FakeUploadApi(records)
    a = make_action(api)

    assert a.execute() is True

    assert [ids for ids, _, _ in api.submits] == [["r1", "r2"], ["r3", "r4"], ["r5"]]
    _, sign, taxpayer = api.submits[0]
    assert sign == {"Type": "02", "Provider": "00", "SignerID": NIK, "SignerPassword": PASSWORD}
    assert taxpayer == "rid"
    assert api.validate_calls == [(NIK, PASSWORD)]
    assert "Upload kelompok 2/3 (4/5 faktur)..." in a.messages


def test_failed_batch_is_noted_and_next_batch_sent(make_action, tmp_path):
    records = [rec(i) for i in range(1, 5)]

    def answer(ids, n):
        return {"status": 200, "ok": n != 1, "message": "Faktur tidak valid" if n == 1 else "ok"}

    after = [approved(records[2:]) + records[:2]]
    api = FakeUploadApi(records, submit=answer, after=after)
    a = make_action(api)

    assert a.execute() is False
    assert len(api.submits) == 2
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    notes = {r["RecordId"]: r["Keterangan"] for r in rows}
    assert notes["r1"] == "Gagal: Faktur tidak valid"
    assert notes["r3"] == "Terkirim"
    assert a.messages[-1].startswith("Selesai: 2 faktur APPROVED, 0 masih CREATED, 2 gagal/tidak diketahui.")


def test_unknown_batch_stops_sending_and_warns(make_action, tmp_path):
    records = [rec(i) for i in range(1, 6)]

    def answer(ids, n):
        return {"status": 0, "ok": False, "message": ""} if n == 2 else {"status": 200, "ok": True, "message": ""}

    after = [approved(records[:2]) + records[2:]]
    api = FakeUploadApi(records, submit=answer, after=after)
    a = make_action(api)

    assert a.execute() is False
    assert len(api.submits) == 2
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    notes = {r["RecordId"]: r["Keterangan"] for r in rows}
    assert notes["r3"] == notes["r4"] == "Hasil tidak diketahui (koneksi), cek di CoreTax"
    assert notes["r5"].startswith("Tidak dikirim")
    assert (
        "2 faktur hasilnya tidak diketahui; cek statusnya di CoreTax sebelum menjalankan Upload lagi, "
        "karena faktur yang masih CREATED akan dikirim ulang"
    ) in a.messages[-1]


def test_exception_text_never_carries_password(make_action, tmp_path):
    records = [rec(1), rec(2), rec(3)]

    def answer(ids, n):
        return Exception(f"script gagal {PASSWORD}") if n == 1 else {"status": 200, "ok": True, "message": ""}

    api = FakeUploadApi(records, submit=answer, after=[records])
    a = make_action(api)

    assert a.execute() is False
    assert len(api.submits) == 1  # an unknown result stops sending
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    assert rows[0]["Keterangan"] == "Hasil tidak diketahui (koneksi), cek di CoreTax"
    assert not any(PASSWORD in str(v) for r in rows for v in r.values())


def test_401_refreshes_once_then_sends(make_action):
    calls = []

    def answer(ids, n):
        calls.append(n)
        return {"status": 401, "ok": False, "message": ""} if n == 1 else {"status": 200, "ok": True, "message": ""}

    pdf = FakePdfApi()
    api = FakeUploadApi([rec(1)], submit=answer)
    a = make_action(api, pdf=pdf)

    assert a.execute() is True
    assert pdf.refresh_calls == 1
    assert len(api.submits) == 2


def test_stop_between_batches(make_action, tmp_path):
    records = [rec(i) for i in range(1, 6)]
    holder = {}

    def answer(ids, n):
        holder["a"].set_stop_flag(True)
        return {"status": 200, "ok": True, "message": ""}

    api = FakeUploadApi(records, submit=answer)
    a = make_action(api)
    holder["a"] = a

    assert a.execute() is False
    assert len(api.submits) == 1
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    notes = {r["RecordId"]: r["Keterangan"] for r in rows}
    assert notes["r1"] == "Terkirim"
    assert notes["r3"] == "Tidak dikirim (dihentikan user)"
    assert a.messages[-1].startswith("Proses dihentikan oleh user")


def test_recheck_polls_until_not_created(make_action, tmp_path):
    records = three()
    api = FakeUploadApi(records, after=[records, approved(records)])
    a = make_action(api)

    assert a.execute() is True
    assert api.fetch_statuses == [["CREATED"], None, None]
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    assert [r["Nomor Faktur"] for r in rows] == ["04001", "04002", "04003"]
    assert [r["Status Akhir"] for r in rows] == ["APPROVED"] * 3
    assert [r["Status Awal"] for r in rows] == ["CREATED"] * 3
    assert a.messages[-1] == f"Selesai: 3 faktur APPROVED, 0 masih CREATED, 0 gagal/tidak diketahui. File: {path}"


def test_recheck_gives_up_after_limit(make_action, tmp_path):
    records = three()
    api = FakeUploadApi(records, after=[records])
    a = make_action(api)

    assert a.execute() is False
    assert len(api.fetch_statuses) == 1 + 1 + upload_mod.RECHECK_LIMIT // upload_mod.RECHECK_INTERVAL
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    assert [r["Status Akhir"] for r in rows] == ["CREATED"] * 3
    assert a.messages[-1].startswith("Selesai: 0 faktur APPROVED, 3 masih CREATED, 0 gagal/tidak diketahui.")


def test_report_rows_and_columns(make_action, tmp_path):
    a = make_action(FakeUploadApi(three()))

    a.execute()

    [path] = reports(tmp_path)
    assert path.name.startswith("upload_faktur_202612_")
    header, rows = sheet(path)
    assert header == [title for _, title in REPORT_COLUMNS]
    assert header == [
        "Nomor Faktur", "Tanggal Faktur", "NPWP Pembeli", "Nama Pembeli", "Referensi", "Harga Jual",
        "DPP Nilai Lain", "PPN", "PPnBM", "Status Awal", "Status Akhir", "Status e-Sign", "Keterangan", "RecordId",
    ]
    first = rows[0]
    assert first["Nama Pembeli"] == "PT 1" and first["Referensi"] == "INV1" and first["PPN"] == 108
    assert first["Status e-Sign"] == "SIGNED" and first["Keterangan"] == "Terkirim"


def test_preview_lists_and_checks_password_without_submit(make_action, tmp_path):
    asked = []
    api = FakeUploadApi(three())
    a = make_action(api, preview=True, confirm=lambda m: asked.append(m) or True)

    assert a.execute() is True
    assert not api.submits and not asked
    assert len(api.validate_calls) == 1
    [path] = reports(tmp_path, "pratinjau_upload_faktur_202612_")
    _, rows = sheet(path)
    assert [r["Keterangan"] for r in rows] == ["Pratinjau, belum dikirim"] * 3
    assert a.messages[-1] == (
        f"Pratinjau: 3 faktur CREATED akan di-upload. Kata sandi penanda tangan benar. File: {path}"
    )


def test_preview_with_rejected_password_fails(make_action):
    api = FakeUploadApi(three(), validate={"status": 200, "ok": False, "message": "salah"})
    a = make_action(api, preview=True)

    assert a.execute() is False
    assert a.messages[-1] == "ERROR: Kata sandi penanda tangan ditolak CoreTax: salah"


def test_requires_masa_pajak(make_action):
    api = FakeUploadApi(three())
    a = make_action(api, bulan=None)

    assert a.execute() is False
    assert a.navigated == 0
    assert a.messages[-1] == "ERROR: Upload Faktur memerlukan Masa Pajak (bulan dan tahun)"


def test_missing_vat_status_stops_before_password_check(make_action):
    api = FakeUploadApi(three(), signer=dict(SIGNER, vat_status=False))
    a = make_action(api)

    assert a.execute() is False
    assert not api.validate_calls and not api.submits
    assert "vatStatus" in a.messages[-1]


def test_submit_not_sent_by_page_halts_without_unknown(make_action, tmp_path):
    records = [rec(i) for i in range(1, 4)]
    api = FakeUploadApi(records, submit=lambda ids, n: {"status": -1, "ok": False, "message": ""}, after=[records])
    a = make_action(api)

    assert a.execute() is False
    assert len(api.submits) == 1
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    assert all(r["Keterangan"].startswith("Tidak dikirim") for r in rows)
    assert "tidak diketahui;" not in a.messages[-1]


def test_recheck_exception_still_writes_report(make_action, tmp_path):
    from selenium.common.exceptions import TimeoutException

    records = three()
    api = FakeUploadApi(records, after=[TimeoutException("script timeout")])
    a = make_action(api)

    assert a.execute() is False
    [path] = reports(tmp_path)
    _, rows = sheet(path)
    assert [r["Keterangan"] for r in rows] == ["Terkirim"] * 3
    # sent, final status never read: not "masih CREATED"
    assert a.messages[-1].startswith("Selesai: 0 faktur APPROVED, 0 masih CREATED, 3 gagal/tidak diketahui.")
    assert "3 faktur sudah terkirim tetapi belum APPROVED atau statusnya belum terbaca" in a.messages[-1]


def test_sent_but_still_created_warns(make_action, tmp_path):
    records = three()
    api = FakeUploadApi(records, after=[records])
    a = make_action(api)

    a.execute()

    assert "3 faktur sudah terkirim tetapi belum APPROVED atau statusnya belum terbaca" in a.messages[-1]
    [path] = reports(tmp_path)
    catatan = load_workbook(path)["Catatan"]
    assert "sudah terkirim" in catatan["A2"].value


def test_report_write_failure_still_reports_summary(make_action, tmp_path):
    records = three()
    api = FakeUploadApi(records)
    a = make_action(api)

    def broken(*args, **kwargs):
        raise PermissionError("locked")

    a.data_handler.save_xlsx_sheets = broken

    assert a.execute() is True
    assert a.messages[-1].startswith("Selesai: 3 faktur APPROVED, 0 masih CREATED, 0 gagal/tidak diketahui.")
    assert "Laporan XLSX gagal ditulis (PermissionError)" in a.messages[-1]


def test_submit_carries_taxpayer_of_list_request(make_action):
    api = FakeUploadApi(three())
    make_action(api).execute()

    # CoreTax's interceptor adds the represented taxpayer to every POST body
    assert api.taxpayer_ids and set(api.taxpayer_ids) == {"tp"}


def test_list_request_without_taxpayer_stops_before_confirm(make_action):
    asked = []
    captured = {"url": LIST_URL, "body": {"Rows": 50, "First": 0}}
    api = FakeUploadApi(three())
    a = make_action(api, confirm=lambda m: asked.append(m) or True, pdf=FakePdfApi(captured=captured))

    assert a.execute() is False
    assert not asked and not api.submits and not api.validate_calls


def test_rejected_submit_says_why_sending_stopped(make_action, tmp_path):
    pdf = FakePdfApi()
    api = FakeUploadApi(three(), submit=lambda ids, n: {"status": 401, "ok": False, "message": ""})
    a = make_action(api, pdf=pdf)

    assert a.execute() is False
    assert len(api.submits) == 2  # once, then once more after the session refresh
    assert pdf.refresh_calls == 1
    assert "Pengiriman berhenti: CoreTax menolak request upload (HTTP 401)" in a.messages[-1]
    assert "tidak ada faktur di kelompok itu yang diproses" in a.messages[-1]


def test_confirm_message_names_tanggal_range(make_action):
    from datetime import date

    asked = []
    a = make_action(FakeUploadApi(three()), confirm=lambda m: asked.append(m) or False,
                    dari=date(2026, 12, 1), sampai=date(2026, 12, 15))

    a.execute()

    assert asked[0].startswith(
        "3 faktur CREATED Masa Pajak Desember 2026 dengan Tanggal Faktur 01-12-2026 s.d. 15-12-2026 "
        "akan di-upload dan ditandatangani atas nama akun CAP."
    )


def test_confirm_message_names_single_tanggal(make_action):
    from datetime import date

    asked = []
    day = date(2026, 12, 5)
    a = make_action(FakeUploadApi(three()), confirm=lambda m: asked.append(m) or False, dari=day, sampai=day)

    a.execute()

    assert asked[0].startswith("3 faktur CREATED Masa Pajak Desember 2026 dengan Tanggal Faktur 05-12-2026 akan")


def test_no_created_message_names_tanggal_range(make_action):
    from datetime import date

    a = make_action(FakeUploadApi([]), dari=date(2026, 12, 1), sampai=date(2026, 12, 15))

    assert a.execute() is True
    assert a.messages[-1] == (
        "Tidak ada faktur CREATED pada Masa Pajak Desember 2026 dengan Tanggal Faktur 01-12-2026 s.d. 15-12-2026"
    )
