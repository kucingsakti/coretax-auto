"""Upload Faktur: submit and sign every CREATED Pajak Keluaran invoice of one Masa Pajak.

Behaviour is described in docs/superpowers/specs/2026-12-17-upload-faktur-design.md.

The signer password is never written to a progress message, a log line, an
exception text or the report. Upload is irreversible: nothing is sent before the
user confirms, a password CoreTax rejected is not tried again, and a batch whose
result is unknown is never resent.
"""
import hashlib
import time
from datetime import datetime
from typing import Callable, Optional

from src.actions.base_action import BaseAction
from src.actions.get_detail_data import CAPTURE_MISSING_MESSAGE
from src.actions.invoice_filters import BULAN, DATE_FORMAT, InvoiceFilters
from src.actions.invoice_list import (
    SESSION_EXPIRED_MESSAGE,
    STOPPED_MESSAGE,
    InvoiceListMixin,
    _SessionExpired,
)
from src.actions.pdf_api import CoreTaxPdfApi, _parse_date
from src.actions.upload_api import CoreTaxUploadApi
from src.models.enums import TaxType
from src.utils.data_handler import DataHandler
from src.utils.logger import log

UPLOAD_BATCH = 25  # RecordIds per submit-list request
RECHECK_INTERVAL = 10  # seconds between list re-fetches after the upload
RECHECK_LIMIT = 60  # seconds of re-fetching before the report is written anyway
SUPPORTED_PROVIDERS = ("00", "08")  # signing with a password; the others need an OTP

# (account name, sha256 of the password) CoreTax rejected while the app runs; memory only
REJECTED_PASSWORDS: set = set()

CREATED = "CREATED"
APPROVED = "APPROVED"

NOTE_SENT = "Terkirim"
NOTE_UNKNOWN = "Hasil tidak diketahui (koneksi), cek di CoreTax"
NOTE_STOPPED = "Tidak dikirim (dihentikan user)"
NOTE_HALTED = "Tidak dikirim (pengiriman berhenti setelah kesalahan koneksi)"
NOTE_SESSION = "Tidak dikirim (sesi CoreTax kedaluwarsa)"
NOTE_PAGE = "Tidak dikirim (data halaman CoreTax tidak lengkap)"
TAXPAYER_MISSING = "Request daftar CoreTax tidak lengkap (id wajib pajak tidak ada); muat ulang halaman lalu coba lagi"
HALT_REASONS = {
    "session": "CoreTax menolak request upload (HTTP 401) setelah sesi diperbarui; "
               "tidak ada faktur di kelompok itu yang diproses",
    "page": "halaman CoreTax tidak menyimpan status PPN faktur (vatStatus); "
            "tidak ada faktur di kelompok itu yang dikirim",
}
VAT_STATUS_MISSING = (
    "Status PPN faktur (vatStatus) tidak ditemukan di halaman CoreTax; "
    "muat ulang halaman Pajak Keluaran lalu coba lagi"
)
NOTE_PREVIEW = "Pratinjau, belum dikirim"
CANCELLED_MESSAGE = "Upload dibatalkan, tidak ada faktur yang dikirim"
SHEET = "Upload Faktur"

REPORT_COLUMNS = [
    ("nomor_faktur", "Nomor Faktur"),
    ("tanggal_faktur", "Tanggal Faktur"),
    ("npwp_pembeli", "NPWP Pembeli"),
    ("nama_pembeli", "Nama Pembeli"),
    ("referensi", "Referensi"),
    ("harga_jual", "Harga Jual"),
    ("dpp_nilai_lain", "DPP Nilai Lain"),
    ("ppn", "PPN"),
    ("ppnbm", "PPnBM"),
    ("status_awal", "Status Awal"),
    ("status_akhir", "Status Akhir"),
    ("status_esign", "Status e-Sign"),
    ("keterangan", "Keterangan"),
    ("record_id", "RecordId"),
]
CATATAN_COLUMNS = [("catatan", "Catatan")]


def _password_key(account: str, password: str) -> tuple:
    return account, hashlib.sha256(password.encode("utf-8")).hexdigest()


def _date_value(text):
    parsed = _parse_date(text)
    return parsed.date() if parsed else text


def _pending_warning(count: int) -> str:
    return (
        f"{count} faktur sudah terkirim tetapi belum APPROVED atau statusnya belum terbaca; cek di CoreTax "
        f"sebelum menjalankan Upload lagi, karena faktur yang masih CREATED akan dikirim ulang"
    )


def _unknown_warning(count: int) -> str:
    return (
        f"{count} faktur hasilnya tidak diketahui; cek statusnya di CoreTax sebelum menjalankan Upload lagi, "
        f"karena faktur yang masih CREATED akan dikirim ulang"
    )


class UploadFakturAction(InvoiceListMixin, BaseAction):
    """Uploads the CREATED invoices of a Masa Pajak, or with preview=True only lists them."""

    RERUN_HINT = " (faktur yang sudah ter-upload tidak dikirim lagi)"

    def __init__(
        self,
        tax_type,
        driver,
        browser_controller=None,
        masa_pajak_bulan=None,
        masa_pajak_tahun=None,
        tanggal_faktur_dari=None,
        tanggal_faktur_sampai=None,
        preview: bool = False,
        sign_password: str = "",
        account_name: str = "",
        confirm: Optional[Callable[[str], bool]] = None,
    ):
        super().__init__(tax_type, driver, browser_controller)
        self.invoice_filters = InvoiceFilters(
            masa_pajak_bulan, masa_pajak_tahun, tanggal_faktur_dari, tanggal_faktur_sampai
        )
        self.preview = preview
        self._password = sign_password or ""
        self.account_name = account_name or ""
        self.confirm = confirm
        self.data_handler = DataHandler()
        self.pdf_api = CoreTaxPdfApi(driver)
        self.upload_api = CoreTaxUploadApi(driver)
        self._statuses = [CREATED]
        self._taxpayer_id = None

    # --- helpers -------------------------------------------------------------

    def _fail(self, message: str) -> bool:
        log.error(message)
        self.update_progress(f"ERROR: {message}", 0)
        return False

    def _scrub(self, text: str) -> str:
        """text without the signer password, for messages built from foreign exceptions."""
        return text.replace(self._password, "***") if self._password else text

    def _scope(self) -> str:
        """'Masa Pajak <bulan> <tahun>', with the Tanggal Faktur range when that filter is on."""
        filters = self.invoice_filters
        scope = f"Masa Pajak {filters.bulan} {filters.tahun}"
        if filters.tanggal_dari:
            dari = filters.tanggal_dari.strftime(DATE_FORMAT)
            sampai = filters.tanggal_sampai.strftime(DATE_FORMAT)
            scope += f" dengan Tanggal Faktur {dari}" + ("" if dari == sampai else f" s.d. {sampai}")
        return scope

    def _list_page(self, first, rows):
        return self.upload_api.fetch_page(first, rows, self._statuses)

    # --- flow ----------------------------------------------------------------

    def execute(self) -> bool:
        try:
            return self._run()
        except _SessionExpired:
            self.update_progress(SESSION_EXPIRED_MESSAGE, 0)
            return False
        except Exception as e:
            # A foreign exception text may echo script arguments: the message is scrubbed of the password
            log.error(f"Upload Faktur gagal: {type(e).__name__}")
            self.update_progress(self._scrub(f"ERROR: {type(e).__name__}: {e}"), 0)
            return False

    def _run(self) -> bool:
        if self.tax_type != TaxType.PAJAK_KELUARAN:
            return self._fail("Upload Faktur hanya untuk Pajak Keluaran")
        if not self.invoice_filters.bulan or not self.invoice_filters.tahun:
            return self._fail("Upload Faktur memerlukan Masa Pajak (bulan dan tahun)")
        if not self._password:
            return self._fail(
                f"Kata sandi penanda tangan untuk akun {self.account_name} belum diisi (tab Settings)"
            )
        if _password_key(self.account_name, self._password) in REJECTED_PASSWORDS:
            return self._fail(
                f"Kata sandi penanda tangan akun {self.account_name} sudah ditolak CoreTax; "
                f"perbaiki di tab Settings"
            )

        self.update_progress("Navigasi ke Dashboard...", 5)
        if not self._navigate_and_filter():
            return False
        captured = self._captured_list()
        if not captured:
            self.update_progress(CAPTURE_MISSING_MESSAGE, 0)
            return False
        # CoreTax's interceptor adds the represented taxpayer to every POST body
        self._taxpayer_id = (captured.get("body") or {}).get("TaxpayerAggregateIdentifier")
        if not self._taxpayer_id:
            return self._fail(TAXPAYER_MISSING)

        self._statuses = [CREATED]
        records = self._fetch_all_records()
        if records is None:
            return False
        records = [r for r in records if r.get("TaxInvoiceStatus") == CREATED]
        if not records:
            self.update_progress(f"Tidak ada faktur CREATED pada {self._scope()}", 100)
            return True

        if not self.preview:
            question = (
                f"{len(records)} faktur CREATED {self._scope()} akan di-upload dan ditandatangani "
                f"atas nama akun {self.account_name}. Tindakan ini tidak bisa dibatalkan. Lanjutkan?"
            )
            self.update_progress("Menunggu konfirmasi upload...", 30)
            answer = bool(self.confirm(question)) if self.confirm else False
            if not answer or self.is_stop_requested():
                self.update_progress(CANCELLED_MESSAGE, 0)
                return False

        sign = self._check_signer()
        if sign is None:
            return False
        if self.preview:
            return self._finish_preview(records)
        return self._upload(records, sign)

    def _check_signer(self) -> Optional[tuple]:
        """(SignParameter, signed taxpayer id) after CoreTax accepted the password, else None."""
        self.update_progress("Memeriksa penanda tangan...", 32)
        signer = self._with_auth_retry(
            lambda: self.upload_api.signer(), lambda r: r.get("status") == 401
        )
        providers = sorted(
            (p for p in (signer.get("providers") or []) if p.get("Code") is not None),
            key=lambda p: str(p.get("Code")),
        )
        if signer.get("status") != 200 or not providers or not signer.get("signer_id"):
            if signer.get("error"):
                log.warning(f"Daftar sertifikat penanda tangan: {signer.get('error')}")
            self._fail("Sertifikat digital penanda tangan tidak ditemukan")
            return None
        provider = providers[0]
        code = str(provider.get("Code"))
        if code not in SUPPORTED_PROVIDERS:
            self._fail(
                f"Penyedia tanda tangan {code} {provider.get('CodeDescription') or ''} tidak didukung (perlu OTP)"
            )
            return None

        if not signer.get("vat_status"):
            self._fail(VAT_STATUS_MISSING)
            return None

        self.update_progress("Memeriksa kata sandi penanda tangan...", 35)
        nik = signer["signer_id"]
        try:
            result = self._with_auth_retry(
                lambda: self.upload_api.validate_sign(nik, self._password),
                lambda r: r.get("status") == 401,
            )
        except _SessionExpired:
            raise
        except Exception as e:
            self._fail(f"Gagal memeriksa kata sandi penanda tangan ({type(e).__name__})")
            return None
        if result.get("status") != 200:
            status = result.get("status")
            reason = f"HTTP {status}" if status else "jawaban tidak terbaca"
            self._fail(f"Gagal memeriksa kata sandi penanda tangan ({reason})")
            return None
        if not result.get("ok"):
            REJECTED_PASSWORDS.add(_password_key(self.account_name, self._password))
            self._fail(f"Kata sandi penanda tangan ditolak CoreTax: {self._scrub(result.get('message') or '')}")
            return None

        sign_parameter = {"Type": "02", "Provider": code, "SignerID": nik, "SignerPassword": self._password}
        return sign_parameter, signer.get("signed_taxpayer_id")

    def _finish_preview(self, records) -> bool:
        rows = [self._row(r, None, NOTE_PREVIEW) for r in records]
        path = self._save(rows, prefix="pratinjau_upload_faktur", notes=[])
        self.update_progress(
            f"Pratinjau: {len(records)} faktur CREATED akan di-upload. Kata sandi penanda tangan benar. "
            f"File: {path}",
            100,
        )
        return True

    def _upload(self, records, sign) -> bool:
        sign_parameter, taxpayer_id = sign
        batches = [records[i:i + UPLOAD_BATCH] for i in range(0, len(records), UPLOAD_BATCH)]
        notes = {}  # RecordId -> Keterangan
        outcome = {}  # RecordId -> "ok" | "failed" | "unknown"
        stopped = False
        halt_note = None
        halt_reason = None
        done = 0
        for number, batch in enumerate(batches, start=1):
            ids = [r.get("RecordId") for r in batch]
            if halt_note:
                notes.update({rid: halt_note for rid in ids})
                continue
            if self.is_stop_requested():
                stopped = True
                halt_note = NOTE_STOPPED
                notes.update({rid: halt_note for rid in ids})
                continue
            done += len(batch)
            self.update_progress(
                f"Upload kelompok {number}/{len(batches)} ({done}/{len(records)} faktur)...",
                40 + 45 * done // len(records),
            )
            try:
                result = self._with_auth_retry(
                    lambda: self.upload_api.submit(ids, sign_parameter, taxpayer_id, self._taxpayer_id),
                    lambda r: r.get("status") == 401,
                )
            except _SessionExpired:
                # A request CoreTax answered 401 was not processed
                log.error(f"Upload kelompok {number} tidak dikirim: {HALT_REASONS['session']}")
                halt_note, halt_reason = NOTE_SESSION, HALT_REASONS["session"]
                notes.update({rid: halt_note for rid in ids})
                continue
            except Exception as e:
                log.error(f"Upload kelompok {number} tidak terbaca: {type(e).__name__}")
                result = {"status": 0, "ok": False, "message": ""}
            if result.get("status") == -1:
                # The page refused to send it (no VAT status): nothing reached CoreTax
                log.error(f"Upload kelompok {number} tidak dikirim: {VAT_STATUS_MISSING}")
                halt_note, halt_reason = NOTE_PAGE, HALT_REASONS["page"]
                notes.update({rid: halt_note for rid in ids})
                continue
            if result.get("status") == 200 and result.get("ok"):
                kind, note = "ok", NOTE_SENT
                log.info(f"Upload kelompok {number}: {len(ids)} faktur terkirim")
            elif result.get("status") == 200:
                message = self._scrub(result.get("message") or "Ditolak CoreTax")
                kind, note = "failed", f"Gagal: {message}"
                log.warning(f"Upload kelompok {number} gagal: {message}")
            else:
                kind, note = "unknown", NOTE_UNKNOWN
                halt_note = NOTE_HALTED
                log.error(f"Upload kelompok {number}: hasil tidak diketahui (status {result.get('status')})")
            for rid in ids:
                outcome[rid] = kind
                notes[rid] = note

        final = {} if stopped else self._recheck(outcome)
        rows = [self._row(r, final.get(r.get("RecordId")), notes.get(r.get("RecordId"), "")) for r in records]

        approved = created = gagal = unknown = pending = 0
        for record, row in zip(records, rows):
            kind, status = outcome.get(record.get("RecordId")), row["status_akhir"]
            if status == APPROVED:
                approved += 1
            elif kind in ("failed", "unknown"):
                gagal += 1
                unknown += kind == "unknown"
            elif kind == "ok":
                # Sent; CoreTax may still approve it, or its status was never read
                pending += 1
                if status == CREATED:
                    created += 1
                else:
                    gagal += 1
            elif status in (None, "", CREATED):
                created += 1  # not sent
            else:
                gagal += 1
        warnings = []
        if unknown:
            warnings.append(_unknown_warning(unknown))
        if pending:
            warnings.append(_pending_warning(pending))
        try:
            path = self._save(rows, prefix="upload_faktur", notes=warnings)
            where = f"File: {path}"
        except Exception as e:
            # The upload already happened: the summary must still reach the user
            log.error(f"Laporan Upload Faktur gagal ditulis: {type(e).__name__}")
            where = f"Laporan XLSX gagal ditulis ({type(e).__name__})"

        if stopped:
            sent = sum(1 for kind in outcome.values() if kind != "unknown")
            message = f"{STOPPED_MESSAGE}. {sent} faktur sudah dikirim sebelum berhenti. {where}"
        else:
            message = (
                f"Selesai: {approved} faktur APPROVED, {created} masih CREATED, {gagal} gagal/tidak diketahui. "
                f"{where}"
            )
        if halt_reason:
            message += f". Pengiriman berhenti: {halt_reason}"
        for warning in warnings:
            message += f". PERINGATAN: {warning}"
        success = not stopped and approved == len(rows)
        (log.info if success else log.warning)(message)
        self.update_progress(message, 100 if success else 0)
        return success

    def _recheck(self, outcome) -> dict:
        """RecordId -> list record after the upload; waits while a sent invoice is still CREATED."""
        if not outcome:
            return {}
        sent = {rid for rid, kind in outcome.items() if kind == "ok"}
        self._statuses = None
        latest = {}
        attempts = 1 + RECHECK_LIMIT // RECHECK_INTERVAL
        for attempt in range(attempts):
            if attempt:
                time.sleep(RECHECK_INTERVAL)
            self.update_progress("Memeriksa status faktur setelah upload...", 90)
            try:
                records = self._fetch_all_records()
            except _SessionExpired:
                log.warning("Sesi kedaluwarsa saat memeriksa status setelah upload")
                break
            except Exception as e:
                # The upload already happened: report with what is known
                log.error(f"Gagal memeriksa status setelah upload: {type(e).__name__}")
                break
            if records is None:
                break
            latest = {r.get("RecordId"): r for r in records}
            if not any((latest.get(rid) or {}).get("TaxInvoiceStatus") == CREATED for rid in sent):
                break
        return latest

    def _row(self, record, final, note) -> dict:
        after = final or {}
        return {
            "nomor_faktur": after.get("TaxInvoiceNumber") or record.get("TaxInvoiceNumber") or None,
            "tanggal_faktur": _date_value(record.get("TaxInvoiceDate")),
            "npwp_pembeli": record.get("BuyerTIN"),
            "nama_pembeli": record.get("BuyerTaxpayerNameClear") or record.get("BuyerTaxpayerName"),
            "referensi": record.get("Reference"),
            "harga_jual": record.get("SellingPrice"),
            "dpp_nilai_lain": record.get("OtherTaxBase"),
            "ppn": record.get("VAT"),
            "ppnbm": record.get("STLG"),
            "status_awal": record.get("TaxInvoiceStatus"),
            "status_akhir": after.get("TaxInvoiceStatus"),
            "status_esign": after.get("ESignStatus") or record.get("ESignStatus") or None,
            "keterangan": note,
            "record_id": record.get("RecordId"),
        }

    def _save(self, rows, prefix, notes) -> str:
        bulan = BULAN.index(self.invoice_filters.bulan) + 1
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{prefix}_{self.invoice_filters.tahun}{bulan:02d}_{timestamp}.xlsx"
        sheets = {SHEET: (REPORT_COLUMNS, rows)}
        if notes:
            sheets["Catatan"] = (CATATAN_COLUMNS, [{"catatan": n} for n in notes])
        return self.data_handler.save_xlsx_sheets(sheets, filename)
