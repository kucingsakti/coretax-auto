# Penyesuaian ke UI CoreTax baru (2026-12-18) — Desain

Tanggal: 2026-12-18. Permintaan user: "cek secara keseluruhan ui dari coretax karena ada perubahan ui hari ini, buat branch baru untuk versi beta, lalu sesuaikan semua filter dan step yang terdampak". Pekerjaan ada di branch `beta/coretax-ui-2026-12-18`.

Semua temuan di bawah dicek langsung (hanya membaca) di akun UMI. Tidak ada Upload, submit atau validate-sign yang dijalankan.

## Tujuan

Semua aksi yang membuka daftar faktur e-Faktur (Download PDF, Ambil Data, Detail Data, Download XLSX, XML Monitoring, Upload Faktur, Cek Import) harus kembali berjalan dengan UI baru. Filter Masa Pajak, Tahun dan Tanggal Faktur harus tetap berarti sama seperti sebelumnya, termasuk "Semua" (filter tidak dicentang di GUI).

Di luar cakupan: halaman Cek NIK/NPWP (`/withholding-slips-portal/.../ebupotbpu/create`, `#input-TaxIdentificationNumber` dan `#Name-input` masih ada), login dan impersonate. Ketiganya masih berjalan tanpa perubahan.

## Temuan UI baru

### Navigasi

- Tautan sidebar e-Faktur sekarang `a.tw-sidebar-link` di dalam `div.tw-sidebar-section-items-inner`, tanpa `li`. Href-nya tidak berubah.
- Ada tautan kedua dengan href dashboard di panel dropdown tersembunyi ("Akses langsung — klik di sini", `visibility: hidden`). Letaknya di DOM lebih dulu daripada tautan sidebar. Karena itu selektor harus memuat kelas `tw-sidebar-link`. Tanpa kelas itu, aksi kedua di browser yang sama gagal dengan "element not interactable".

### Toolbar halaman daftar

- Tombol: "Buat", "Impor Data...", "Monitoring" (menu), "Bulk Process", `button.ng-btn[title="Filter"]`, "Atur Kolom", `button[title="Muat ulang"]` (refresh), dan `button[title="Ekspor ke CSV|Ekspor ke Excel|Ekspor ke PDF"]`.
- Tombol per baris: aria-label "Edit", "Batal", "Ekspor ke PDF".
- Paginator `.p-paginator-next` masih dipakai dan menjadi disabled di halaman terakhir. Satu halaman berisi 50 baris.
- "Ekspor ke Excel" mengunduh `data.xlsx` berisi halaman yang sedang tampil.

### Panel Filter

- Kolom filter di atas tabel diganti panel `nui-grid-filter-panel .np` yang dibuka dengan tombol Filter. Setiap filter adalah `.np-fld` berisi label dan `nui-grid-filter-control`. Tombolnya `.np__apply` ("Terapkan Filter"), `.np__reset` dan `.np__close`.
- Escape tidak menutup panel. "Terapkan Filter" menutup panel dan langsung mengirim request daftar.
- Filter tetap tersimpan setelah halaman dimuat ulang.
- Masa Pajak: `p-dropdown` di Pajak Keluaran (punya `.p-dropdown-clear-icon`), `p-multiselect` di Pajak Masukan dan kedua halaman retur.
- Tahun: input teks. Mengisi nilai lewat JS lalu memicu event `input` sudah cukup.
- Tanggal: `p-calendar` mode rentang. Label filternya "Tanggal Faktur Pajak" di halaman faktur, "Tanggal Faktur" di halaman retur (properti `TaxInvoiceDate`). Retur juga punya "Tanggal Retur", yang tidak dipakai aplikasi.
  - Teks "dd/mm/yyyy - dd/mm/yyyy" hanya diterima lewat event keyboard asli (Selenium `send_keys`). Mengisi `value` lewat JS tidak mengubah model.
  - Ctrl+A lalu Delete mengosongkan isinya.
  - Header kalender memakai nama bulan Inggris (`.p-datepicker-month`, `.p-datepicker-year`).
  - Rentang dengan tanggal awal sama dengan tanggal akhir ditolak. Memilih satu hari di kalender mengirim `[d, null]`, dan server memperlakukannya sebagai tepat hari itu (dicek: semua baris hasilnya bertanggal hari itu).

### Bentuk request daftar

- Kode masa "TD.007MM", misalnya Desember = "TD.00712".
- Pajak Keluaran mengirim Period `equals "TD.00712"`. Pajak Masukan dan retur mengirim `contains ["TD.00711"]`.
- Tahun: `equals "2026"`. Tanggal: `between ["YYYY/MM/DD", "YYYY/MM/DD"]`.

### "Filter bawaan" CoreTax

CoreTax menambahkan filter sendiri ke request:

| Filter aktif di panel | Yang ditambahkan CoreTax |
|---|---|
| Tidak ada | Masa + Tahun + Status (CREATED, APPROVED, SAVED_INVALID) |
| Tahun saja | Masa |
| Masa saja | Tahun |
| Tanggal saja (faktur) | Tidak ada |
| Tanggal saja (retur) | Tahun |

Begitu ada satu filter aktif, default Status hilang. Akibatnya "Semua" untuk Masa atau Tahun tidak bisa dinyatakan lewat panel.

### Tabel

- Setiap `td` berisi `span.p-column-title` tersembunyi (judul kolom) sebelum nilainya. `textContent` sel jadi diawali judul kolom.
- `thead` punya dua baris. Baris kedua berisi filter kolom.
- Setiap baris punya `td` tersembunyi terakhir (`nui-card-exp`).
- Kolom pertama checkbox, lalu "Aksi". Tanggal tampil sebagai dd/mm/yyyy.

### Monitoring > XML

- Tombol Monitoring membuka `.p-menu` dengan item "XML", "Submit by Period", "Download CSV by Period" dan "Download PDF by Date".
- "XML" membuka `.p-dialog` dengan judul "XML Monitoring" di `.p-panel-header`. Isinya:
  - kolom No., Nama File, Sumber/Aksi, Tanggal Unggah, Status, Pesan Kesalahan, Detail Pesan;
  - tombol Filter sendiri (Status berupa input teks), Muat ulang dan Ekspor;
  - paginator sendiri dengan 10 baris per halaman;
  - tombol `button[aria-label="Lihat"]` per baris, yang membuka dialog "Detail Pesan" (kolom Baris Ke, Keterangan, Field Name; tombol `button[title="Ekspor ke Excel"]`; ditutup dengan `button[label="Tutup"]`).

## Pendekatan

Dua cara dipertimbangkan untuk "Semua":

1. **Isi panel apa adanya, lalu buang properti "Semua" dari request daftar di dalam halaman (dipilih).** Hook `XMLHttpRequest` yang sudah dipakai `pdf_api` diperluas: untuk URL daftar, properti yang diminta "Semua" dihapus dari `Filters`, lalu header `X-DGT-CODE` dihitung ulang dari body baru. Panel tetap menjadi sumber Masa, Tahun dan Tanggal, dan request yang benar-benar terkirim dicek ulang.
2. **Panggil API daftar langsung tanpa panel.** Ditolak karena semua aksi berbasis DOM (scan tabel, klik baris, ekspor) tetap butuh tabel yang terisi dengan filter yang sama.

Default Status CoreTax tidak diatur aplikasi. Kalau semua filter "Semua", default Status CoreTax tetap berlaku. Kalau ada filter aktif, semua status ikut, sama seperti perilaku CoreTax sendiri.

## Desain

### `src/actions/einvoice_nav.py`

- `sidebar_link_selector(page)` → `a.tw-sidebar-link[href$="/e-invoice-portal/id-ID/{page}"]`.
- `open_einvoice_dashboard`: di dalam e-Faktur, tautan sidebar Dasbor diklik. Di luar e-Faktur, URL dashboard dibuka.
- `open_einvoice_page(driver, page)` mengklik tautan sidebar halaman itu. `page_for(tax_type)` memetakan jenis pajak ke halamannya.
- Klik Selenium yang terhalang (`ElementClickInterceptedException`) diulang lewat klik JS.

### `src/actions/list_capture.py` (baru)

- `CAPTURE_SCRIPT` memasang hook sekali per halaman dan mengosongkan `window.__coretaxList`.
  - Untuk URL daftar, header `X-DGT-CODE` ditunda sampai `send()`. Kalau `window.__coretaxListDrop` = `{path, props}` cocok dengan `location.pathname`, properti di `props` dibuang dari `Filters` dan kodenya dihitung ulang.
  - Request daftar yang terkirim (setelah diubah) disimpan di `__coretaxList`, dan header-nya di `__coretaxAuth`. Token tidak pernah dikembalikan ke Python.
  - Klik asli user di panel Filter atau di chip filter menghapus pengaturan drop, supaya filter yang dipilih user sendiri tidak ikut dibuang.
- `SET_DROP_SCRIPT` mengatur atau menghapus properti yang dibuang. `CAPTURED_SCRIPT` membaca request terakhir.

### `src/actions/invoice_filters.py`

`InvoiceFilters`:
- `request_filters()` → Period ("TD.007MM" atau None), Year, Date (`[d1, d2]`, atau `[d, None]` untuk satu hari).
- `dropped_properties()` → properti yang diminta "Semua".
- `request_mismatch(filters)` → pesan selisih antara request terkirim dan permintaan, misalnya "TaxInvoicePeriod TD.00712 (diminta Semua)".

Urutan `apply_invoice_filters`:
1. Pastikan halaman tampil, lalu buka panel Filter.
2. Baca panel: jenis widget Masa, bulan terpilih, Tahun, teks Tanggal.
3. Atur Masa (dropdown: pilih atau kosongkan; multiselect: balik bulan yang beda), Tahun, lalu Tanggal:
   - Ctrl+A, Delete;
   - rentang diketik sebagai "dd/mm/yyyy - dd/mm/yyyy";
   - satu hari diketik "d - d+1" supaya kalender membuka bulan yang benar, lalu hari d diklik di kalender;
   - Escape, lalu tunggu kalender tertutup.
4. Baca ulang panel dan bandingkan. Kalau beda: "Filter tidak sesuai di CoreTax: ...".
5. Pasang hook dan atur properti yang dibuang, lalu klik "Terapkan Filter".
6. Tunggu request daftar. Kalau tidak ada, klik "Muat ulang" lalu tunggu lagi.
7. Cocokkan request yang terkirim dengan permintaan (`request_mismatch`). Kalau beda: "Filter tidak sesuai di CoreTax: ...".

Error Selenium dibungkus sebagai `InvoiceFilterError("Browser error: ...")`.

### `src/actions/table_dom.py` (baru)

- `TABLE_JS` berisi `cellText(cell)` (teks sel tanpa `.p-column-title`) dan `headerTexts(root)` (baris pertama `thead`).
- `ROW_PDF_BUTTON` berisi selektor tombol PDF per baris, termasuk `button[aria-label="Ekspor ke PDF"]`.
- Dipakai `get_data`, `download_pdf` dan `cek_import_coretax`. Sel di luar jumlah header (kolom tersembunyi) dilewati. Tanggal "dd/mm/yyyy" diubah ke "dd-mm-yyyy" untuk nama file PDF.

### XML Monitoring (`download_xml_monitoring.py`)

1. Klik Monitoring, lalu item "XML". Tunggu dialog "XML Monitoring".
2. Buka Filter di dialog, isi Status "VALIDATING FAILED", klik "Terapkan Filter".
3. Alurnya tetap semi-manual. User mengklik "Lihat" di satu baris per halaman. Aplikasi mendeteksi dialog Detail Pesan, mengunduh Excel-nya, menutupnya dengan "Tutup", lalu pindah ke halaman berikutnya lewat paginator dialog.

### Download XLSX

Tombol ekspor dicari lewat `button[title="Ekspor ke Excel"]` terlebih dulu.

### Cek Import

Membuka halaman lewat sidebar, lalu menerapkan `InvoiceFilters` hanya kalau bulan atau tahun diisi. Kalau filter gagal: "ERROR: Gagal menerapkan filter: ..." dan aksi berhenti.

## Hasil uji langsung

- Semua kombinasi filter di Pajak Keluaran benar: Masa + Tanggal, Semua, Tahun saja, Tanggal saja, Masa saja, satu hari, dua hari. Pajak Masukan (Masa `contains`) dan kedua retur juga benar.
- Pembaca tabel tidak lagi menyertakan judul kolom di nilai sel.
- XML Monitoring: dialog terbuka, filter Status, deteksi Detail Pesan, unduh Excel, tutup dan pindah halaman berjalan.
- Jalur mixin: Download PDF Pajak Masukan memuat seluruh daftar lewat API (jumlahnya sama dengan tabel). Aksi kedua di browser yang sama (Pajak Keluaran Desember 2026) berjalan setelah selektor sidebar diperbaiki.

## Batasan yang diketahui

- Kalau CoreTax mengubah aturan "Filter bawaan", pengecekan request akan menolak dengan pesan "Filter tidak sesuai di CoreTax: ...", bukan mengambil data yang salah.
- XML Monitoring masih butuh klik "Lihat" dari user di setiap halaman.
