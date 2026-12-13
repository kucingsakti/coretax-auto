# Download PDF cepat via API dan folder per Tanggal Faktur — Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mode Otomatis Download PDF mengambil daftar faktur dan PDF langsung dari API CoreTax lewat sesi browser (paralel 4), lalu menyimpan setiap PDF ke `data/pdf/<jenis>/<YYYY-MM-DD>/`.

**Architecture:** Modul baru `src/actions/pdf_api.py` berisi dua bagian:
- logika murni: pemetaan menu, body request, path tujuan;
- `CoreTaxPdfApi`: menjalankan script di halaman, dan token tetap di dalam halaman.

`DownloadPDFAction` memasang penangkap request sebelum filter diterapkan. Kalau request daftar tertangkap, aksi memakai jalur API; kalau tidak, ia kembali ke cara klik per baris yang lama. `_rename_file` (cara lama dan mode Manual) juga menyimpan ke folder jenis/tanggal.

**Tech Stack:** Python 3.12, Selenium (`execute_script`/`execute_async_script`), pytest.

**Spec:** docs/superpowers/specs/2026-12-13-download-pdf-api-design.md

## Global Constraints

- Tidak ada dependensi baru.
- Token / header `Authorization` tidak pernah keluar dari halaman: tidak dikembalikan ke Python, tidak dicatat di log, tidak ditulis ke file.
- `DOWNLOAD_CONCURRENCY = 4`, `DOWNLOAD_BATCH = 12`, `LIST_PAGE_ROWS = 500`.
- Folder jenis: `pajak_keluaran`, `pajak_masukan`, `retur_pajak_keluaran`, `retur_pajak_masukan`. Folder tanggal `YYYY-MM-DD` diambil dari 10 karakter pertama `TaxInvoiceDate` tanpa konversi zona waktu. Kalau tanggal tidak ada atau tidak valid, foldernya `tanpa-tanggal`.
- Nama file: `{pk|pm|rpk|rpm}-{referensi}-{dd-mm-yyyy}-{nama lawan}-{nomor faktur}.pdf`. Retur memakai `ReturnNumber` sebagai referensi. Komponen yang kosong diisi `unknown`.
- Pesan untuk user dalam bahasa Indonesia, persis seperti spec:
  - `ERROR: Tidak ada data untuk didownload`
  - `ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi`
  - `Request daftar CoreTax tidak tertangkap, memakai cara klik per baris`
  - `Selesai! {n} PDF diunduh, {m} dilewati (sudah ada), {k} gagal`
- File yang sudah ada dilewati. Penulisan file selalu lewat `<target>.part` yang kemudian di-rename.
- Cek Import, Get Data, XLSX dan XML Monitoring tidak berubah.

## Review Focus

1. **Nama lawan transaksi sangat panjang** (misalnya >200 karakter) bisa melewati batas path Windows. Komponen nama dipotong maksimal 80 karakter. Diuji oleh `test_pdf_target_sanitizes_and_caps_name` (Task 1).
2. **Target yang sama muncul dua kali dalam satu run** (record ganda, atau baris bergeser saat paging). File cukup diunduh sekali, dan duplikatnya dihitung "dilewati". Diuji oleh `test_duplicate_targets_download_once` (Task 4).
3. **Record dengan ID kosong** (misalnya draft tanpa `DocumentFormAggregateIdentifier`). `download_body` tidak boleh crash; record dihitung gagal dengan alasan dari server. Diuji oleh `test_download_body_tolerates_missing_fields` (Task 1) dan `test_failed_record_retried_once_then_reported` (Task 4).
4. **Token kedaluwarsa di tengah run panjang.** Aplikasi melakukan refresh, mencoba ulang sekali, lalu berhenti dengan pesan sesi kalau tetap gagal. Diuji oleh `test_401_refreshes_auth_and_retries` dan `test_401_twice_stops_with_session_error` (Task 4).
5. **User menekan Stop di tengah run.** Proses berhenti sebelum batch berikutnya, dan `.part` tidak tertinggal. Diuji oleh `test_stop_between_batches` dan `test_no_part_files_left` (Task 4).

---

### Task 1: Logika murni `pdf_api` (menu, body, path)

**Files:**
- Create: `src/actions/pdf_api.py`
- Modify: `src/actions/download_pdf.py` (`_sanitize_filename` memanggil `sanitize_part`)
- Test: `tests/test_pdf_api.py`

**Interfaces:**
- Produces:
  - `PdfMenu` (NamedTuple: `list_path: str, menu_type: str, letter_field: str, name_field: str, folder: str, prefix: str`)
  - `PDF_MENUS: dict[TaxType, PdfMenu]`
  - `sanitize_part(text: Optional[str]) -> str`
  - `date_folder(text: Optional[str]) -> str`
  - `download_body(record: dict, tax_type: TaxType, taxpayer_id: str) -> dict`
  - `pdf_target(record: dict, tax_type: TaxType, base_dir: Path) -> Path`
  - Konstanta `NAME_MAX = 80` dan `NO_DATE_FOLDER = "tanpa-tanggal"`.

Nilai `PDF_MENUS` (dari spec):

| TaxType | list_path | menu_type | letter_field | name_field | folder | prefix |
|---|---|---|---|---|---|---|
| PAJAK_KELUARAN | `outputinvoice/list` | `Outgoing` | `TaxInvoiceNumber` | `BuyerTaxpayerNameClear` | `pajak_keluaran` | `pk` |
| PAJAK_MASUKAN | `inputinvoice/list` | `Input` | `TaxInvoiceNumber` | `SellerTaxpayerName` | `pajak_masukan` | `pm` |
| RETUR_PAJAK_KELUARAN | `outputreturn/list` | `OutgoingReturn` | `ReturnNumber` | `BuyerTaxpayerNameClear` | `retur_pajak_keluaran` | `rpk` |
| RETUR_PAJAK_MASUKAN | `inputreturn/list` | `InputReturn` | `ReturnNumber` | `SellerTaxpayerName` | `retur_pajak_masukan` | `rpm` |

- [ ] **Step 1: Tulis tes yang gagal** di `tests/test_pdf_api.py`. Fixture record diambil dari temuan live di spec:

```python
PK = {"RecordId": "r1", "AggregateIdentifier": "a1", "DocumentFormAggregateIdentifier": "d1",
      "TaxInvoiceNumber": "04002600532602684", "Reference": "984-26-0045671",
      "TaxInvoiceDate": "2026-12-11T00:00:00+07:00", "LastUpdatedDate": "2026-12-12T18:09:23+07:00",
      "TaxInvoiceStatus": "APPROVED", "BuyerTaxpayerNameClear": "ENAK JAYA BERSAMA"}
RPK = {**PK, "ReturnNumber": "RET042600044282429", "TaxInvoiceNumber": "04002600478740818",
       "TaxInvoiceDate": "2026-11-12T00:00:00+07:00", "BuyerTaxpayerNameClear": "MODELLO"}

def test_download_body_output_tax():
    assert download_body(PK, TaxType.PAJAK_KELUARAN, "tp") == {
        "EInvoiceRecordIdentifier": "r1", "EInvoiceAggregateIdentifier": "a1",
        "DocumentAggregateIdentifier": "d1", "TaxpayerAggregateIdentifier": "tp",
        "LetterNumber": "04002600532602684", "DocumentDate": "2026-12-12T18:09:23",
        "EInvoiceMenuType": "Outgoing", "TaxInvoiceStatus": "APPROVED"}

@pytest.mark.parametrize("tax_type, menu_type, letter", [
    (TaxType.PAJAK_MASUKAN, "Input", "04002600478740818"),
    (TaxType.RETUR_PAJAK_KELUARAN, "OutgoingReturn", "RET042600044282429"),
    (TaxType.RETUR_PAJAK_MASUKAN, "InputReturn", "RET042600044282429")])
def test_download_body_menu_type_and_letter(tax_type, menu_type, letter):
    body = download_body(RPK, tax_type, "tp")
    assert (body["EInvoiceMenuType"], body["LetterNumber"]) == (menu_type, letter)

def test_download_body_tolerates_missing_fields():
    body = download_body({"RecordId": "r1"}, TaxType.PAJAK_KELUARAN, "tp")
    assert body["DocumentAggregateIdentifier"] is None and body["DocumentDate"] is None

def test_pdf_target_output_tax(tmp_path):
    assert pdf_target(PK, TaxType.PAJAK_KELUARAN, tmp_path) == (
        tmp_path / "pajak_keluaran" / "2026-12-11"
        / "pk-984-26-0045671-11-12-2026-ENAK_JAYA_BERSAMA-04002600532602684.pdf")

def test_pdf_target_return_uses_return_number(tmp_path):
    assert pdf_target(RPK, TaxType.RETUR_PAJAK_KELUARAN, tmp_path) == (
        tmp_path / "retur_pajak_keluaran" / "2026-11-12"
        / "rpk-RET042600044282429-12-11-2026-MODELLO-04002600478740818.pdf")

def test_pdf_target_input_uses_seller_name(tmp_path):
    record = {**PK, "SellerTaxpayerName": "SUSANTI MEGAH"}
    assert "-SUSANTI_MEGAH-" in pdf_target(record, TaxType.PAJAK_MASUKAN, tmp_path).name

def test_pdf_target_without_date(tmp_path):
    target = pdf_target({**PK, "TaxInvoiceDate": None}, TaxType.PAJAK_KELUARAN, tmp_path)
    assert target.parent.name == "tanpa-tanggal" and "-unknown-" in target.name

def test_pdf_target_sanitizes_and_caps_name(tmp_path):
    record = {**PK, "BuyerTaxpayerNameClear": 'PT A/B:C "D" ' + "X" * 300}
    name = pdf_target(record, TaxType.PAJAK_KELUARAN, tmp_path).name
    nama = name.split("-11-12-2026-")[1].rsplit("-04002600532602684", 1)[0]
    assert nama.startswith("PT_A_B_C_D_") and len(nama) == 80

@pytest.mark.parametrize("text, folder", [
    ("2026-12-01T00:00:00+07:00", "2026-12-01"), ("11-12-2026", "2026-12-11"),
    (None, "tanpa-tanggal"), ("", "tanpa-tanggal"), ("bukan tanggal", "tanpa-tanggal")])
def test_date_folder(text, folder):
    assert date_folder(text) == folder

def test_sanitize_part_matches_old_behavior():
    assert sanitize_part("PT  Maju / Jaya\n") == "PT_Maju_Jaya"
    assert sanitize_part(None) == "unknown" and sanitize_part("") == "unknown"
```

- [ ] **Step 2: Jalankan tes, pastikan gagal**

Run: `venv/Scripts/python -m pytest tests/test_pdf_api.py -q`
Expected: FAIL / ERROR, `ModuleNotFoundError: No module named 'src.actions.pdf_api'`

- [ ] **Step 3: Implementasikan logika murni di `src/actions/pdf_api.py`.**
  - `sanitize_part` memakai aturan `_sanitize_filename` yang sekarang (ganti `<>:"/\|?*` dengan `_`, ubah newline jadi spasi, `strip`, gabungkan `[\s_]+` jadi `_`, kosong → `unknown`), lalu buang `_` di awal dan akhir.
  - `date_folder` menerima dua bentuk: ISO (`YYYY-MM-DD...`, ambil 10 karakter pertama) dan `dd-mm-yyyy`. Validasi dengan `datetime.strptime`.
  - `pdf_target`:
    - tanggal di nama file = `dd-mm-yyyy` dari `date_folder`, atau `unknown`;
    - nama lawan = `sanitize_part(...)[:NAME_MAX]`, lalu buang `_` di ujung;
    - referensi = `ReturnNumber` untuk retur, `Reference` untuk faktur;
    - nomor faktur = `TaxInvoiceNumber`.
  - `download_body` memakai `record.get`. `DocumentDate` = 19 karakter pertama `LastUpdatedDate`, atau `None`.
  - Di `download_pdf.py`, ganti isi `DownloadPDFAction._sanitize_filename` dengan pemanggilan `sanitize_part`.

- [ ] **Step 4: Jalankan tes, pastikan lolos**

Run: `venv/Scripts/python -m pytest tests/test_pdf_api.py tests/test_download_pdf.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/actions/pdf_api.py src/actions/download_pdf.py tests/test_pdf_api.py
git commit -m "feat(pdf): CoreTax PDF menu map, request body and date-folder targets"
```

---

### Task 2: `CoreTaxPdfApi` (script di halaman)

**Files:**
- Modify: `src/actions/pdf_api.py`
- Test: `tests/test_pdf_api.py`

**Interfaces:**
- Consumes: `REFRESH_SCRIPT` dari `src.actions.invoice_filters`.
- Produces:
  - `class CoreTaxPdfApi(driver)` dengan metode:
    - `install_capture() -> None`
    - `captured() -> Optional[dict]` mengembalikan `{"url": str, "body": dict}`, tanpa header.
    - `fetch_page(first: int, rows: int) -> dict` mengembalikan `{"status": int, "records": list}`.
    - `download(bodies: list) -> list` mengembalikan list `{"status": int, "data": Optional[str], "error": Optional[str]}` dengan urutan sama seperti `bodies`.
    - `refresh_auth(timeout: float = AUTH_REFRESH_TIMEOUT) -> bool`
  - Konstanta `LIST_PAGE_ROWS`, `DOWNLOAD_BATCH`, `DOWNLOAD_CONCURRENCY`, `AUTH_REFRESH_TIMEOUT = 15.0`, `SCRIPT_TIMEOUT = 300`.
  - Script: `CAPTURE_SCRIPT`, `CAPTURED_SCRIPT`, `AUTH_STAMP_SCRIPT`, `FETCH_PAGE_SCRIPT`, `DOWNLOAD_SCRIPT`.

Perilaku script (cara yang sudah terbukti di probe live):
- **`CAPTURE_SCRIPT`** membungkus `XMLHttpRequest.prototype.open` dan `setRequestHeader` di bawah guard `window.__coretaxPdfCapture`, sehingga aman dipanggil berulang.
  - Untuk setiap request ke `/einvoiceportal/api/` yang bukan replay (`xhr.__coretaxReplay` tidak di-set), header disimpan ke `window.__coretaxAuth = {headers, stamp}`. `stamp` diambil dari penghitung yang naik setiap kali tertangkap.
  - Untuk URL yang berakhiran `/list`, URL dan body string disimpan ke `window.__coretaxList`, lewat hook `send`.
- **`CAPTURED_SCRIPT`** mengembalikan `null` atau `{url, body: JSON.parse(body)}`, tanpa header.
- **`AUTH_STAMP_SCRIPT`** mengembalikan `stamp` saat ini, atau 0.
- **`FETCH_PAGE_SCRIPT`** (async, argumen `first, rows`) mengulang `__coretaxList` dengan `First`/`Rows` baru dan header `__coretaxAuth`.
  - Hasilnya `{status, records: Payload.Data || []}`.
  - Kalau statusnya bukan 200, hasilnya `{status, records: []}`.
- **`DOWNLOAD_SCRIPT`** (async, argumen `bodies, concurrency`) mengirim POST ke `/einvoiceportal/api/DownloadInvoice/download-invoice-document` dengan maksimal `concurrency` request berjalan bersamaan. Hasil per body:
  - `{status, data: Payload.Message.Data, error: null}` kalau status 200, `IsSuccessful`, `FileIsReady`, dan `Data` diawali `JVBERi0x`;
  - selain itu `data: null`, dan `error` diisi salah satu: `"HTTP <status>"`, `ErrorMessage` atau `Message` dari server, `"File belum siap"`, `"Bukan PDF"`, atau `"Network error"`.
- **Async:** sebelum setiap `execute_async_script`, panggil `driver.set_script_timeout(SCRIPT_TIMEOUT)`.
- **`refresh_auth`:** baca stamp, klik refresh lewat `REFRESH_SCRIPT`, lalu cek setiap 0,5 detik sampai stamp lebih besar atau `timeout` habis.

- [ ] **Step 1: Tulis tes yang gagal** dengan `FakeApiPage`. Fake ini menjawab `execute_script`/`execute_async_script` berdasarkan konstanta script, mengikuti pola `FakeFilterPage` di `tests/test_invoice_filters.py`:
  - `test_captured_is_none_before_any_list_request`: `captured()` → `None`.
  - `test_fetch_page_sends_first_and_rows`: `fetch_page(500, 500)`; fake mencatat `(500, 500)` dan mengembalikan `{"status": 200, "records": [...]}` apa adanya.
  - `test_download_keeps_input_order_and_concurrency`: argumen yang diterima fake = `(bodies, 4)`; hasil sesuai urutan.
  - `test_async_calls_set_script_timeout`: `driver.set_script_timeout` dipanggil dengan `300` sebelum `fetch_page`.
  - `test_refresh_auth_waits_for_newer_stamp`: fake menaikkan stamp saat `REFRESH_SCRIPT` dijalankan → `True`.
  - `test_refresh_auth_times_out`: stamp tidak naik, `timeout=0.05` → `False`.
  - `test_install_capture_runs_capture_script`: `install_capture()` menjalankan `CAPTURE_SCRIPT`.

- [ ] **Step 2: Jalankan tes, pastikan gagal**

Run: `venv/Scripts/python -m pytest tests/test_pdf_api.py -q`
Expected: FAIL, `ImportError` untuk `CoreTaxPdfApi`

- [ ] **Step 3: Implementasikan `CoreTaxPdfApi` dan kelima script** sesuai perilaku di atas.

- [ ] **Step 4: Jalankan tes, pastikan lolos**

Run: `venv/Scripts/python -m pytest tests/test_pdf_api.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/actions/pdf_api.py tests/test_pdf_api.py
git commit -m "feat(pdf): page-side CoreTax API client that keeps the token in the page"
```

---

### Task 3: `_rename_file` menyimpan ke folder jenis/tanggal

**Files:**
- Modify: `src/actions/download_pdf.py` (`_rename_file`)
- Test: `tests/test_download_pdf.py`

**Interfaces:**
- Consumes: `PDF_MENUS`, `date_folder` (Task 1).
- Produces: `_rename_file(file_path, referensi, tanggal, nama_lawan_transaksi=None, nomor_faktur_pajak=None) -> Path` dengan signature yang sama. Target barunya: `self.pdf_dir / PDF_MENUS[tax_type].folder / date_folder(tanggal) / <nama lama>`.

- [ ] **Step 1: Tulis tes yang gagal**

```python
def test_rename_file_moves_into_type_and_date_folder(pdf_action, tmp_path):
    src = tmp_path / "x.pdf"; src.write_bytes(b"%PDF")
    out = pdf_action._rename_file(src, "REF", "11-12-2026", "N", "F")
    assert out == tmp_path / "pajak_keluaran" / "2026-12-11" / "pk-REF-11-12-2026-N-F.pdf"
    assert out.exists() and not src.exists()

def test_rename_file_unreadable_date_goes_to_tanpa_tanggal(pdf_action, tmp_path):
    src = tmp_path / "x.pdf"; src.write_bytes(b"%PDF")
    assert pdf_action._rename_file(src, "REF", "unknown", "N", "F").parent.name == "tanpa-tanggal"

def test_rename_file_numbers_duplicates(pdf_action, tmp_path):
    for name in ("a.pdf", "b.pdf"):
        (tmp_path / name).write_bytes(b"%PDF")
    pdf_action._rename_file(tmp_path / "a.pdf", "REF", "11-12-2026", "N", "F")
    out = pdf_action._rename_file(tmp_path / "b.pdf", "REF", "11-12-2026", "N", "F")
    assert out.name == "pk-REF-11-12-2026-N-F_1.pdf"
```

- [ ] **Step 2: Jalankan tes, pastikan gagal**

Run: `venv/Scripts/python -m pytest tests/test_download_pdf.py -q -k rename_file`
Expected: FAIL, karena file masih tersimpan di `tmp_path` langsung.

- [ ] **Step 3: Ubah `_rename_file`.** Buat folder `PDF_MENUS[self.tax_type].folder / date_folder(tanggal)` (`mkdir(parents=True, exist_ok=True)`) dan pakai sebagai direktori `new_filepath`. Untuk `tax_type` yang tidak dikenal, pakai menu Pajak Keluaran, sama seperti prefix default sekarang. Logika pembersihan prefix dan penomoran `_n` tetap.

- [ ] **Step 4: Jalankan tes, pastikan lolos**

Run: `venv/Scripts/python -m pytest tests/test_download_pdf.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/actions/download_pdf.py tests/test_download_pdf.py
git commit -m "feat(pdf): group clicked and manual downloads by tax type and invoice date"
```

---

### Task 4: Jalur API di mode Otomatis `DownloadPDFAction`

**Files:**
- Modify: `src/actions/download_pdf.py`
- Test: `tests/test_download_pdf_api.py` (baru)

**Interfaces:**
- Consumes: `CoreTaxPdfApi`, `download_body`, `pdf_target`, `PDF_MENUS`, `LIST_PAGE_ROWS`, `DOWNLOAD_BATCH` (Task 1–2).
- Produces:
  - `self.pdf_api = CoreTaxPdfApi(driver)` di `__init__`.
  - `_download_via_api() -> bool`.
  - `_download_by_clicking() -> bool`: isi loop halaman `_execute_auto` yang lama, dipindah tanpa diubah.
  - `_execute_auto()`:
    1. `_navigate_and_filter()`;
    2. kalau `self.pdf_api.captured()` ada, jalankan `_download_via_api()`;
    3. kalau tidak, log `Request daftar CoreTax tidak tertangkap, memakai cara klik per baris`, lalu `_download_by_clicking()`.
  - `_navigate_and_filter()` memanggil `self.pdf_api.install_capture()` tepat sebelum `apply_invoice_filters`. Error dari `install_capture` hanya dicatat sebagai warning.

Alur `_download_via_api`:
1. **Paging:**
   - ulangi `fetch_page(first, LIST_PAGE_ROWS)` dengan `first` naik `LIST_PAGE_ROWS` sampai `len(records) < LIST_PAGE_ROWS`;
   - status 401 ditangani lewat langkah 6;
   - status lain selain 200: `ERROR: Gagal mengambil daftar faktur (HTTP {status})` dan `False`.
2. **Daftar kosong:** `ERROR: Tidak ada data untuk didownload` dan `False`.
3. **Pemilahan:** untuk setiap record hitung `pdf_target`. Target yang sudah ada di disk, atau sudah muncul sebelumnya di run ini, dihitung `dilewati`. Sisanya menjadi `jobs`. `taxpayer_id = captured()["body"]["TaxpayerAggregateIdentifier"]`.
4. **Unduh:**
   - `jobs` diproses per `DOWNLOAD_BATCH`, dengan Stop dicek sebelum setiap batch;
   - `download([download_body(...)])`;
   - untuk setiap hasil yang punya `data`: `base64.b64decode`, tulis ke `target.with_name(target.name + ".part")`, lalu `replace` ke target;
   - `OSError` dihitung gagal dengan alasan `str(e)`;
   - progress: `PDF {selesai} / {total}`, dengan persen `30 + 65 * selesai // total` (`selesai` termasuk yang dilewati).
5. **Coba ulang:** job yang gagal dicoba sekali lagi setelah semua batch selesai. Yang tetap gagal dicatat `log.error(f"Gagal unduh PDF {nomor}: {alasan}")`, dengan `nomor` diambil dari `letter_field`.
6. **401:** di daftar, atau di salah satu hasil batch, memicu `refresh_auth()` lalu request yang sama diulang sekali. Kalau refresh gagal atau tetap 401: `ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi` dan `False`.
7. **Stop:** `Proses dihentikan oleh user` dan `False`.
8. **Selesai:**
   - pesan `Selesai! {n} PDF diunduh, {m} dilewati (sudah ada), {k} gagal` dengan persen 100;
   - `self.total_downloaded = n`;
   - nilai kembali `False` kalau `jobs` tidak kosong dan semuanya gagal, selain itu `True`.

- [ ] **Step 1: Tulis tes yang gagal** di `tests/test_download_pdf_api.py`.
  - **Fake:** `FakePdfApi` adalah objek Python, bukan JS. Isinya:
    - `captured` (dict atau None);
    - `pages` (list status+records per panggilan);
    - `download_results` (callable dari bodies ke hasil);
    - pencatat `fetch_calls`, `download_calls`, `refresh_calls`.
  - **Fixture:**
    - `DownloadPDFAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())`, dengan `pdf_dir = tmp_path`, `pdf_api = FakePdfApi(...)`, `_navigate_and_filter = lambda: True`;
    - `monkeypatch` untuk `LIST_PAGE_ROWS = 2`, `DOWNLOAD_BATCH = 2` di modul `download_pdf`, dan `time` diganti `_BoundedTime`;
    - record dibuat dengan helper `rec(i, date="2026-12-1i")` yang berisi semua field Task 1;
    - PDF base64 = `base64.b64encode(b"%PDF-1.4 i").decode()`.
  - **Tes:**
    - `test_downloads_all_pages_into_date_folders`: halaman `[2 record, 1 record]` → `fetch_calls == [(0, 2), (2, 2)]`; tiga file ada di `pdf_target(...)` dengan isi hasil decode; `execute()` → `True`; pesan terakhir `Selesai! 3 PDF diunduh, 0 dilewati (sudah ada), 0 gagal`.
    - `test_existing_files_are_skipped`: target record 1 dibuat lebih dulu → record 1 tidak ada di `download_calls`; pesan memuat `1 dilewati (sudah ada)`.
    - `test_no_part_files_left`: setelah run, `list(tmp_path.rglob("*.part")) == []`.
    - `test_duplicate_targets_download_once`: dua record identik → satu body di `download_calls`, pesan `1 PDF diunduh, 1 dilewati`.
    - `test_failed_record_retried_once_then_reported`: record 2 selalu `{"status": 200, "data": None, "error": "File belum siap"}` → diminta dua kali; pesan `... 1 gagal`; ada log error yang memuat nomornya; `True`.
    - `test_all_failed_returns_false`: semua gagal → `False`.
    - `test_401_refreshes_auth_and_retries`: batch pertama `status 401`, `refresh_auth` → `True`, ulangan sukses → `refresh_calls == 1`, file ada.
    - `test_401_twice_stops_with_session_error`: tetap 401 → pesan terakhir `ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi`, `False`.
    - `test_list_error_reports_http_status`: halaman `status 500` → `ERROR: Gagal mengambil daftar faktur (HTTP 500)`, `False`.
    - `test_empty_list_returns_false`: `ERROR: Tidak ada data untuk didownload`.
    - `test_stop_between_batches`: `download_results` memasang stop flag di panggilan pertama; 4 record dengan batch 2 → `len(download_calls) == 1`, pesan `Proses dihentikan oleh user`, `False`.
    - `test_falls_back_to_clicking_when_not_captured`: `captured = None`; `_download_by_clicking` diganti stub yang mengembalikan `True` → dipanggil sekali, dan pesan fallback ada di log.
    - `test_navigate_installs_capture_before_filters` (di `tests/test_invoice_filter_actions.py`, khusus PDF): urutan panggilan `install_capture` lalu `apply_invoice_filters`.

- [ ] **Step 2: Jalankan tes, pastikan gagal**

Run: `venv/Scripts/python -m pytest tests/test_download_pdf_api.py tests/test_invoice_filter_actions.py -q`
Expected: FAIL, karena belum ada `pdf_api`/`_download_via_api`.

- [ ] **Step 3: Implementasikan** perubahan `__init__`, `_navigate_and_filter`, `_execute_auto`, `_download_by_clicking` dan `_download_via_api` sesuai alur di atas. Pecah `_download_via_api` menjadi helper kecil sesuai kebutuhan (`_fetch_all_records`, `_download_jobs`, `_write_pdf`). Gunakan exception internal `_SessionExpired` untuk jalur 401.

- [ ] **Step 4: Jalankan semua tes**

Run: `venv/Scripts/python -m pytest tests -q`
Expected: PASS (semua)

- [ ] **Step 5: Commit**

```bash
git add src/actions/download_pdf.py tests/test_download_pdf_api.py tests/test_invoice_filter_actions.py
git commit -m "feat(pdf): download PDFs through the CoreTax API in parallel, falling back to clicks"
```

---

### Task 5: Verifikasi langsung di CoreTax

**Files:**
- Create (throwaway, di scratchpad, tidak di-commit): `verify_pdf_api.py`

- [ ] **Step 1: Tulis script verifikasi.** Script diberi guard `if __name__ == "__main__":`. Isinya:
  1. `BrowserController().launch()` dengan akun di `settings.yaml`.
  2. Untuk keempat `TaxType`, jalankan `DownloadPDFAction(mode="auto")` dengan filter kecil, misalnya Pajak Keluaran 10-12-2026 s.d. 10-12-2026 (±14 faktur) dan menu lain dengan rentang yang ada datanya. `pdf_dir` diarahkan ke folder scratchpad.
  3. Catat waktu, pesan akhir, dan jumlah file di folder jenis/tanggal. Bandingkan dengan jumlah record dari `fetch_page`.
  4. Jalankan ulang Pajak Keluaran pada data yang sama. Semua harus dilewati, dan waktunya beberapa detik saja.
  5. Jalankan cara lama (`pdf_api.captured = lambda: None`) pada data Pajak Keluaran yang sama, ke folder lain, lalu catat waktunya untuk perbandingan.
  6. Jalankan Stop: `set_stop_flag(True)` dari thread lain setelah ±3 detik pada data yang lebih besar. Pesan harus `Proses dihentikan oleh user` dan tidak ada `.part` yang tersisa.
  7. Grep log aplikasi hari ini untuk `Bearer` dan `Authorization`. Harus tidak ada.

- [ ] **Step 2: Jalankan** dan baca hasilnya.

Expected:
- keempat menu: jumlah file = jumlah record, 0 gagal;
- setiap file berada di folder `YYYY-MM-DD` yang sesuai `TaxInvoiceDate`;
- run ulang: semuanya dilewati;
- cara baru jauh lebih cepat dari cara lama;
- Stop bekerja;
- tidak ada token di log.

- [ ] **Step 3: Kalau ada yang gagal,** perbaiki dengan TDD (tes gagal dulu), lalu commit `fix(pdf): ...` dan ulangi Step 2.
