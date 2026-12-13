# Ambil Detail Data via API `view` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite "Ambil Detail Data (JSON/XLSX)" so it lists the filtered invoices of a menu and fetches each invoice's detail through CoreTax's `<menu>/view` API from the logged-in page. Output is XLSX (sheets `Faktur`, `Barang`, `Gagal`) or nested JSON.

**Architecture:** The navigation, list capture, list paging and 401 handling that `DownloadPDFAction` has move into a mixin, `InvoiceListMixin`, used by both actions. A new page-side client, `CoreTaxDetailApi`, replays `view` requests 8 at a time inside the page and loads reference-code labels. Pure functions in `detail_rows.py` turn a `view` payload into one `Faktur` row and its `Barang` rows. `DataHandler.save_xlsx_sheets` writes typed multi-sheet XLSX.

**Tech Stack:** Python 3, Selenium (`execute_async_script`), openpyxl, pytest, Node.js (JS tests only; skipped when `node` is missing).

**Spec:** `docs/superpowers/specs/2026-12-13-get-detail-data-api-design.md`

**Plan refinements of the spec:**
- The spec puts the payload→row functions in `detail_api.py`. The plan gives them their own module, `src/actions/detail_rows.py`, so the page-side code and the pure mapping stay separate.
- The shared part goes to `src/actions/invoice_list.py`. Tests that patched those names on `download_pdf` patch them on `invoice_list` instead. The behaviour they check is unchanged.

## Global Constraints

- The bearer token / `Authorization` header never leaves the page. No script returns headers to Python, and no log line or file contains them.
- `view` requests: 8 in parallel (`DETAIL_CONCURRENCY = 8`), 40 bodies per script call (`DETAIL_BATCH = 40`). Body: `{"RecordIdentifier": <RecordId>, "TaxpayerAggregateIdentifier": <id from the captured list body>}`, with no `EinvoiceVATStatus`.
- No click fallback. The action never opens an edit page.
- The download PDF behaviour is unchanged. All existing tests pass, with only the patch-target edits listed in Task 1.
- Test fixtures are synthetic. No real CoreTax data (names, NPWP, numbers) goes into the repo.
- User-facing strings are Indonesian and exactly as written in this plan.
- Test command: `venv/Scripts/python -m pytest tests -q`.

## Review Focus

1. **A `view` payload with no item rows, `Rows: null`, or no `FooterRow`.** Expected: the `Faktur` row is still written, with `Jumlah Baris` 0 and empty totals, and the run does not crash. A payload without `FormDataObj` makes that detail fail with "Detail tidak lengkap". Tests: Task 3.
2. **Text Excel cannot store or would evaluate.** Names or addresses with control characters (`\x0b`, `\x1f`) or starting with `=`, `+`, `-` or `@`. Expected: control characters are removed, and the text is stored as text, not as a formula. Tests: Task 4.
3. **The list order shifts or the list spans several pages, and a menu other than the chosen one is captured.** Expected: the mixin's existing behaviour, unchanged. Tests: the existing `test_download_pdf_api.py` tests run through the mixin (Task 1), plus `test_detail_falls_back_to_error_when_other_menu_captured` (Task 5).
4. **Reference labels missing, or a code absent from the map.** Expected: the raw code is written, one `PERINGATAN` line is shown, and the run continues. Tests: Tasks 3 and 5.
5. **A view answer that is unreadable:** `null`, not JSON, `IsSuccessful: false`, or HTTP 500. Expected: that detail fails with the server's message when there is one, the rest of the batch finishes, it is retried once, and then it goes to `Gagal`. Tests: Tasks 2 and 5.

---

### Task 1: Shared invoice-list mixin

Move the list part of `DownloadPDFAction` to `InvoiceListMixin` without changing behaviour.

**Files:**
- Create: `src/actions/invoice_list.py`
- Modify: `src/actions/download_pdf.py` (remove the moved members, inherit the mixin)
- Modify (patch targets only): `tests/test_download_pdf_api.py`, `tests/test_download_pdf.py`, `tests/test_invoice_filter_actions.py`

**Interfaces:**
- Produces, in `src/actions/invoice_list.py`:
  - `SESSION_EXPIRED_MESSAGE`, `STOPPED_MESSAGE` (values unchanged), `class _SessionExpired(Exception)`.
  - `LIST_PAGE_ROWS`, imported from `pdf_api` and read at module level by `_fetch_all_records`.
  - `class InvoiceListMixin` with the methods moved verbatim from `DownloadPDFAction`: `_click_menu(element)`, `_navigate_and_filter() -> bool`, `_captured_list() -> Optional[dict]`, `_with_auth_retry(call, unauthorized)`, `_fetch_all_records() -> Optional[list]`.
  - The mixin uses `self.driver`, `self.tax_type`, `self.invoice_filters`, `self.pdf_api` (a `CoreTaxPdfApi`), `self.update_progress` and `self.is_stop_requested`. It imports `time`, `apply_invoice_filters`, `InvoiceFilterError`, `By`, `ElementClickInterceptedException`, `menu_for`, `TaxType` and `log` itself.
- `download_pdf.py` keeps importing `SESSION_EXPIRED_MESSAGE`, `STOPPED_MESSAGE` and `_SessionExpired` from `invoice_list`, so `pdf_mod.<name>` still resolves. Its class becomes `class DownloadPDFAction(InvoiceListMixin, BaseAction)`.

- [ ] **Step 1: Point the tests at the new module (this is the failing test).**
  - `tests/test_download_pdf_api.py`: add `from src.actions import invoice_list as list_mod`. In `make_action`, replace `monkeypatch.setattr(pdf_mod, "LIST_PAGE_ROWS", 2)` with `monkeypatch.setattr(list_mod, "LIST_PAGE_ROWS", 2)`.
  - `tests/test_download_pdf.py`: add `import src.actions.invoice_list as list_mod`. In the `pdf_action` fixture, also do `monkeypatch.setattr(list_mod, "time", _BoundedTime())`. In `test_navigation_click_intercepted_falls_back_to_js`, patch `list_mod.apply_invoice_filters` instead of `pdf_mod.apply_invoice_filters`.
  - `tests/test_invoice_filter_actions.py`: add `import src.actions.invoice_list as list_mod`. In `ACTIONS`, change the PDF entry to `(list_mod, pdf_mod.DownloadPDFAction)`. In `test_pdf_navigate_installs_capture_before_filters`, patch `list_mod.apply_invoice_filters`.

- [ ] **Step 2: Run the three files.**
  Run: `venv/Scripts/python -m pytest tests/test_download_pdf_api.py tests/test_download_pdf.py tests/test_invoice_filter_actions.py -q`
  Expected: errors at collection, `ModuleNotFoundError: No module named 'src.actions.invoice_list'`.

- [ ] **Step 3: Create `invoice_list.py` and move the members.** Move them verbatim, docstrings included. `DownloadPDFAction.__init__` keeps setting `self.pdf_api`, `self._captured`, `_api_done` and `_api_saved`.

- [ ] **Step 4: Run the full suite.**
  Run: `venv/Scripts/python -m pytest tests -q`
  Expected: `348 passed`.

- [ ] **Step 5: Commit.**
```bash
git add src/actions/invoice_list.py src/actions/download_pdf.py tests/test_download_pdf_api.py tests/test_download_pdf.py tests/test_invoice_filter_actions.py
git commit -m "refactor(actions): move invoice list navigation and paging into InvoiceListMixin"
```

---

### Task 2: Page-side detail client and view URLs

**Files:**
- Create: `src/actions/detail_api.py`
- Modify: `src/core/config.py` (`_load_defaults`), `config/settings.yaml.example` (`urls:`)
- Test: `tests/test_detail_api.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: `_POST_JS` and `SCRIPT_TIMEOUT` from `src/actions/pdf_api.py`.
- Produces, in `src/actions/detail_api.py`:
  - `DETAIL_BATCH = 40`, `DETAIL_CONCURRENCY = 8`.
  - `VIEW_URL_KEYS: dict[TaxType, tuple[str, str]]` maps a tax type to (config key, default URL):
    - PK: `urls.CORETAX_URL_PK_DETAIL_VIEW` → `…/einvoiceportal/api/outputinvoice/view`
    - PM: `urls.CORETAX_URL_PM_DETAIL_VIEW` → `…/inputinvoice/view`
    - RPK: `urls.CORETAX_URL_RPK_DETAIL_VIEW` → `…/outputreturn/view`
    - RPM: `urls.CORETAX_URL_RPM_DETAIL_VIEW` → `…/inputreturn/view`
    - Host: `https://coretaxdjp.pajak.go.id`.
  - `view_url(tax_type) -> str`: `config.get(key) or default`. An unknown tax type uses PK.
  - `REFERENCE_TYPES = ("TRANSACTION_CODE", "EINVOICE_UNIT_MEASUREMENT", "MONTH", "E_INVOICE_TYPE", "E_INVOICE_IDENTIFICATION", "E_INVOICE_STATUS", "FACILITY_STAMP", "E_ADDITIONAL_INFO", "EINVOICE_CREDITABLE_YES", "EINVOICE_CREDITABLE_NO")`.
  - `REFERENCE_URL = "https://coretaxdjp.pajak.go.id/referencedata/api/currentreferencedata/id-ID/"`.
  - `VIEW_SCRIPT` (async; arguments: url, bodies, concurrency). Returns one `{status, payload, error}` per body, in order.
    - `payload` is `Payload` with the `FormData` key deleted.
    - Error rules:
      - `x.status !== 200` → `'HTTP ' + status`, or `'Network error'` when the status is 0.
      - Not JSON, or JSON `null` → `'Jawaban tidak terbaca'`.
      - `IsSuccessful !== true` → `j.Message || 'Gagal di server'`.
      - No `Payload` → `'Detail tidak lengkap'`.
    - Judging is wrapped in try/catch, so every request ends. Use the same pump pattern as `DOWNLOAD_SCRIPT`.
  - `REFERENCE_SCRIPT` (async; argument: the full GET URL). GET with only `Content-Type` and `Accept`. Returns `{status, codes}`, where `codes` maps `Code` → `CodeDescription` over all `Payload[].Details[]`, or `{}`.
  - `class CoreTaxDetailApi(driver)`:
    - `view(url: str, bodies: list) -> list`: sets the script timeout to `SCRIPT_TIMEOUT`, runs `VIEW_SCRIPT` with `DETAIL_CONCURRENCY`.
    - `codes() -> dict`: runs `REFERENCE_SCRIPT` with `REFERENCE_URL + ",".join(REFERENCE_TYPES)`. Returns `codes` when status is 200, else `{}`.
- Config default: `"urls"` with the four `*_DETAIL_VIEW` keys above. The example file gains `CORETAX_URL_RPK_DETAIL_VIEW` and `CORETAX_URL_RPM_DETAIL_VIEW` after the PM view line.

- [ ] **Step 1: Write the failing tests.** Fake-driver tests follow the `FakeApiPage` pattern of `tests/test_pdf_api.py`. Node tests mirror its `NODE_HARNESS`; the fake XHR answers by `JSON.parse(body).RecordIdentifier`.
```python
def test_view_url_defaults_and_config(monkeypatch): ...
    # view_url(TaxType.RETUR_PAJAK_MASUKAN) == ".../einvoiceportal/api/inputreturn/view"
    # with config urls.CORETAX_URL_PK_DETAIL_VIEW = "https://x/view": view_url(PAJAK_KELUARAN) == "https://x/view"
def test_view_runs_script_with_concurrency_and_timeout(): ...
    # execute_async_script called with (VIEW_SCRIPT, url, bodies, 8); set_script_timeout(SCRIPT_TIMEOUT) first
def test_codes_returns_map_on_200_and_empty_otherwise(): ...
    # {"status": 200, "codes": {"TD.00304": "04 - DPP Nilai Lain"}} -> that dict; {"status": 500, "codes": {}} -> {}
    # URL argument ends with "TRANSACTION_CODE,EINVOICE_UNIT_MEASUREMENT,MONTH,..." (REFERENCE_TYPES order)
@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_view_script_keeps_order_and_drops_form_data(tmp_path): ...
    # answers: r0 -> 200 {"IsSuccessful":true,"Payload":{"RecordId":"r0","FormData":"{...}","FormDataObj":{}}}, r1 -> same for r1
    # result[0]["payload"] == {"RecordId": "r0", "FormDataObj": {}} ; result[1]["payload"]["RecordId"] == "r1"
@pytest.mark.skipif(...)
def test_view_script_reports_unreadable_answers(tmp_path): ...
    # r0 "null" -> error "Jawaban tidak terbaca"; r1 "<html>" -> "Jawaban tidak terbaca";
    # r2 {"IsSuccessful":false,"Message":"Data tidak ditemukan"} -> "Data tidak ditemukan";
    # r3 status 500 -> "HTTP 500"; r4 {"IsSuccessful":true} -> "Detail tidak lengkap"; all with payload None; output != "NOFINISH"
@pytest.mark.skipif(...)
def test_view_script_runs_at_most_concurrency_requests(tmp_path): ...
    # 10 bodies, concurrency 3: the fake XHR records the max number open at once == 3
```
  In `tests/test_config.py`:
```python
def test_defaults_include_detail_view_urls(): ...
    # Config()._load_defaults(); config.get("urls.CORETAX_URL_RPK_DETAIL_VIEW") ends with "/einvoiceportal/api/outputreturn/view"
```

- [ ] **Step 2: Run them.**
  Run: `venv/Scripts/python -m pytest tests/test_detail_api.py tests/test_config.py -q`
  Expected: `test_detail_api.py` errors with `ModuleNotFoundError: No module named 'src.actions.detail_api'`; `test_defaults_include_detail_view_urls` fails.

- [ ] **Step 3: Implement `detail_api.py`, the config default and the example keys.**

- [ ] **Step 4: Run them again.**
  Run: `venv/Scripts/python -m pytest tests/test_detail_api.py tests/test_config.py -q`
  Expected: all pass.

- [ ] **Step 5: Commit.**
```bash
git add src/actions/detail_api.py src/core/config.py config/settings.yaml.example tests/test_detail_api.py tests/test_config.py
git commit -m "feat(detail): page-side CoreTax view client, reference labels and view URLs"
```

---

### Task 3: Payload → `Faktur` / `Barang` rows

**Files:**
- Create: `src/actions/detail_rows.py`
- Test: `tests/test_detail_rows.py`

**Interfaces:**
- Consumes: `TaxType`.
- Produces, in `src/actions/detail_rows.py`:
  - Column lists of `(key, header)` tuples, in this order:
    - `FAKTUR_COLUMNS` (PK/PM):
      - `nomor_faktur` "Nomor Faktur"
      - `tanggal_faktur` "Tanggal Faktur"
      - `masa` "Masa"
      - `tahun` "Tahun"
      - `status` "Status"
      - `jenis_faktur` "Jenis Faktur"
      - `kode_transaksi` "Kode Transaksi"
      - `referensi` "Referensi"
      - `npwp_penjual` "NPWP Penjual"
      - `nama_penjual` "Nama Penjual"
      - `alamat_penjual` "Alamat Penjual"
      - `npwp_pembeli` "NPWP Pembeli"
      - `nama_pembeli` "Nama Pembeli"
      - `alamat_pembeli` "Alamat Pembeli"
      - `keterangan_tambahan` "Keterangan Tambahan"
      - `cap_fasilitas` "Cap Fasilitas"
      - `jumlah_baris` "Jumlah Baris"
      - `total_harga` "Total Harga"
      - `total_diskon` "Total Diskon"
      - `total_dpp` "DPP"
      - `total_dpp_nilai_lain` "DPP Nilai Lain"
      - `total_ppn` "PPN"
      - `total_ppnbm` "PPnBM"
    - `RETUR_FAKTUR_COLUMNS` (RPK/RPM):
      - `nomor_retur` "Nomor Retur"
      - `tanggal_retur` "Tanggal Retur"
      - `masa_pelaporan` "Masa Pelaporan"
      - `nomor_faktur` "Nomor Faktur"
      - `tanggal_faktur` "Tanggal Faktur"
      - `masa_faktur` "Masa Faktur"
      - `tahun_faktur` "Tahun Faktur"
      - `status` "Status"
      - `kode_transaksi` "Kode Transaksi"
      - `dapat_dikreditkan` "Dapat Dikreditkan"
      - `npwp_penjual` "NPWP Penjual"
      - `nama_penjual` "Nama Penjual"
      - `npwp_pembeli` "NPWP Pembeli"
      - `nama_pembeli` "Nama Pembeli"
      - `alamat_pembeli` "Alamat Pembeli"
      - `jumlah_baris` "Jumlah Baris"
      - `total_dpp_retur` "DPP Retur"
      - `total_dpp_nilai_lain_retur` "DPP Nilai Lain Retur"
      - `total_ppn_retur` "PPN Retur"
      - `total_ppnbm_retur` "PPnBM Retur"
    - `BARANG_KEY_COLUMNS`, the invoice columns repeated on each item row:
      - `nomor_faktur` "Nomor Faktur"
      - `tanggal_faktur` "Tanggal Faktur"
      - `npwp_lawan_transaksi` "NPWP Lawan Transaksi"
      - `nama_lawan_transaksi` "Nama Lawan Transaksi"
      - Returns put `nomor_retur` "Nomor Retur" first.
    - `BARANG_COLUMNS`, the item's own columns:
      - `no` "No"
      - `jenis` "Jenis"
      - `kode` "Kode"
      - `nama` "Nama Barang/Jasa"
      - `jumlah` "Jumlah"
      - `satuan` "Satuan"
      - `harga_satuan` "Harga Satuan"
      - `total_harga` "Total Harga"
      - `diskon` "Diskon"
      - `dpp` "DPP"
      - `dpp_nilai_lain` "DPP Nilai Lain"
      - `tarif_ppn` "Tarif PPN"
      - `ppn` "PPN"
      - `tarif_ppnbm` "Tarif PPnBM"
      - `ppnbm` "PPnBM"
    - `RETUR_BARANG_COLUMNS`: `BARANG_COLUMNS` followed by:
      - `jumlah_retur` "Jumlah Retur"
      - `diskon_retur` "Diskon Retur"
      - `dpp_retur` "DPP Retur"
      - `dpp_nilai_lain_retur` "DPP Nilai Lain Retur"
      - `ppn_retur` "PPN Retur"
      - `ppnbm_retur` "PPnBM Retur"
    - `GAGAL_COLUMNS`:
      - `nomor` "Nomor Faktur/Retur"
      - `record_id` "RecordId"
      - `alasan` "Alasan"
  - `is_return(tax_type) -> bool`: True for RPK and RPM.
  - `columns_for(tax_type) -> tuple[list, list]`: returns `(faktur_columns, barang_columns)`. For returns, the `Barang` columns are `[("nomor_retur", "Nomor Retur")] + BARANG_KEY_COLUMNS + RETUR_BARANG_COLUMNS`; otherwise `BARANG_KEY_COLUMNS + BARANG_COLUMNS`.
  - `class IncompleteDetail(Exception)`: raised when the payload has no `FormDataObj`. Its message is `"Detail tidak lengkap"`.
  - `rows_from_payload(payload: dict, tax_type, codes: dict) -> tuple[dict, list[dict]]`: returns the `Faktur` row and the `Barang` rows, keyed by the column keys.
    - Field sources are as in the spec's "Sasaran 4". Totals come from `FooterRow`.
    - `label(code) = codes.get(code, code)` when `code` is not empty, else `""`.
    - Dates: `datetime.date` from the first 10 characters (`YYYY-MM-DD`). `0001-01-01`, empty or unparseable → `None`. No time-zone conversion.
    - Numbers are written as given (int/float). A missing number → `None`.
    - NPWP and invoice numbers stay `str`.
    - `jenis`: `GOODS` → "Barang", `SERVICES` → "Jasa", anything else as given.
    - `no`: 1-based.
    - The counterparty is the buyer for PK/RPK and the seller for PM/RPM.
      - Invoice buyer: `BuyerInformationData.BuyerTIN` and the first non-empty of `BuyerTaxpayerNameInClear`, `BuyerTaxpayerName`, `Payload.BuyerName`. Seller: `Payload.SellerTIN` and `Payload.SellerName`.
      - Return: buyer `TransactionDocumentData.BuyerTIN` / `BuyerName`, seller `TIN` / `Name`.
    - `Rows` None or missing → `[]`. `FooterRow` missing → totals `None`. `jumlah_baris = len(rows)`.
  - `json_record(faktur: dict, barang: list, tax_type) -> dict`: returns `faktur` plus `"barang"`, a list of the item rows without the `BARANG_KEY_COLUMNS` and `nomor_retur` keys. Dates become ISO strings.

- [ ] **Step 1: Write the failing tests.** Build synthetic payloads in the test file with helpers `invoice_payload(**over)` and `return_payload(**over)`. They follow the spec's field lists; use made-up values such as NPWP `"0012345678901000"` and name `"PT CONTOH"`.
```python
def test_invoice_faktur_row_maps_fields_and_labels(): ...
    # codes {"TD.00304": "04 - DPP Nilai Lain", "TD.00712": "Desember", "TD.00400": "Normal"}
    # faktur["kode_transaksi"] == "04 - DPP Nilai Lain"; ["masa"] == "Desember"; ["tanggal_faktur"] == date(2026, 12, 10)
    # ["npwp_pembeli"] == "0012345678901000" (str); ["total_dpp"] == 1000000.0; ["jumlah_baris"] == 2
def test_buyer_name_prefers_clear_name(): ...  # BuyerTaxpayerNameInClear "PT CONTOH" over "PT C*****"; empty clear -> masked name
def test_unknown_code_is_written_raw(): ...    # codes {} -> faktur["kode_transaksi"] == "TD.00304"; empty code -> ""
def test_barang_rows_for_output_invoice_use_buyer(): ...
    # barang[0] == {"nomor_faktur": ..., "tanggal_faktur": date(...), "npwp_lawan_transaksi": <buyer>, "nama_lawan_transaksi": <buyer>,
    #               "no": 1, "jenis": "Barang", "kode": "000000", "nama": "SABUN", "jumlah": 2.0, "satuan": "Lainnya", ...}
def test_barang_rows_for_input_invoice_use_seller(): ...
def test_return_rows_map_return_fields(): ...
    # RPM payload with ReportingPeriod "0001-01-01T00:00:00" -> faktur["masa_pelaporan"] is None
    # faktur["total_ppn_retur"] == FooterRow.ReturnVATTotal; barang row has "nomor_retur" and "ppn_retur", rows with TaxBase 0 keep 0
def test_payload_without_rows_or_footer(): ...   # Rows None, no FooterRow -> barang == [], jumlah_baris 0, total_dpp None
def test_payload_without_form_data_obj_is_incomplete(): ...  # pytest.raises(IncompleteDetail, match="Detail tidak lengkap")
def test_columns_for_return_and_invoice(): ...   # columns_for(RPK)[1][0] == ("nomor_retur", "Nomor Retur"); keys unique per list
def test_json_record_nests_items_without_key_columns(): ...
    # rec["barang"][0] has "nama", no "nomor_faktur"/"npwp_lawan_transaksi"; rec["tanggal_faktur"] == "2026-12-10"
```

- [ ] **Step 2: Run them.**
  Run: `venv/Scripts/python -m pytest tests/test_detail_rows.py -q`
  Expected: errors with `ModuleNotFoundError: No module named 'src.actions.detail_rows'`.

- [ ] **Step 3: Implement `detail_rows.py`.**

- [ ] **Step 4: Run them again.**
  Run: `venv/Scripts/python -m pytest tests/test_detail_rows.py -q`
  Expected: all pass.

- [ ] **Step 5: Commit.**
```bash
git add src/actions/detail_rows.py tests/test_detail_rows.py
git commit -m "feat(detail): map CoreTax view payloads to Faktur and Barang rows"
```

---

### Task 4: Typed multi-sheet XLSX

**Files:**
- Modify: `src/utils/data_handler.py` (add the method; `save_xlsx` is unchanged)
- Test: `tests/test_data_handler.py`

**Interfaces:**
- Produces: `DataHandler.save_xlsx_sheets(sheets: Dict[str, Tuple[List[Tuple[str, str]], List[Dict]]], filename: str) -> str`.
  - Each sheet name maps to `(columns, rows)`, where `columns` is the `(key, header)` list from Task 3. Writes `self.xlsx_dir / filename` with openpyxl and returns the path as `str`.
  - Row 1 holds the headers in bold, panes are frozen at `A2`, and column width is `min(max text length + 2, 50)`.
  - Values:
    - `str` is written as text: illegal control characters are removed with `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE`, and `cell.data_type = "s"` is set, so a leading `=` is never a formula.
    - `datetime.date` is written as a date with `number_format = "dd-mm-yyyy"`.
    - `int`/`float` are written as numbers.
    - `bool` is written as is, and `None` as an empty cell.
  - A sheet with no rows still gets its header row.

- [ ] **Step 1: Write the failing tests.** Read the file back with `openpyxl.load_workbook`.
```python
def test_save_xlsx_sheets_keeps_types(tmp_path): ...
    # rows [{"npwp": "0012345678901000", "tgl": date(2026, 12, 10), "dpp": 1000000.5, "n": 3}]
    # cell values: "0012345678901000" (str), datetime(2026, 12, 10) with number_format "dd-mm-yyyy", 1000000.5, 3
    # sheet names in order ["Faktur", "Barang"]; header row == ["NPWP", "Tanggal", "DPP", "N"]
def test_save_xlsx_sheets_writes_empty_sheet_with_headers(tmp_path): ...
def test_save_xlsx_sheets_text_is_never_a_formula(tmp_path): ...    # "=SUM(A1)" reads back as "=SUM(A1)", data_type "s"
def test_save_xlsx_sheets_strips_control_characters(tmp_path): ...  # "PT\x0bCONTOH\x1f" -> "PTCONTOH"
```
  Point the handler at `tmp_path` with `h = DataHandler(); h.xlsx_dir = tmp_path`.

- [ ] **Step 2: Run them.**
  Run: `venv/Scripts/python -m pytest tests/test_data_handler.py -q`
  Expected: the four new tests fail with `AttributeError: 'DataHandler' object has no attribute 'save_xlsx_sheets'`.

- [ ] **Step 3: Implement `save_xlsx_sheets`.**

- [ ] **Step 4: Run them again.**
  Run: `venv/Scripts/python -m pytest tests/test_data_handler.py -q`
  Expected: all pass.

- [ ] **Step 5: Commit.**
```bash
git add src/utils/data_handler.py tests/test_data_handler.py
git commit -m "feat(data): typed multi-sheet XLSX writer"
```

---

### Task 5: `GetDetailDataAction` through the view API, and GUI filters

**Files:**
- Rewrite: `src/actions/get_detail_data.py`
- Modify: `src/gui/app.py` (`create_action`: the two `GET_DETAIL_DATA_*` branches pass `**filter_kwargs`)
- Test: `tests/test_get_detail_data.py`

**Interfaces:**
- Consumes:
  - `InvoiceListMixin`, `SESSION_EXPIRED_MESSAGE`, `STOPPED_MESSAGE` and `_SessionExpired` (Task 1).
  - `CoreTaxPdfApi`, `menu_for` (pdf_api).
  - `CoreTaxDetailApi`, `DETAIL_BATCH` and `view_url` (Task 2).
  - `rows_from_payload`, `columns_for`, `json_record`, `IncompleteDetail` and `GAGAL_COLUMNS` (Task 3).
  - `save_xlsx_sheets` (Task 4) and `DataHandler.save_json`.
- Produces:
  - `class GetDetailDataAction(InvoiceListMixin, BaseAction)` with `__init__(self, tax_type, driver, output_format="json", browser_controller=None, masa_pajak_bulan=None, masa_pajak_tahun=None, tanggal_faktur_dari=None, tanggal_faktur_sampai=None)`.
  - It sets `self.invoice_filters`, `self.data_handler`, `self.pdf_api = CoreTaxPdfApi(driver)` and `self.detail_api = CoreTaxDetailApi(driver)`.
  - It keeps nothing from the old class (`extract_detail_data` and `close_detail_modal` are deleted).
- Messages (exact):
  - `CAPTURE_MISSING_MESSAGE = "ERROR: Request daftar CoreTax tidak tertangkap, muat ulang halaman lalu coba lagi"`
  - `EMPTY_MESSAGE = "ERROR: Tidak ada data untuk diambil detailnya"`
  - `CODES_WARNING = "PERINGATAN: Label kode CoreTax tidak termuat, kode ditulis apa adanya"`
  - Progress per batch: `f"Detail {done} / {total}"` at `30 + 65 * done // total`.
  - Failure log: `f"Gagal ambil detail {nomor}: {reason}"`, where `nomor` is the record's `menu_for(tax_type).letter_field`, falling back to `RecordId`.
  - Final: `f"Selesai! {n} faktur, {m} baris barang, {k} gagal. File: {path}"` at 100.
  - Browser error: `f"ERROR: Pengambilan detail terhenti ({reason}). {n} faktur sudah diambil, belum disimpan; jalankan ulang."`, where `reason` is the first line of `e.msg` or `str(e)`.
- Flow of `execute() -> bool`:
  1. `update_progress("Navigasi ke Dashboard...", 5)`, then `_navigate_and_filter()`. On `False`, return `False`.
  2. `self._captured = self._captured_list()`. If it is None: `CAPTURE_MISSING_MESSAGE`, return `False`.
  3. `records = self._fetch_all_records()`. If it is None, return `False`. If it is `[]`: `EMPTY_MESSAGE`, return `False`.
  4. `codes = self.detail_api.codes()`. On an exception or `{}`: log and show `CODES_WARNING` and continue with `{}`.
  5. Taxpayer id from `self._captured["body"]["TaxpayerAggregateIdentifier"]`. Body per record: `{"RecordIdentifier": r["RecordId"], "TaxpayerAggregateIdentifier": tp}`.
  6. Fetch in batches of `DETAIL_BATCH`, calling `is_stop_requested()` before each batch (Stop → `STOPPED_MESSAGE`, return `False`, no file). Each batch runs through `_with_auth_retry(lambda: self.detail_api.view(url, bodies), lambda answers: any(a.get("status") == 401 for a in answers))`.
     - An answer with a `payload` is passed to `rows_from_payload`; `IncompleteDetail` makes it a failure with that message.
     - An answer without a `payload` fails with `error or "Tidak ada data"`.
  7. Failures are retried once, in batches, without progress; the remaining ones go to `Gagal` and the log.
  8. Rows are kept in list order.
  9. Save to `data/{xlsx|json}/detail_{menu_for(tax_type).folder}{self.invoice_filters.filename_suffix()}_{YYYYMMDD_HHMMSS}.{xlsx|json}`.
     - XLSX: sheets `Faktur` and `Barang`, plus `Gagal` only if there are failures, all via `save_xlsx_sheets` with `columns_for(tax_type)`.
     - JSON: `save_json([json_record(...) ...], filename)`.
  10. Return `False` when every record failed (no file is written then), else `True`.
  - `_SessionExpired` → `SESSION_EXPIRED_MESSAGE`, `False`. `WebDriverException` → the browser error message, `False`. No file in either case.

- [ ] **Step 1: Write the failing tests.**
  - Fakes: a `FakeListApi` like `FakePdfApi` in `tests/test_download_pdf_api.py` (pages, captured, `refresh_auth`), and a `FakeDetailApi` (`view(url, bodies)` answering from a function; `codes()`).
  - Fixture `make_action(api, detail, tax_type=PAJAK_KELUARAN, output="xlsx")`:
    - patches `list_mod.LIST_PAGE_ROWS = 2` and `detail module DETAIL_BATCH = 2`;
    - sets `a.data_handler.xlsx_dir` and `json_dir` to `tmp_path`;
    - sets `a._navigate_and_filter = lambda: True` and collects messages.
  - Payloads come from the Task 3 test helpers. Move them to `tests/detail_payloads.py` so both files import them.
```python
def test_xlsx_has_faktur_and_barang_in_list_order(make_action, tmp_path): ...
    # 3 records over 2 list pages -> Faktur rows in RecordId order, Barang rows = sum of item rows, no "Gagal" sheet
    # messages[-1] startswith "Selesai! 3 faktur, 6 baris barang, 0 gagal. File: " and the file name starts with "detail_pajak_keluaran_"
def test_view_bodies_carry_record_and_taxpayer_only(make_action): ...  # == {"RecordIdentifier": "r1", "TaxpayerAggregateIdentifier": "tp"}
def test_json_output_is_nested(make_action, tmp_path): ...
def test_failed_detail_retried_once_then_in_gagal_sheet(make_action, tmp_path, monkeypatch): ...
    # r2 always {"status": 200, "payload": None, "error": "Data tidak ditemukan"} -> requested twice; Gagal row ("04002", "r2", "Data tidak ditemukan")
    # log.error got "Gagal ambil detail 04002: Data tidak ditemukan"; final message has "1 gagal"
def test_incomplete_payload_is_a_failure(make_action): ...   # payload without FormDataObj -> Gagal reason "Detail tidak lengkap"
def test_all_failed_returns_false_and_writes_nothing(make_action, tmp_path): ...
def test_401_refreshes_and_retries_view(make_action): ...
def test_401_twice_stops_with_session_message(make_action, tmp_path): ...    # messages[-1] == SESSION_EXPIRED_MESSAGE, no file
def test_browser_error_reports_count_and_writes_nothing(make_action, tmp_path): ...
    # second view call raises WebDriverException("script timeout") -> messages[-1] ==
    # "ERROR: Pengambilan detail terhenti (script timeout). 2 faktur sudah diambil, belum disimpan; jalankan ulang."
def test_stop_between_batches_writes_nothing(make_action, tmp_path): ...       # messages[-1] == STOPPED_MESSAGE
def test_missing_capture_is_an_error(make_action): ...                          # captured None -> CAPTURE_MISSING_MESSAGE, False, no view call
def test_detail_falls_back_to_error_when_other_menu_captured(make_action): ...   # PM action, captured URL .../outputinvoice/list -> CAPTURE_MISSING_MESSAGE
def test_empty_list_is_an_error(make_action): ...                               # EMPTY_MESSAGE
def test_codes_failure_warns_and_writes_raw_codes(make_action, tmp_path): ...   # codes() raises -> CODES_WARNING in messages, Faktur "Kode Transaksi" == "TD.00304"
def test_return_menu_uses_return_columns_and_url(make_action, tmp_path): ...    # RPK: view url ends "outputreturn/view", Faktur header starts "Nomor Retur"
def test_gui_passes_filters_to_detail_action(): ...
    # CoreTaxAutoGUI.create_action(fake_self) with fake_self.selected_action = ActionType.GET_DETAIL_DATA_XLSX and
    # invoice_filters InvoiceFilters(None, "2026", date(2026,12,1), date(2026,12,10)) -> action.invoice_filters equals it, output_format "xlsx"
```

- [ ] **Step 2: Run them.**
  Run: `venv/Scripts/python -m pytest tests/test_get_detail_data.py -q`
  Expected: failures. The old class has no `invoice_filters`/`pdf_api` and its `__init__` rejects the filter keywords (`TypeError`), and the GUI test fails the same way.

- [ ] **Step 3: Rewrite `get_detail_data.py` and pass `**filter_kwargs` in `create_action`.**

- [ ] **Step 4: Run the full suite.**
  Run: `venv/Scripts/python -m pytest tests -q`
  Expected: all pass.

- [ ] **Step 5: Commit.**
```bash
git add src/actions/get_detail_data.py src/gui/app.py tests/test_get_detail_data.py tests/detail_payloads.py tests/test_detail_rows.py
git commit -m "feat(detail): fetch invoice details through the CoreTax view API"
```

---

### Task 6: Live verification on CoreTax

**Files:**
- Scratch only (outside the repo): a verify script in the session scratchpad that launches `BrowserController`, opens `e-invoice-dashboard`, and runs `GetDetailDataAction` with `output_format="xlsx"`.

- [ ] **Step 1: Run four live checks** with the account in `config/settings.yaml`. Use the same filters as the PDF verification:
  - PK, Tanggal Faktur 10-12-2026
  - PM, Masa "Semua" Tahun "2026"
  - RPK, 28-11-2026..03-12-2026
  - RPM, 06-08-2026
  Also run one JSON output (PK).

- [ ] **Step 2: Check each XLSX with openpyxl.**
  Expected:
  - The `Faktur` row count equals the list count (35 for PK; 255 for PM, as measured during the probe, unless CoreTax data changed).
  - No `Gagal` sheet.
  - For every invoice, `|Faktur total − sum(Barang)| ≤ 1` for DPP, DPP Nilai Lain, PPN and PPnBM (Retur columns for RPK/RPM).
  - NPWP cells are text with 16 digits.
  - Dates are dates.

- [ ] **Step 3: Record the elapsed time per run.**
  Expected: PM 2026 detail phase under 15 s.

- [ ] **Step 4: Check that no token leaked.**
  Run: `grep -cE "Bearer|Authorization|eyJ" logs/coretax_auto_<date>.log` and the verify log.
  Expected: `0` in every file.

- [ ] **Step 5: Ledger.** Record the results in the ledger. No commit unless a fix was needed; a fix gets its own RED→GREEN test and commit.
