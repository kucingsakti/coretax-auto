# Download PDF cepat via API dan folder per Tanggal Faktur — Desain

Tanggal: 2026-12-13. Desain disetujui user di percakapan ("ok sesuai, lanjut tulis spec-nya").

## Tujuan dan alasan

1. **Download PDF lebih cepat.** Mode Otomatis sekarang mengklik tombol download satu per satu: scroll, klik, tunggu file muncul di disk, rename, lalu pindah halaman per 50 baris. User ingin metode tercepat.
2. **PDF dikelompokkan per Tanggal Faktur Pajak.** Sekarang semua PDF bertumpuk di `data/pdf/`. User ingin satu folder per tanggal faktur.

## Temuan di CoreTax (dicek langsung 2026-12-13, akun UMI → impersonate UNICHELL MAKMUR INDONESIA)

Semua request di bawah dikirim aplikasi CoreTax lewat `XMLHttpRequest` ke `https://coretaxdjp.pajak.go.id/einvoiceportal/api/...`. Header yang dipakai:

- `Authorization`: bearer token, ±9.000 karakter. Token tidak ada di `localStorage` atau `sessionStorage`; aplikasi menyimpannya di memori.
- `Content-Type`, `Accept`, `Request_From` (URL halaman) dan `X-DGT-CODE`.

**API daftar.** `POST .../<menu>/list`, dengan body berisi filter yang sedang aktif di UI. Contoh Pajak Keluaran:

```json
{"SellerTaxpayerAggregateIdentifier": "<id>", "First": 0, "Rows": 50, "SortField": "", "SortOrder": 1,
 "Filters": [{"PropertyName": "TaxInvoicePeriod", "Value": "TD.00712", "MatchMode": "equals", ...}, ...],
 "LanguageId": "en-US", "TaxpayerAggregateIdentifier": "<id>"}
```

- `Rows` boleh jauh lebih besar dari 50 yang dipakai UI. `Rows=1000` mengembalikan 1000 record dalam 0,57 detik (1,9 MB); `Rows=200` dalam 0,17 detik.
- `Payload.TotalRecords` **bukan** total sebenarnya. Nilainya selalu `Rows + 1` saat masih ada data berikutnya (51, 201, 1001). Akhir data dikenali dari `len(Payload.Data) < Rows`.
- Body hasil refresh UI sudah berisi filter user (Masa Pajak, Tahun, Tanggal Faktur). Jadi body itu bisa dipakai ulang dengan hanya mengganti `First` dan `Rows`.

**API PDF.** `POST .../DownloadInvoice/download-invoice-document`, sama untuk keempat menu. Ini yang dipanggil `DownloadButton` di setiap baris:

```json
{"EInvoiceRecordIdentifier": "<RecordId>", "EInvoiceAggregateIdentifier": "<AggregateIdentifier>",
 "DocumentAggregateIdentifier": "<DocumentFormAggregateIdentifier>", "TaxpayerAggregateIdentifier": "<id wajib pajak aktif>",
 "LetterNumber": "04002600532602684", "DocumentDate": "2026-12-12T18:09:23",
 "EInvoiceMenuType": "Outgoing", "TaxInvoiceStatus": "APPROVED"}
```

- `DocumentDate` adalah `LastUpdatedDate` record tanpa zona waktu (19 karakter pertama).
- `TaxpayerAggregateIdentifier` sama dengan `TaxpayerAggregateIdentifier` di body daftar, yaitu wajib pajak yang sedang di-impersonate.
- Respons: `{"IsSuccessful": true, "Payload": {"Message": {"IsSuccessful": true, "FileIsReady": true, "ErrorMessage": "", "FileName": "M_01-DOC004-....pdf", "Data": "<base64 PDF>"}}}`. Base64 diawali `JVBERi0x` (`%PDF-1`), ukuran PDF ±200–300 KB.

| Menu | Daftar | `EInvoiceMenuType` | `LetterNumber` | Nama lawan transaksi |
|---|---|---|---|---|
| Pajak Keluaran (`output-tax`) | `outputinvoice/list` | `Outgoing` | `TaxInvoiceNumber` | `BuyerTaxpayerNameClear` |
| Pajak Masukan (`input-tax`) | `inputinvoice/list` | `Input` | `TaxInvoiceNumber` | `SellerTaxpayerName` |
| Retur Pajak Keluaran (`output-return`) | `outputreturn/list` | `OutgoingReturn` | `ReturnNumber` | `BuyerTaxpayerNameClear` |
| Retur Pajak Masukan (`input-return`) | `inputreturn/list` | `InputReturn` | `ReturnNumber` | `SellerTaxpayerName` |

- Semua record punya `TaxInvoiceDate`, misalnya `"2026-12-11T00:00:00+07:00"`, dalam waktu Indonesia. Retur juga punya `ReturnDate`, tetapi user memilih `TaxInvoiceDate` untuk semua menu.
- Faktur punya `Reference`. Retur punya `ReturnNumber`; satu faktur bisa punya lebih dari satu retur.

**Kecepatan API PDF** (Pajak Keluaran Desember 2026):

| Cara | Hasil |
|---|---|
| Berurutan | 8 PDF dalam 3,5 dtk (±0,44 dtk per PDF) |
| Paralel 4 | 8 PDF dalam 2,2 dtk (±3,6 PDF/dtk) |
| Paralel 8 | 16 PDF dalam 4,5 dtk (±3,5 PDF/dtk, waktu per request naik ke 2,1 dtk) |

Semua status 200 dan semua PDF valid. Server jenuh di sekitar 3,5 PDF/dtk, jadi paralel 4 sudah optimal. Perkiraan untuk 1000 faktur: ±5 menit.

## Sasaran

1. **`src/actions/pdf_api.py` (baru).** Isinya:
   - **Pemetaan menu `PDF_MENUS`**: `TaxType` → path daftar, `EInvoiceMenuType`, field `LetterNumber`, field nama lawan transaksi, dan nama folder jenis (`pajak_keluaran`, `pajak_masukan`, `retur_pajak_keluaran`, `retur_pajak_masukan`).
   - **`download_body(record, tax_type, taxpayer_id) -> dict`**: body API PDF sesuai tabel di atas.
   - **`pdf_target(record, tax_type, base_dir) -> Path`**: path file tujuan.
     - Folder: `<base_dir>/<folder jenis>/<YYYY-MM-DD>/`. Tanggalnya 10 karakter pertama `TaxInvoiceDate`, apa adanya tanpa konversi zona waktu. Kalau tanggal kosong atau tidak valid, foldernya `tanpa-tanggal`.
     - Nama file mengikuti konvensi sekarang: `{pk|pm|rpk|rpm}-{referensi}-{dd-mm-yyyy}-{nama lawan}-{nomor faktur}.pdf`, setiap komponen disanitasi seperti `_sanitize_filename`.
     - Faktur: referensi = `Reference`. Retur: referensi = `ReturnNumber`, supaya dua retur dari satu faktur tidak bernama sama.
     - Nomor faktur = `TaxInvoiceNumber`. Komponen kosong menjadi `unknown`.
   - **`CoreTaxPdfApi(driver)`**: menjalankan script di halaman, token tidak pernah keluar dari halaman. Metodenya:
     - `install_capture()`: memasang hook `XMLHttpRequest` di halaman yang menyimpan request daftar terakhir (URL, body, header) dan header auth terbaru dari request `/einvoiceportal/api/` mana pun. Request ulang dari kode ini sendiri tidak ikut disimpan. Aman dipanggil berulang.
     - `captured() -> Optional[dict]`: URL dan body daftar yang tertangkap (tanpa header), atau `None`.
     - `fetch_page(first, rows) -> list`: mengulang request daftar yang tertangkap dengan `First`/`Rows` baru.
     - `download(bodies) -> list`: mengunduh satu batch paralel (`DOWNLOAD_CONCURRENCY = 4`). Untuk setiap body hasilnya `{"status", "data" (base64) | "error"}`.
   - **Konstanta:** `LIST_PAGE_ROWS = 500`, `DOWNLOAD_BATCH = 12`, `DOWNLOAD_CONCURRENCY = 4`.
2. **`DownloadPDFAction` mode Otomatis.**
   - `install_capture()` dipanggil setelah navigasi ke menu dan sebelum `apply_invoice_filters`. Dengan begitu refresh dari filter menghasilkan request daftar yang tertangkap.
   - **Jika tertangkap (jalur API):**
     1. Ambil semua record dengan `fetch_page(first, LIST_PAGE_ROWS)` sampai satu halaman berisi kurang dari `LIST_PAGE_ROWS`.
     2. Tentukan `pdf_target` untuk setiap record. Yang file-nya sudah ada dilewati tanpa diunduh.
     3. Sisanya diunduh per `DOWNLOAD_BATCH`. Setiap PDF ditulis ke `<target>.part`, lalu di-rename ke target, supaya file yang terputus tidak dianggap "sudah ada".
     4. Tombol Stop dicek sebelum setiap batch. Progress: `"PDF x / total"`, 30–95%.
   - **Token kedaluwarsa (status 401 di daftar atau batch):** klik refresh lewat JS, tunggu sampai header auth yang lebih baru tertangkap (maks 15 dtk), lalu ulangi request itu sekali. Kalau tetap 401, proses berhenti dengan `ERROR: Sesi CoreTax kedaluwarsa, login ulang lalu coba lagi`.
   - **Record yang gagal** (`IsSuccessful` false, `FileIsReady` false, bukan PDF, atau error jaringan) dicoba ulang sekali setelah semua batch selesai.
   - **Pesan akhir:** `Selesai! {n} PDF diunduh, {m} dilewati (sudah ada), {k} gagal`. Setiap yang gagal dicatat di log dengan nomor faktur dan alasannya.
   - **Nilai kembali:**
     - `False` jika daftar kosong (`ERROR: Tidak ada data untuk didownload`), atau jika semua record yang perlu diunduh gagal.
     - Selain itu `True`.
   - **Jika tidak tertangkap:** log `"Request daftar CoreTax tidak tertangkap, memakai cara klik per baris"`, lalu jalankan cara klik lama.
3. **Folder per tanggal untuk cara klik lama dan mode Manual.**
   - `_rename_file` menyimpan ke `data/pdf/<folder jenis>/<YYYY-MM-DD>/`, dengan tanggal dari teks kolom Tanggal Faktur (`dd-mm-yyyy`); `tanpa-tanggal` kalau tidak terbaca.
   - Perilaku `_1`, `_2` untuk nama kembar di cara lama tetap.
   - Folder download Chrome tetap `data/pdf/`. Hanya hasil rename yang masuk subfolder.

## Bukan sasaran

- Tab Cek Import, aksi Get Data, Download XLSX dan XML Monitoring.
- Mengubah alur klik di mode Manual. Hanya folder tujuannya yang berubah.
- Paralel di atas 4. Server tidak lebih cepat, dan risiko pembatasan naik.
- Mengunduh lewat Python `requests` di luar browser, atau menyimpan token di luar halaman.
- Mengatur ulang PDF lama yang sudah ada di `data/pdf/`.

## Anti-sasaran (gagal walau secara teknis jalan)

- **Filter user diabaikan.** Contohnya daftar API diambil tanpa filter, sehingga Masa Pajak/Tanggal dari UI tidak berlaku.
- **Faktur yang gagal diunduh tidak terlihat** di pesan akhir atau log.
- **File setengah jadi** tersimpan dengan nama final, lalu dilewati di run berikutnya.
- **Retur kedua dari faktur yang sama** dilewati karena namanya sama dengan retur pertama.
- **Tanggal folder bergeser sehari** karena `TaxInvoiceDate` dikonversi ke UTC.
- **Token atau header `Authorization` muncul** di log, pesan progress, atau file.
- **Proses tidak bisa dihentikan** dengan tombol Stop di tengah download.

## Pengujian

- **Unit (tanpa browser):**
  - `download_body` untuk keempat menu.
  - `pdf_target`: folder jenis/tanggal, retur memakai `ReturnNumber`, tanggal kosong → `tanpa-tanggal`, karakter terlarang disanitasi, tanggal `+07:00` tidak bergeser.
- **Alur API dengan driver palsu:**
  - paging sampai halaman pendek;
  - file yang sudah ada dilewati;
  - `.part` tidak tersisa;
  - record gagal dicoba ulang sekali dan muncul di pesan akhir;
  - 401 memicu refresh dan coba ulang sekali;
  - Stop di antara batch;
  - fallback ke cara klik saat tidak tertangkap;
  - token tidak pernah lewat dari script ke Python.
- **Folder untuk cara lama:** `_rename_file` menyimpan ke folder jenis/tanggal.
- **Uji langsung** (akun di `settings.yaml`):
  - keempat menu, jumlah PDF sama dengan jumlah record daftar;
  - waktu cara lama vs cara baru pada data yang sama;
  - run kedua melewati semua file;
  - Stop di tengah run.
