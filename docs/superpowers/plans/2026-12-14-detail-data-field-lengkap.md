# Download Detail Data: field lengkap — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Download Detail Data menulis semua field form faktur dan field status daftar CoreTax. Kolom lama tetap di posisinya, kolom baru menyusul di belakang.

**Architecture:** `rows_from_payload` mendapat record daftar sebagai argumen opsional dan mengisi kolom baru dari payload `view` atau dari record itu. `GetDetailDataAction` meneruskan record yang sudah dimilikinya. `DataHandler.save_xlsx_sheets` menulis tanggal-jam dengan jamnya.

**Tech Stack:** Python 3.12, openpyxl, pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-detail-data-field-lengkap-design.md`

## Global Constraints

- Kolom lama tidak berubah isi maupun urutan. Kolom baru ditambahkan setelah kolom lama, dengan urutan, kunci dan header persis seperti tabel di spec.
- Tidak ada request tambahan ke CoreTax. Token tidak pernah keluar dari halaman.
- Fixture tes sintetis. Data CoreTax asli tidak masuk repo.
- Boolean ditulis sebagai boolean. Fallback boolean memakai nilai pertama yang tidak `None`.
- Tanggal-jam dibaca apa adanya tanpa konversi zona waktu, dan hasilnya naive. Tahun ≤ 1 berarti kosong.

## Review Focus

- **Record daftar `None` atau tanpa field status.** Kolom status kosong, bukan error.
- **Tanggal-jam dengan pecahan detik atau zona waktu** (`2026-11-03T10:22:11.1234567+07:00`). Hasilnya `datetime(2026,11,3,10,22,11)` naive. openpyxl menolak datetime ber-zona waktu.
- **`False` di payload** (mis. `DownPayment: false`) tidak boleh tertimpa fallback dari record.
- **`OriginalQuantity` `None`** di baris retur. Sel kosong, bukan 0.
- **JSON output.** datetime menjadi string ISO, boolean tetap boolean, dan `json.dump` tidak gagal.

---

### Task 1: Penulis XLSX menulis tanggal-jam

**Files:**
- Modify: `src/utils/data_handler.py` (`save_xlsx_sheets`)
- Test: `tests/test_data_handler.py`

- [ ] **Step 1: Tes gagal.** `test_save_xlsx_sheets_writes_datetime_with_time`: sebuah baris berisi `datetime(2026, 11, 3, 10, 22, 11)`. Setelah dibaca ulang, nilai sel sama dengan datetime itu dan `number_format == "dd-mm-yyyy hh:mm:ss"`. Sel berisi `date` tetap `dd-mm-yyyy`.
- [ ] **Step 2:** `venv/Scripts/python -m pytest tests/test_data_handler.py -q`. Expected: tes baru FAIL karena number_format `dd-mm-yyyy`.
- [ ] **Step 3:** Di `save_xlsx_sheets`, cabang `datetime` diperiksa sebelum cabang `date`, dengan format `dd-mm-yyyy hh:mm:ss`. Lebar kolom dihitung dari panjang format itu.
- [ ] **Step 4:** Jalankan ulang file tes itu. Expected: semua PASS.
- [ ] **Step 5:** Commit `feat(xlsx): write datetimes with their time`.

### Task 2: Kolom baru di `detail_rows`

**Files:**
- Modify: `src/actions/detail_rows.py`, `tests/detail_payloads.py`
- Test: `tests/test_detail_rows.py`

**Interfaces:**
- Produces: `rows_from_payload(payload: dict, tax_type: TaxType, codes: dict, record: Optional[dict] = None) -> (dict, list)`. Juga konstanta `FAKTUR_COLUMNS`, `RETUR_FAKTUR_COLUMNS`, `BARANG_EXTRA_COLUMNS = [("pakai_dpp_nilai_lain", "Pakai DPP Nilai Lain")]` dan `RETUR_BARANG_EXTRA_COLUMNS` (`jumlah_asal`, `pakai_dpp_nilai_lain`, `pakai_dpp_nilai_lain_retur`).
- `columns_for`:
  - PK/PM: `BARANG_KEY_COLUMNS + BARANG_COLUMNS + BARANG_EXTRA_COLUMNS`.
  - Retur: `[_RETURN_KEY] + BARANG_KEY_COLUMNS + RETUR_BARANG_COLUMNS + RETUR_BARANG_EXTRA_COLUMNS`.

- [ ] **Step 1: Fixture.**
  - `invoice_payload` mendapat field form baru:
    - `PlaceOfBusinessActivity`, `CustomDocument`, `DocumentNumber`, `DocumentDate`, `SP2DNumber`
    - `DownPayment: False`, `RestOfPayment: False`
    - `PeriodCredit: "TD.00711"`, `YearCredit: "2026"`
    - Di `buyer`: `IDDocument: "BY.00204"`, `IDDocumentCountry: "IDN"`, `IDDocumentNumber`, `BuyerTaxpayerEmail`, `BussinessCode`
    - Di payload: `BuyerStatus`, `LastUpdatedDate`
  - `return_payload` mendapat `Return*Max` dan `DownPayment`/`RestOfPayment`.
  - Fungsi `list_record(**over)` dan `return_list_record(**over)` mengembalikan record daftar sintetis dengan field status dari spec.
  - `CODES` ditambah `"TD.00711": "November"` dan `"BY.00204": "TIN"`.
- [ ] **Step 2: Tes gagal** di `tests/test_detail_rows.py`:
  - `test_old_columns_keep_their_positions`: 23 kunci pertama `FAKTUR_COLUMNS` sama persis dengan daftar lama (ditulis literal di tes). Begitu juga 20 kunci pertama `RETUR_FAKTUR_COLUMNS`. Barang PK `[4:19]` sama dengan `BARANG_COLUMNS`.
  - `test_invoice_new_form_fields`: dengan `list_record()`, nilai kolom form baru dan label `masa_pengkreditan == "November"`, `jenis_id_pembeli == "TIN"`. `uang_muka is False`.
  - `test_invoice_status_fields_from_list_record`:
    - `status_esign`, `penandatangan`, `saluran_input`, `metode_input`.
    - `dilaporkan_penjual is True`.
    - `tanggal_dibuat == datetime(2026, 11, 3, 10, 22, 11)` dari `"2026-11-03T10:22:11.1234567+07:00"`.
    - `sisa_ppn`, `record_id`.
  - `test_list_record_fills_missing_view_fields`: payload tanpa `PeriodCredit`/`IDDocument` memakai nilai dari record.
  - `test_false_in_payload_is_not_replaced_by_record`: `payload.ReportedByBuyer=False` dan `record.ReportedByBuyer=True` menghasilkan `dilaporkan_pembeli is True` (record didahulukan sesuai spec). Lalu `record.ReportedByBuyer=None` dan `payload=False` menghasilkan `False`.
  - `test_without_record_status_columns_are_empty`: semua kunci status bernilai `None`, tanpa exception.
  - `test_empty_datetime_is_none`: `"0001-01-01T00:00:00"` dan `"bukan tanggal"` menghasilkan `None`. `"2026-11-03"` menghasilkan `datetime(2026, 11, 3)`.
  - `test_return_new_fields`:
    - `total_diskon_retur`, `dpp_faktur == 500000.0`, `batas_ppn_retur`, `pencatat`, `tanggal_persetujuan`.
    - Barang: `jumlah_asal`, `pakai_dpp_nilai_lain_retur is True`.
  - `test_json_record_serialises_new_fields`: `json.dumps(json_record(...))` berhasil. `tanggal_dibuat == "2026-11-03T10:22:11"`. `uang_muka is False`.
  - Ubah `test_columns_for_return_and_invoice`: kolom barang retur terakhir `("pakai_dpp_nilai_lain_retur", ...)`, dan untuk PM `barang_cols[4:4 + len(BARANG_COLUMNS)] == BARANG_COLUMNS`.
- [ ] **Step 3:** `venv/Scripts/python -m pytest tests/test_detail_rows.py -q`. Expected: tes baru FAIL (TypeError argumen `record` / KeyError).
- [ ] **Step 4: Implementasi** di `detail_rows.py`. Kolom dan sumbernya persis tabel spec.
  - `_datetime(text) -> Optional[datetime]`: parse `str(text)[:19]` dengan `%Y-%m-%dT%H:%M:%S`. Bila gagal, pakai `_date` lalu jadikan datetime tengah malam. Tahun ≤ 1 menjadi `None`.
  - `_flag(*values)`: nilai pertama yang tidak `None`.
  - `_iso` juga menangani datetime (`isoformat()`; datetime subclass dari date, jadi tetap benar).
- [ ] **Step 5:** Jalankan ulang file tes itu. Expected: semua PASS.
- [ ] **Step 6:** Commit `feat(detail): complete invoice fields from view and list record`.

### Task 3: Action meneruskan record daftar

**Files:**
- Modify: `src/actions/get_detail_data.py` (`_view_batches`)
- Test: `tests/test_get_detail_data.py`

- [ ] **Step 1: Tes gagal.** `test_list_record_fields_reach_xlsx`: `rec(i)` di tes diberi `"ESignStatus": "DONE"`. Header sheet Faktur memuat "Status e-Sign", dan baris pertama berisi "DONE" di kolom itu.
- [ ] **Step 2:** Jalankan. Expected: FAIL, karena kolom itu kosong.
- [ ] **Step 3:** `rows_from_payload(payload, self.tax_type, codes, record)`.
- [ ] **Step 4:** Jalankan seluruh suite `venv/Scripts/python -m pytest -q`. Expected: semua PASS.
- [ ] **Step 5:** Commit `feat(detail): pass list record to row builder`.

## Setelah semua task

- Review seluruh branch dengan reviewer baru.
- Uji live satu kali lewat probe di keempat menu, dengan masa 2026. Cek per menu:
  - Pengecekan total sheet Faktur vs Barang tetap cocok.
  - Kolom baru terisi sesuai jumlah yang terlihat saat riset.
  - Tidak ada sel yang membuat file rusak.
