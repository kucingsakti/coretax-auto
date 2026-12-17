# Upload Faktur Pajak Keluaran Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A main-tab action that uploads (submits and signs) every CREATED Pajak Keluaran faktur of one Masa Pajak through CoreTax's own API, plus a Pratinjau action that only lists them and checks the signer password.

**Architecture:**
- `upload_api.py` holds page scripts that replay CoreTax requests with the headers of CoreTax's latest request. The token stays in the page.
- `UploadFakturAction` reuses `InvoiceListMixin` for navigation, filters and paging. It adds the signer check, confirmation, batched submit, re-fetch with polling, and an XLSX report.
- The GUI adds two radios, input checks, a thread-safe confirm callback, and a signer-password field in Settings.

**Tech Stack:** Python 3.12, Selenium `execute_async_script`, CustomTkinter, openpyxl via `DataHandler.save_xlsx_sheets`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-upload-faktur-design.md`

## Global Constraints

- **Status filter:** only faktur whose list record has `TaxInvoiceStatus == "CREATED"` are ever sent.
- **Confirmation:** no `submit-list` call before the user's explicit Ya in the confirm dialog. Upload only; Pratinjau never submits.
- **Password check:** `validate-sign` is called at most once per run. A rejected password (account + sha256 of the password) is kept in memory and blocks further runs for that account until `sign_pass` changes.
- **Secrets:** the signer password never appears in a progress message, log line, exception text, report or script result. The signer NIK is never logged.
- **Batches:** `UPLOAD_BATCH = 25`, sent in order. A batch with status 0, a non-200/401 HTTP status, or an unreadable answer stops sending, and that batch is never resent.
- **Re-fetch:** done without a status filter, every `RECHECK_INTERVAL = 10` s for up to `RECHECK_LIMIT = 60` s, until none of the sent faktur is CREATED.
- **Endpoints, all under `location.origin`:**
  - `/registrationportal/api/DigitalCertificate/digitalCertificateList`, body `{SignerId}`;
  - `/documentmanagementportal/api/documentOutbound/validate-sign`, body `{Nik, Passphrase}`;
  - `/einvoiceportal/api/outputinvoice/submit-list`, body `{RecordIds, EinvoiceVATStatus: sessionStorage['vatStatus'] || '', SignParameter: {Type:'02', Provider, SignerID, SignerPassword}, SignedTaxpayerAggregateIdentifier}`.
- **Signer claims** come from the JWT in `window.__coretaxAuth.headers.Authorization`:
  - signer = `RepresentativeTin` if `Impersonating === 'true'`, else `user_name`;
  - signed taxpayer = `RepresentativeId` if impersonating, else `taxpayer_id`.
- **Provider:** the lowest `Code` of the certificate list. Only `00` and `08` are supported.
- **User-facing texts** are Indonesian and quoted from the spec.

## Review Focus

1. **Password leakage.** It must not appear anywhere: progress, log, exception text, XLSX. Not even when an exception is raised from the submit or validate call itself.
2. **Unreadable submit answer.** A `submit-list` answer of HTTP 200 that is not JSON is "unknown", so sending stops. It must never count as success.
3. **Wrong status in a filtered answer.** A record that is not CREATED but arrives in the CREATED-filtered list must never be sent.
4. **Stop during the confirm dialog.** Stop or a closed dialog means no submit and no `validate-sign`.
5. **Account switched after launch.** If Settings selects another account after the browser launched, the password used is the one of `browser_account`, the account that is logged in.

---

### Task 1: Page API for listing, signer, validate and submit

**Files:**
- Modify: `src/actions/invoice_list.py`. `_fetch_all_records` calls `self._list_page(first, rows)`; the new default `_list_page` returns `self.pdf_api.fetch_page(first, rows)`.
- Create: `src/actions/upload_api.py`
- Test: `tests/test_upload_api.py`

**Interfaces:**
- Produces `CoreTaxUploadApi(driver)`, each method running one async page script:
  - `fetch_page(first: int, rows: int, statuses: Optional[list]) -> {"status", "records"}`. The `TaxInvoiceStatus` filter of the captured body is set to `statuses`, or removed when `None`.
  - `signer() -> {"status", "signer_id", "signed_taxpayer_id", "providers": [{"Code", "CodeDescription"}], "error"}`
  - `validate_sign(nik: str, password: str) -> {"status", "ok": bool, "message"}`
  - `submit(record_ids: list, sign_parameter: dict, signed_taxpayer_id: str) -> {"status", "ok": bool, "message"}`. `status` is 0 when no readable answer came back.
- Produces `InvoiceListMixin._list_page(first, rows)`, which subclasses may override.

- [ ] **Step 1: write failing tests.** Use a fake driver whose `execute_async_script(script, *args)` records `(script, args)` and returns a canned value. Tests:
  - `test_fetch_page_passes_statuses`
  - `test_scripts_target_endpoints`: each script contains its endpoint path, `'vatStatus'` and `"Type: '02'"` or equivalent.
  - `test_password_only_passed_as_argument`: the literal test password is in the args of `validate_sign` and `submit`, but in no script text.
  - `test_methods_return_script_result`
  - `test_fetch_all_records_uses_list_page_hook`: a mixin subclass overriding `_list_page` is called instead of `pdf_api.fetch_page`.
- [ ] **Step 2:** `venv/Scripts/python -m pytest tests/test_upload_api.py -q`. Expected: fails on import.
- [ ] **Step 3: implement.**
  - The scripts reuse `pdf_api._POST_JS` (headers of CoreTax's latest request, replay flag).
  - The validate script returns only `{status, ok, message}` and never echoes its arguments.
  - The submit script builds its body in the page and returns `ok: j.IsSuccessful === true`, `message: j.Message`. A JSON parse failure gives `status: 0`.
  - The timeout is `SCRIPT_TIMEOUT` from `pdf_api` (300 s).
- [ ] **Step 4:** run the tests, then the full suite. Expected: pass.
- [ ] **Step 5:** commit `feat(upload): page API for listing, signer check and submit-list`.

### Task 2: UploadFakturAction and its report

**Files:**
- Create: `src/actions/upload_faktur.py`
- Test: `tests/test_upload_faktur.py`

**Interfaces:**
- Consumes `CoreTaxUploadApi` (Task 1), `InvoiceListMixin`, `InvoiceFilters`, `DataHandler.save_xlsx_sheets(filename, sheets)`.
- Produces `UploadFakturAction(tax_type, driver, browser_controller=None, masa_pajak_bulan=None, masa_pajak_tahun=None, tanggal_faktur_dari=None, tanggal_faktur_sampai=None, preview=False, sign_password="", account_name="", confirm=None)`.
  - `confirm` is `Callable[[str], bool]`.
  - `execute() -> bool`.
  - Module constants: `UPLOAD_BATCH`, `RECHECK_INTERVAL`, `RECHECK_LIMIT`, `REJECTED_PASSWORDS: set`.
  - `REPORT_COLUMNS`: Nomor Faktur, Tanggal Faktur, NPWP Pembeli, Nama Pembeli, Referensi, Harga Jual, DPP Nilai Lain, PPN, PPnBM, Status Awal, Status Akhir, Status e-Sign, Keterangan, RecordId.
  - The record fields are `TaxInvoiceNumber`, `TaxInvoiceDate`, `BuyerTIN`, `BuyerTaxpayerNameClear` (or `BuyerName`), `Reference`, `SellingPrice`, `OtherTaxBase`, `VAT`, `STLG`, `TaxInvoiceStatus`, `ESignStatus`, `RecordId`.

- [ ] **Step 1: write failing tests.** Use fake list and upload APIs like `FakeListApi` in `tests/test_get_detail_data.py`, with `_navigate_and_filter` patched to True, `time.sleep` patched, and `UPLOAD_BATCH` set to 2. Every test also asserts the password string `"rahasia-123"` is absent from all progress messages and from the caplog text.
  - `test_empty_password_stops_before_navigation`: message "Kata sandi penanda tangan untuk akun CAP belum diisi (tab Settings)".
  - `test_only_created_records_are_sent`: the list holds a CREATED and an APPROVED record; submit gets only the CREATED one.
  - `test_no_created_records_is_success`: "Tidak ada faktur CREATED pada Masa Pajak Desember 2026"; returns True; no signer, validate or submit calls.
  - `test_confirm_no_sends_nothing`: confirm returns False, so there is no validate and no submit, and the message is "Upload dibatalkan, tidak ada faktur yang dikirim".
  - `test_confirm_message_counts_and_names_account`: the message contains "3 faktur CREATED Masa Pajak Desember 2026" and "CAP".
  - `test_unsupported_provider_stops`: the provider is `"02"`, so there is no validate.
  - `test_rejected_password_validates_once_and_is_remembered`: a second run with the same account and password makes no validate call and shows "sudah ditolak CoreTax".
  - `test_changed_password_is_tried_again`
  - `test_batches_in_order_with_sign_parameter`: 5 records give batches of 2, 2 and 1. `SignParameter == {"Type": "02", "Provider": "00", "SignerID": <nik>, "SignerPassword": <pw>}`, and `signed_taxpayer_id` is passed.
  - `test_failed_batch_is_noted_and_next_batch_sent`
  - `test_unknown_batch_stops_sending_and_warns`: status 0 on batch 2, so batch 3 is not sent. The report says "Hasil tidak diketahui (koneksi), cek di CoreTax", and the final message carries the warning from the spec.
  - `test_401_refreshes_once_then_sends`
  - `test_stop_between_batches`
  - `test_recheck_polls_until_not_created`: the first re-fetch still shows CREATED and the second shows APPROVED. The re-fetch is called with `statuses=None`. The result is True, and the report holds the new `TaxInvoiceNumber`.
  - `test_recheck_gives_up_after_limit`: the result is False and the status shows CREATED.
  - `test_report_rows_and_columns`: the XLSX sheet "Upload Faktur" has exactly `REPORT_COLUMNS`, and the file name starts `upload_faktur_202612_`.
  - `test_preview_lists_and_checks_password_without_submit`: the file name starts `pratinjau_upload_faktur_202612_`, there is no submit and no confirm, the Keterangan is "Pratinjau, belum dikirim", and the message starts "Pratinjau: 3 faktur CREATED".
  - `test_exception_text_never_carries_password`: the fake submit raises `Exception(password)`. The progress and log text must not contain it, and the batch counts as unknown.
- [ ] **Step 2:** run the tests. Expected: fail on import.
- [ ] **Step 3: implement** the flow in the spec's order.
  - `_list_page` is overridden to call `upload_api.fetch_page(first, rows, self._statuses)`.
  - Batch exceptions are caught; the message names only the exception type.
  - The report is written with `DataHandler.save_xlsx_sheets`. The name suffix is `{yyyymm}_{yyyymmdd_HHMMSS}`.
- [ ] **Step 4:** run the tests, then the full suite. Expected: pass.
- [ ] **Step 5:** commit `feat(upload): Upload Faktur action with preview, batches and report`.

### Task 3: GUI wiring and Settings field

**Files:**
- Modify: `src/models/enums.py`. Add `UPLOAD_FAKTUR_PREVIEW = "Pratinjau Upload Faktur"` and `UPLOAD_FAKTUR = "Upload Faktur"`.
- Modify: `src/gui/widgets.py`. Add `UPLOAD_ACTIONS = (UPLOAD_FAKTUR_PREVIEW, UPLOAD_FAKTUR)`, with labels "Pratinjau Upload Faktur" and "Upload Faktur (tanda tangan)".
- Modify: `src/gui/app.py`:
  - a third action column, "Upload faktur";
  - in `start_process`, before anything starts: PK only ("Upload Faktur hanya untuk Pajak Keluaran"), and Masa Pajak on with month and year ("Upload Faktur memerlukan Masa Pajak (bulan dan tahun)");
  - a `create_action` branch that passes `sign_password` from the `browser_account`'s `sign_pass`, `account_name=self.browser_account` and `confirm=self._confirm_from_worker`;
  - `_confirm_from_worker(message) -> bool`, which runs `messagebox.askyesno("Konfirmasi Upload Faktur", message)` via `run_on_ui` and waits on a `threading.Event`. It returns False if stop was requested;
  - a Settings entry `sign_pass_entry` ("Kata Sandi Penanda Tangan", `show="*"`), loaded in `load_account_details` and saved in `save_settings` as `acc["sign_pass"]`.
- Test: `tests/test_gui_upload.py`, using the existing `gui_app` fixture.

- [ ] **Step 1: write failing tests.**
  - `test_upload_radios_exist_with_enum_values`
  - `test_upload_refused_for_non_pk`: there is no thread start and the error is notified.
  - `test_upload_requires_masa_pajak`
  - `test_create_action_uses_browser_account_password`: config holds accounts A (sign_pass "a") and B (sign_pass "b"); `browser_account` = "A" and the Settings menu shows "B". The action gets "a" and account "A".
  - `test_confirm_from_worker_returns_answer`: `messagebox.askyesno` patched to True or False; called from a worker thread while the test pumps `update()`.
  - `test_sign_pass_field_loads_and_saves`: `config.save` is patched, and the account dict gets `sign_pass`.
- [ ] **Step 2:** run the tests. Expected: fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** `venv/Scripts/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** commit `feat(upload): Upload Faktur menu, confirm dialog and signer password setting`.

### After the tasks

- A fresh whole-branch reviewer on the most capable model, given the Review Focus above.
- **Live check (read-only except one `validate-sign`):** run Pratinjau on account CAP, after asking the user. Expected: the list of CREATED faktur, "Kata sandi penanda tangan benar", and an XLSX. No real upload. The first real upload is run by the user.
