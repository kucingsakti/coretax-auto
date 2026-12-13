# Masa Pajak opsional dan filter Tanggal Faktur Pajak — Desain

Tanggal: 2026-12-13. Desain disetujui user di percakapan ("ok sesuai, lanjut tulis spec-nya").

## Tujuan dan alasan

1. **Masa Pajak opsional.** Saat ini GUI selalu mengirim bulan dan tahun, jadi data selalu terbatas ke satu masa. User ingin bisa mengambil semua periode, atau setahun penuh.
2. **Filter Tanggal Faktur Pajak.** User ingin membatasi data ke rentang tanggal faktur. Contohnya faktur tanggal 10–11 Desember saja, atau rentang lintas bulan atau tahun.

## Temuan di CoreTax (dicek langsung 2026-12-13, akun UMI → impersonate UNICHELL MAKMUR INDONESIA)

Menu e-Faktur yang dipakai aplikasi: `output-tax`, `input-tax`, `output-return` dan `input-return` di bawah `/e-invoice-portal/id-ID/`.

| | Pajak Keluaran | Pajak Masukan | Retur PK | Retur PM |
|---|---|---|---|---|
| `#filterTaxInvoiceDate` | `p-calendar` rentang | sama | sama | sama |
| `#filterTaxInvoicePeriod` | `p-dropdown` | `p-multiselect` | `p-multiselect` | `p-multiselect` |
| `#filterTaxInvoiceYear` | `p-columnfilter` (input teks) | sama | sama | sama |
| Default saat halaman dibuka | Desember / 2026 | November, Desember / 2026 | – / 2026 | – / – |

- **Tabel tidak memuat data** sampai tombol refresh (`button[icon="pi pi-refresh"]`) diklik, termasuk saat filternya masih default. Mengubah filter juga tidak memuat ulang tabel sebelum refresh diklik.
- Klik Selenium pada tombol refresh bisa ditolak (`ElementClickInterceptedException`) karena tertutup bar navigasi atas yang fixed (`ul.tw-nav-list`). Klik lewat JavaScript berhasil.
- Navigasi menu lewat klik Selenium pada `li` (cara aksi sekarang) berhasil.
- **Masa Pajak dropdown** (Pajak Keluaran): dikosongkan lewat `#filterTaxInvoicePeriod .p-dropdown-clear-icon`. Label kosongnya "Pilih Masa Pajak".
- **Masa Pajak multiselect** tidak punya ikon hapus. Panelnya `.p-multiselect-panel` dibuka dengan mengklik `#filterTaxInvoicePeriod .p-multiselect`.
  - Item: `.p-multiselect-item`, labelnya nama bulan Indonesia. Item terpilih punya kelas `p-highlight`, dan klik membalik pilihan.
  - Panel ditutup dengan `.p-multiselect-close`.
  - Label hasil, misalnya "November, Desember", ada di `.p-multiselect-label`.
- **Tahun:** `#filterTaxInvoiceYear input`. Mengosongkan nilai lalu memicu event `input` membuat filter tahun kosong.
- **Tanggal Faktur:** input `#TaxInvoiceDate` bersifat `readonly`. Popup kalender `.p-datepicker` dipasang di `body`.
  - Isi input berformat `dd-MM-yyyy - dd-MM-yyyy`, misalnya `10-12-2026 - 11-12-2026`.
  - Klik pertama memilih tanggal awal, klik kedua memilih tanggal akhir. Popup tetap terbuka setelahnya.
  - Lompat ke bulan lain: `.p-datepicker-year` → `.p-yearpicker-year` (satu dekade per tampilan, misalnya "2020 - 2029"; tombol prev/next pindah dekade) → `.p-monthpicker-month` (label Inggris "Jan".."Dec", dipilih berdasarkan indeks) → `td > span:not(.p-disabled)` (nomor tanggal).
  - Tombol "Clear" di `.p-datepicker-buttonbar` mengosongkan pilihan. Popup ditutup dengan Escape atau klik di luar.
- **Bukti filter tanggal bisa bekerja sendiri:** dengan masa dan tahun kosong serta rentang 10–11 Desember 2026, tabel hanya berisi faktur 10-12-2026 (14 baris) dan 11-12-2026 (36 baris). Filter tanggal digabung dengan masa/tahun secara AND, jadi default CoreTax harus dikosongkan supaya rentang tanggal tidak terpotong.

## Sasaran

1. **`src/actions/invoice_filters.py` (baru)**
   - `InvoiceFilters` (dataclass) berisi:
     - `bulan: Optional[str]`, nama bulan Indonesia;
     - `tahun: Optional[str]`;
     - `tanggal_dari: Optional[date]` dan `tanggal_sampai: Optional[date]`.

     `None` berarti "Semua" (tidak difilter).
   - `InvoiceFilters.from_inputs(bulan, tahun, dari_text, sampai_text)`:
     - mengubah "Semua" atau string kosong menjadi `None`;
     - mem-parse tanggal `dd-mm-yyyy`;
     - kalau hanya satu tanggal diisi, rentangnya satu hari;
     - melempar `ValueError` berpesan Indonesia kalau format salah, tanggal tidak valid, atau *Dari* > *Sampai*.
   - `describe()` untuk log, misalnya `Masa Pajak: Semua 2026 | Tanggal Faktur: 10-12-2026 s.d. 11-12-2026`.
   - `filename_suffix()`, misalnya `_202612` untuk masa dan `_20261210-20261211` untuk tanggal. Get Data memakai ini untuk nama file.
   - `apply_invoice_filters(driver, filters)` bekerja di halaman daftar faktur yang sedang terbuka dan **selalu** mengatur ketiga filter:
     - **Masa Pajak:** mengenali `p-dropdown` atau `p-multiselect`. Hasil akhirnya tepat `[bulan]`, atau kosong kalau `None`. Untuk multiselect, item terpilih yang tidak diminta di-uncheck dan bulan yang diminta dicentang.
     - **Tahun:** input dikosongkan lalu diisi `tahun`, atau dibiarkan kosong kalau `None`.
     - **Tanggal Faktur:** popup dibuka → Clear. Kalau ada rentang, untuk tanggal awal lalu akhir: tahun → bulan → tanggal. Lalu popup ditutup.
     - **Refresh:** diklik lewat JavaScript.
     - **Verifikasi:** label masa, nilai tahun dan isi `#TaxInvoiceDate` dibaca ulang. Kalau tidak sesuai, `InvoiceFilterError` dilempar dengan pesan Indonesia.
   - Logika murni dipisah supaya bisa diuji tanpa browser: bulan mana yang perlu di-toggle, dan string tanggal yang diharapkan di input.
2. **Aksi.** `DownloadPDFAction`, `DownloadXLSXAction`, `DownloadXMLMonitoringAction` dan `GetDataAction`:
   - menerima `masa_pajak_bulan` dan `masa_pajak_tahun` (boleh `None`), plus `tanggal_faktur_dari` dan `tanggal_faktur_sampai` (`date` atau `None`), lalu menyusun `InvoiceFilters`;
   - langkah filter di `_navigate_and_filter` ketiga aksi download diganti dengan `apply_invoice_filters`. Langkah navigasi tidak berubah. Kegagalan filter tetap menghentikan proses dengan `ERROR: Gagal menerapkan filter ...`;
   - `GetDataAction` memanggil `apply_invoice_filters` di halaman yang sedang terbuka, menggantikan `_select_tahun_pajak` dan `_select_masa_pajak`, di kedua jalur (HTML dan network capture). `_generate_filename` memakai `filename_suffix()`.
3. **GUI (tab CoreTax).**
   - Dropdown Bulan dan Tahun mendapat opsi "Semua" di posisi pertama. Nilai default tidak berubah.
   - Bagian baru "Tanggal Faktur Pajak" berisi dua `CTkEntry`, "Dari" dan "Sampai" (placeholder `dd-mm-yyyy`), keduanya opsional.
   - Saat proses dimulai, `InvoiceFilters.from_inputs` dipanggil. Kalau terjadi `ValueError`, muncul notifikasi error dan proses tidak dimulai.
   - Log awal memakai `describe()`.
   - `create_action()` meneruskan nilai filter ke keempat aksi di atas.
   - Daftar bulan/tahun untuk tab Cek Import dipisah, jadi tidak ikut mendapat opsi "Semua".

## Bukan sasaran

- Tab Cek Import dan `CekImportCoretaxAction` tidak diubah.
- Filter Tanggal Retur (`filterReturnDate`) dan menu "Dokumen Lain" (`special-*`) tidak didukung.
- Pemilihan lebih dari satu bulan di multiselect tidak didukung. GUI tetap satu bulan.
- Langkah navigasi Dashboard → menu tidak diubah.
- Get Detail Data tidak memakai filter ini.
- Tidak ada dependency baru (misalnya widget kalender).

## Anti-sasaran (gagal walau secara teknis jalan)

- "Semua" hanya berarti filter tidak disentuh, sehingga default CoreTax (misalnya Desember 2026, atau Nov+Des di Pajak Masukan) masih aktif.
- Bulan yang diminta ditambahkan ke pilihan multiselect yang sudah ada, bukan menggantikannya.
- Filter diubah tetapi tabel tidak di-refresh, sehingga aksi memproses data lama atau tabel kosong.
- Filter gagal diterapkan tetapi aksi tetap jalan dengan data yang salah.

## Pengujian

- **Unit test (`tests/test_invoice_filters.py`):**
  - `from_inputs`: "Semua", string kosong, satu tanggal, rentang, format salah, tanggal tidak valid, dan *Dari* > *Sampai*.
  - `describe()` dan `filename_suffix()`.
  - Logika toggle multiselect.
  - String tanggal yang diharapkan.
  - Urutan aksi `apply_invoice_filters` pada driver palsu: refresh selalu diklik, dan kegagalan verifikasi melempar error.
- Test aksi yang ada disesuaikan dengan helper baru.
- **Uji langsung di CoreTax** (akun UMI → impersonate) di keempat menu, dengan memanggil `apply_invoice_filters` lalu membaca kolom Tanggal Faktur, Masa dan Tahun di baris tabel. Skenarionya:
  1. Semua / Semua;
  2. bulan + tahun;
  3. tahun saja;
  4. rentang tanggal saja, termasuk lintas bulan;
  5. tanggal + masa.
- **Satu aksi end-to-end:** Get Data (JSON) dengan rentang tanggal, lalu isi file output diperiksa.
