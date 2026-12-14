"""Ambil Detail Data: every filtered invoice's detail through CoreTax's <menu>/view API.

Behaviour is described in docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md.
The list comes from the request CoreTax sends for the filtered menu (InvoiceListMixin);
the details are fetched inside the logged-in page, so the token never leaves it.
"""
from datetime import datetime

from selenium.common.exceptions import WebDriverException

from src.actions.base_action import BaseAction
from src.actions.detail_api import DETAIL_BATCH, CoreTaxDetailApi, view_url
from src.actions.detail_rows import (
    GAGAL_COLUMNS,
    IncompleteDetail,
    columns_for,
    json_record,
    rows_from_payload,
)
from src.actions.invoice_filters import InvoiceFilters
from src.actions.invoice_list import (
    SESSION_EXPIRED_MESSAGE,
    STOPPED_MESSAGE,
    InvoiceListMixin,
    _SessionExpired,
)
from src.actions.pdf_api import CoreTaxPdfApi, menu_for
from src.utils.data_handler import DataHandler
from src.utils.logger import log

CAPTURE_MISSING_MESSAGE = "ERROR: Request daftar CoreTax tidak tertangkap, muat ulang halaman lalu coba lagi"
EMPTY_MESSAGE = "ERROR: Tidak ada data untuk diambil detailnya"
CODES_WARNING = "PERINGATAN: Label kode CoreTax tidak termuat, kode ditulis apa adanya"


class GetDetailDataAction(InvoiceListMixin, BaseAction):
    """Lists the filtered invoices of a menu and saves their details as XLSX or JSON."""

    def __init__(
        self,
        tax_type,
        driver,
        output_format: str = "json",
        browser_controller=None,
        masa_pajak_bulan=None,
        masa_pajak_tahun=None,
        tanggal_faktur_dari=None,
        tanggal_faktur_sampai=None,
    ):
        super().__init__(tax_type, driver, browser_controller)
        self.output_format = output_format.lower()
        self.invoice_filters = InvoiceFilters(
            masa_pajak_bulan, masa_pajak_tahun, tanggal_faktur_dari, tanggal_faktur_sampai
        )
        self.data_handler = DataHandler()
        self.pdf_api = CoreTaxPdfApi(driver)
        self.detail_api = CoreTaxDetailApi(driver)
        self._captured = None
        self._fetched = 0

    def execute(self) -> bool:
        try:
            self.update_progress("Navigasi ke Dashboard...", 5)
            if not self._navigate_and_filter():
                return False
            self._captured = self._captured_list()
            if not self._captured:
                self.update_progress(CAPTURE_MISSING_MESSAGE, 0)
                return False
            return self._fetch_details()
        except Exception as e:
            log.error(f"Error extracting detail data: {e}")
            self.update_progress(f"ERROR: {e}", 0)
            return False

    def _load_codes(self) -> dict:
        try:
            codes = self.detail_api.codes()
        except Exception as e:
            log.warning(f"Gagal memuat kode referensi CoreTax: {e}")
            codes = {}
        if not codes:
            log.warning(CODES_WARNING)
            self.update_progress(CODES_WARNING, 28)
        return codes

    def _view_batches(self, jobs, url, taxpayer_id, codes, results, total, count_progress=True):
        """Fetch (index, record) jobs in batches into results; failures as (index, record, reason), None if stopped."""
        failed = []
        for start in range(0, len(jobs), DETAIL_BATCH):
            if self.is_stop_requested():
                return None
            batch = jobs[start:start + DETAIL_BATCH]
            bodies = [
                {"RecordIdentifier": record.get("RecordId"), "TaxpayerAggregateIdentifier": taxpayer_id}
                for _, record in batch
            ]
            answers = self._with_auth_retry(
                lambda: self.detail_api.view(url, bodies),
                lambda replies: any(r.get("status") == 401 for r in replies),
            )
            for (index, record), answer in zip(batch, answers):
                payload = answer.get("payload")
                if not payload:
                    failed.append((index, record, answer.get("error") or "Tidak ada data"))
                    continue
                try:
                    results[index] = rows_from_payload(payload, self.tax_type, codes, record)
                    self._fetched += 1
                except IncompleteDetail as e:
                    failed.append((index, record, str(e)))
                except Exception as e:
                    # An answer of a shape the mapping does not expect fails only this invoice
                    log.exception(f"Detail {record.get('RecordId')} tidak terbaca: {e}")
                    failed.append((index, record, f"Detail tidak terbaca ({type(e).__name__})"))
            if count_progress:
                done = min(start + len(batch), total)
                self.update_progress(f"Detail {done} / {total}", 30 + 65 * done // total)
        return failed

    def _fetch_details(self) -> bool:
        self._fetched = 0
        try:
            records = self._fetch_all_records()
            if records is None:
                return False
            if not records:
                self.update_progress(EMPTY_MESSAGE, 0)
                return False

            codes = self._load_codes()
            taxpayer_id = (self._captured.get("body") or {}).get("TaxpayerAggregateIdentifier")
            url = view_url(self.tax_type)
            total = len(records)
            results = {}

            failed = self._view_batches(list(enumerate(records)), url, taxpayer_id, codes, results, total)
            if failed:
                log.info(f"Mencoba ulang {len(failed)} detail yang gagal...")
                failed = self._view_batches(
                    [(index, record) for index, record, _ in failed],
                    url, taxpayer_id, codes, results, total, count_progress=False,
                )
            if failed is None:
                self.update_progress(STOPPED_MESSAGE, 0)
                return False

            letter_field = menu_for(self.tax_type).letter_field
            gagal = []
            for _, record, reason in failed:
                nomor = record.get(letter_field) or record.get("RecordId")
                log.error(f"Gagal ambil detail {nomor}: {reason}")
                gagal.append({"nomor": nomor, "record_id": record.get("RecordId"), "alasan": reason})

            if not results:
                self.update_progress(
                    f"ERROR: Tidak ada detail yang berhasil diambil: {len(gagal)} gagal. Lihat log untuk alasannya.", 0
                )
                return False

            ordered = [results[index] for index in sorted(results)]
            path = self._save(ordered, gagal)
            items = sum(len(barang) for _, barang in ordered)
            self.update_progress(
                f"Selesai! {len(ordered)} faktur, {items} baris barang, {len(gagal)} gagal. File: {path}", 100
            )
            return True
        except _SessionExpired:
            self.update_progress(SESSION_EXPIRED_MESSAGE, 0)
            return False
        except WebDriverException as e:
            # The page stopped answering: a script timeout, or CoreTax left for the login page
            reason = ((e.msg if getattr(e, "msg", None) else str(e)).strip().splitlines() or ["?"])[0]
            message = (
                f"ERROR: Pengambilan detail terhenti ({reason}). {self._fetched} faktur sudah diambil, "
                f"belum disimpan; jalankan ulang."
            )
            log.error(message)
            self.update_progress(message, 0)
            return False

    def _save(self, ordered, gagal) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"detail_{menu_for(self.tax_type).folder}{self.invoice_filters.filename_suffix()}_{timestamp}"
        if self.output_format == "json":
            records = [json_record(faktur, barang, self.tax_type) for faktur, barang in ordered]
            return self.data_handler.save_json(records, base + ".json")
        faktur_columns, barang_columns = columns_for(self.tax_type)
        sheets = {
            "Faktur": (faktur_columns, [faktur for faktur, _ in ordered]),
            "Barang": (barang_columns, [row for _, barang in ordered for row in barang]),
        }
        if gagal:
            sheets["Gagal"] = (GAGAL_COLUMNS, gagal)
        return self.data_handler.save_xlsx_sheets(sheets, base + ".xlsx")
