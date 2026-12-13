# Ambil Detail Data via API `view` — Desain

Tanggal: 2026-12-13. Desain disetujui user di percakapan ("ok sesuai, lanjut tulis spec-nya").

## Tujuan dan alasan

User ingin metode paling optimal untuk mengambil detail setiap faktur di daftar, berdasarkan `CORETAX_URL_PK_DETAIL_VIEW`, `CORETAX_URL_PM_DETAIL_VIEW` dan padanannya untuk retur. Aksi "Ambil Detail Data (JSON/XLSX)" yang ada sekarang tidak berfungsi:

- tidak membuka menu dan tidak memakai filter;
- mencari tombol dengan selektor gaya Playwright (`a:has-text(...)`) yang tidak dikenal Selenium;
- membaca label dari dialog yang tidak ada di CoreTax.

Jadi aksinya ditulis ulang.

## Temuan di CoreTax (dicek langsung 2026-12-13, akun UMI → impersonate UNICHELL MAKMUR INDONESIA)

**Membuka detail dengan klik.** Tombol detail di tiap baris adalah `#EditButton` (ikon pensil). Tombol ini membuka halaman `e-invoice-portal/id-ID/edit-<menu>/<RecordId>`, yang memanggil ±7 request (tinsearch, referensi, `view`, `get-last-updated-date`).

- Pajak Masukan membuka `edit-input-invoice/<RecordId>;shouldModifyStatus=true`. Probe tidak melihat request tulis, tetapi halaman edit tidak boleh dibuka massal.
- Cara ini lambat: navigasi SPA per faktur, ±10 detik.

**API detail.** Keempat menu sama-sama memakai `POST https://coretaxdjp.pajak.go.id/einvoiceportal/api/<menu>/view`:

| Menu | Path | Konfigurasi |
|---|---|---|
| Pajak Keluaran | `outputinvoice/view` | `urls.CORETAX_URL_PK_DETAIL_VIEW` (sudah ada) |
| Pajak Masukan | `inputinvoice/view` | `urls.CORETAX_URL_PM_DETAIL_VIEW` (sudah ada) |
| Retur Pajak Keluaran | `outputreturn/view` | `urls.CORETAX_URL_RPK_DETAIL_VIEW` (baru) |
| Retur Pajak Masukan | `inputreturn/view` | `urls.CORETAX_URL_RPM_DETAIL_VIEW` (baru) |

- Body: `{"RecordIdentifier": "<RecordId dari daftar>", "TaxpayerAggregateIdentifier": "<id wajib pajak aktif>"}`.
- Halaman PK, PM dan RPK juga mengirim `"EinvoiceVATStatus": "VAT_VAT"`. Uji 255 faktur PM tanpa field itu memberi hasil sama (255/255 sukses), jadi field ini tidak dikirim.
- `RecordIdentifier` sama dengan `RecordId` di record daftar, dan sama dengan id di URL halaman edit.
- Header, token dan cara menangkapnya sama dengan API daftar dan PDF di `docs/superpowers/specs/2026-12-13-download-pdf-api-design.md`. `TaxpayerAggregateIdentifier` diambil dari body daftar yang tertangkap.

**Kecepatan** (dipanggil dari halaman dengan header yang tertangkap):

| Uji | Faktur | Paralel | Waktu | Faktur/detik |
|---|---|---|---|---|
| PK 10-12-2026 | 35 | 1 / 4 / 8 | 6,5 / 1,1 / 0,6 detik | 5,4 / 32 / 57 |
| PM Masa 2026 (2.090 baris barang) | 255 | 8 / 16 | 4,6 / 3,6 detik | 56 / 71 |

- Pada paralel 16, latensi p50 naik dari 122 ke 210 ms. Paralel 8 dipakai.
- Ukuran respons rata-rata ±11 KB per faktur (31–37 KB untuk faktur 34–40 baris). Separuhnya adalah `Payload.FormData`, string JSON yang isinya sama dengan `Payload.FormDataObj`.

**Isi respons.** `{"IsSuccessful": true, "Payload": {...}}`.

Faktur (PK, PM):

- `Payload`: `RecordId`, `InvoiceStatus` (mis. `APPROVED`), `SellerTIN`, `SellerName`, `BuyerTIN`, `BuyerName` (disensor `SINAR*****`), `TaxInvoiceNumber`, `TaxInvoiceDate`, `LastUpdatedDate`.
- `FormDataObj.TransactionDocumentData`: `TaxInvoiceNumber`, `TransactionCode` (`TD.00304`), `InvoiceDate`, `InvoiceType` (`TD.00400`), `AdditionalInformation`, `Period` (`TD.00712`), `Year`, `Reference`, `FacilityStamp`, `SellerAddress`, `DownPayment`, `RestOfPayment`.
- `FormDataObj.BuyerInformationData`: `BuyerTIN`, `IDDocument` (`BY.00204`), `IDDocumentNumber`, `BuyerTaxpayerName` (disensor), `BuyerTaxpayerNameInClear`, `BuyerTaxpayerAddress`, `BuyerTaxpayerEmail`.
- `FormDataObj.TransactionDetailsData.Rows[]`: `Type` (`GOODS`/`SERVICES`), `Name`, `Code`, `Quantity`, `Unit` (`UM.0033`), `UnitPrice`, `TotalPrice`, `Discount`, `TaxBase`, `OtherTaxBase`, `VATRate`, `VAT`, `STLGRate`, `STLG`.
- `FormDataObj.TransactionDetailsData.FooterRow`: `TotalPrice`, `TotalDiscount`, `TaxBaseTotal`, `OtherTaxBaseTotal`, `VATTotal`, `STLGTotal`.

Retur (RPK, RPM):

- `Payload`: `InvoiceStatus`, `ReturnNumber`, `ReturnDate`, `TaxInvoiceNumber`, `TaxInvoiceDate`.
- `TransactionDocumentData`: `InvoiceNumber`, `InvoiceDate`, `TIN`, `Name` (penjual), `BuyerTIN`, `BuyerName`, `BuyerAddress`, `TransactionCode`, `ReturnDocumentNumber`, `ReturnDate`, `ReportingPeriod` (tanggal; `0001-01-01T00:00:00` berarti kosong), `Creditable` (`EINVOICE_CREDITABLE_YES`), `ReturnTaxBase`, `ReturnOtherTaxBase`, `ReturnVAT`, `ReturnSTLG`, `TaxInvoiceYear`, `TaxInvoicePeriod`.
- `Rows[]`: semua field baris faktur, plus `ReturnQuantity`, `ReturnDiscount`, `ReturnTaxBase`, `ReturnOtherTaxBase`, `ReturnVAT`, `ReturnSTLG`.
- `FooterRow`: tambahan `ReturnTaxBaseTotal`, `ReturnOtherTaxBaseTotal`, `ReturnVATTotal`, `ReturnSTLGTotal`, `ReturnDiscountTotal`.

Angka dikirim sebagai number JSON, NPWP dan nomor sebagai string.

**Total vs baris.** Di keempat contoh, total `FooterRow` sama dengan jumlah baris yang dibulatkan ke rupiah (mis. PPN baris 4.314.701,25, `VATTotal` 4.314.701). Untuk retur, `Return*Total` di `FooterRow` sama dengan `Return*` di `TransactionDocumentData`. Di contoh RPM, baris berisi `TaxBase`/`VAT` = 0 dan hanya kolom `Return*` yang terisi, sementara `FooterRow.TaxBaseTotal` berisi nilai faktur asal.

**Kode referensi.** `GET https://coretaxdjp.pajak.go.id/referencedata/api/currentreferencedata/id-ID/<TIPE1>,<TIPE2>,...` tidak butuh token, hanya `Content-Type` dan `Accept`. Respons: `Payload[] = {ReferenceDataType, Details[] = {Code, CodeName, CodeDescription}}`. Tipe yang dipakai:

| Tipe | Contoh |
|---|---|
| `TRANSACTION_CODE` | `TD.00304` → "04 - DPP Nilai Lain" |
| `EINVOICE_UNIT_MEASUREMENT` | `UM.0033` → "Lainnya" |
| `MONTH` | `TD.00712` → "Desember" |
| `E_INVOICE_TYPE` | `TD.00400` → "Normal" |
| `E_INVOICE_IDENTIFICATION` | `BY.00204` → "NPWP" |
| `E_INVOICE_STATUS`, `FACILITY_STAMP`, `E_ADDITIONAL_INFO`, `EINVOICE_CREDITABLE_YES`, `EINVOICE_CREDITABLE_NO` | |

Label yang dipakai adalah `CodeDescription`.

## Sasaran

1. **Modul `src/actions/detail_api.py`.**
   - Peta tax type → URL `view` dari konfigurasi di atas, dengan default bawaan bila kunci tidak ada.
   - Script halaman `view`: menerima daftar body dan paralel, mengembalikan satu `{status, payload, error}` per body sesuai urutan. Yang dikirim ke Python hanya `Payload` tanpa `FormData`.
   - Pemuat kode referensi: satu GET per run, hasilnya `dict code → CodeDescription`.
   - Fungsi murni payload → baris `Faktur` dan baris `Barang` (versi faktur dan versi retur). Kode tanpa label tetap ditulis apa adanya.
2. **Bagian bersama dengan download PDF.** Navigasi menu + filter, penangkapan daftar menu yang benar, pengambilan semua halaman daftar (1000 per request, buang `RecordId` berulang + peringatan) dan penanganan 401 dipindah dari `DownloadPDFAction` ke satu mixin yang dipakai kedua aksi. Perilaku download PDF tidak berubah.
3. **`GetDetailDataAction` ditulis ulang.**
   - Membuka menu sendiri dan memakai filter Masa Pajak dan Tanggal Faktur dari GUI. `create_action()` meneruskan `filter_kwargs`.
   - Alurnya:
     1. Navigasi dan filter.
     2. Ambil daftar.
     3. Muat kode referensi.
     4. Ambil detail per 40 faktur dengan 8 paralel. Stop dicek di setiap batch; progres "Detail x / total".
     5. Detail yang gagal dicoba ulang sekali.
     6. Bangun baris, simpan.
   - Pesan akhir: `Selesai! N faktur, M baris barang, K gagal. File: <path>`.
   - Mengembalikan `False` bila semua detail gagal.
4. **Output XLSX:** `data/xlsx/detail_<jenis><suffix filter>_<YYYYMMDD_HHMMSS>.xlsx`.
   - `<jenis>`: `pajak_keluaran`, `pajak_masukan`, `retur_pajak_keluaran`, `retur_pajak_masukan`. Suffix sama dengan `InvoiceFilters.filename_suffix()`.
   - **Sheet `Faktur`**, satu baris per faktur, untuk PK/PM: Nomor Faktur, Tanggal Faktur, Masa, Tahun, Status, Jenis Faktur, Kode Transaksi, Referensi, NPWP Penjual, Nama Penjual, Alamat Penjual, NPWP Pembeli, Nama Pembeli, Alamat Pembeli, Keterangan Tambahan, Cap Fasilitas, Jumlah Baris, Total Harga, Total Diskon, DPP, DPP Nilai Lain, PPN, PPnBM.
     - Nama pembeli diambil dari `BuyerTaxpayerNameInClear`; bila kosong, dari `BuyerTaxpayerName`.
   - **Sheet `Faktur` untuk RPK/RPM:** Nomor Retur, Tanggal Retur, Masa Pelaporan, Nomor Faktur, Tanggal Faktur, Masa Faktur, Tahun Faktur, Status, Kode Transaksi, Dapat Dikreditkan, NPWP Penjual, Nama Penjual, NPWP Pembeli, Nama Pembeli, Alamat Pembeli, Jumlah Baris, DPP Retur, DPP Nilai Lain Retur, PPN Retur, PPnBM Retur.
   - **Sumber total.** PK/PM: Total Harga, Total Diskon, DPP, DPP Nilai Lain, PPN, PPnBM dari `FooterRow` `TotalPrice`, `TotalDiscount`, `TaxBaseTotal`, `OtherTaxBaseTotal`, `VATTotal`, `STLGTotal`. RPK/RPM: DPP/DPP Nilai Lain/PPN/PPnBM Retur dari `FooterRow` `ReturnTaxBaseTotal`, `ReturnOtherTaxBaseTotal`, `ReturnVATTotal`, `ReturnSTLGTotal`. Nilai baris ditulis apa adanya, termasuk 0 di baris RPM.
   - **Sheet `Barang`**, satu baris per barang/jasa: Nomor Faktur (dan Nomor Retur untuk retur), Tanggal Faktur, NPWP dan Nama lawan transaksi, No, Jenis (Barang/Jasa), Kode, Nama Barang/Jasa, Jumlah, Satuan, Harga Satuan, Total Harga, Diskon, DPP, DPP Nilai Lain, Tarif PPN, PPN, Tarif PPnBM, PPnBM.
     - Lawan transaksi: pembeli untuk PK/RPK, penjual untuk PM/RPM.
     - Untuk retur ditambah Jumlah Retur, Diskon Retur, DPP Retur, DPP Nilai Lain Retur, PPN Retur, PPnBM Retur.
   - **Sheet `Gagal`** hanya ada bila ada detail yang gagal: Nomor Faktur/Retur, RecordId, Alasan.
   - Angka ditulis sebagai angka, tanggal sebagai tanggal Excel, NPWP dan nomor sebagai teks (nol di depan tetap ada).
5. **Output JSON:** `data/json/detail_<jenis><suffix>_<YYYYMMDD_HHMMSS>.json`. Isinya list objek per faktur dengan kunci snake_case yang sama dengan kolom `Faktur` (mis. `nomor_faktur`, `kode_transaksi`, `total_dpp`), ditambah `barang: [...]` berisi kunci kolom `Barang` tanpa kolom faktur yang berulang. Tanggal dalam format ISO `YYYY-MM-DD`. Faktur yang gagal tidak masuk file; mereka ada di log dan pesan akhir.
6. **`DataHandler` mendapat penyimpan XLSX multi-sheet.** `save_xlsx` yang lama tidak berubah.
7. **Konfigurasi.** `urls.CORETAX_URL_RPK_DETAIL_VIEW` dan `urls.CORETAX_URL_RPM_DETAIL_VIEW` ditambahkan ke default `config.py` dan `settings.yaml.example`.

## Penanganan error

- **Daftar menu ini tidak tertangkap** → `ERROR: Request daftar CoreTax tidak tertangkap, muat ulang halaman lalu coba lagi`, return `False`. Tidak ada cadangan klik (keputusan user).
- **Daftar kosong** → `ERROR: Tidak ada data untuk diambil detailnya`.
- **Daftar HTTP ≠ 200** → pesan sama dengan download PDF.
- **401** → sesi diperbarui sekali seperti di download PDF. Bila masih 401: pesan sesi kedaluwarsa yang sama, tidak ada file.
- **Error browser** (`WebDriverException`) → `ERROR: Pengambilan detail terhenti (<alasan>). <n> faktur sudah diambil, belum disimpan; jalankan ulang.` Tidak ada file.
- **Stop** → `Proses dihentikan oleh user`, tidak ada file. Data setengah jadi tidak boleh terlihat lengkap.
- **Detail gagal setelah retry** → masuk sheet `Gagal`, log `Gagal ambil detail <nomor>: <alasan>`, dihitung di pesan akhir.
- **Kode referensi gagal dimuat** → peringatan `Label kode CoreTax tidak termuat, kode ditulis apa adanya`; proses jalan terus.
- **Jawaban yang tidak terbaca** (bukan JSON, `null`, `IsSuccessful: false`) → detail itu gagal dengan alasan dari server bila ada. Batch tetap selesai.

## Bukan sasaran

- Download PDF, Download XLSX, XML Monitoring, Get Data (daftar) dan Cek Import tidak diubah, kecuali pemindahan bagian bersama di Sasaran 2.
- Tidak ada cadangan klik halaman edit.
- Paralel tidak lebih dari 8.
- Tidak ada request dari Python dengan token. Selenium Wire tidak dipakai.
- Data uang muka (`DownpaymentHistories`) tidak diurai.

## Anti-sasaran (gagal walau secara teknis jalan)

- **Token keluar dari halaman.** Token tidak boleh dikembalikan ke Python, ditulis ke log atau file.
- **Filter user diabaikan.** Detail yang diambil harus faktur dari daftar yang difilter di menu yang dipilih.
- **Faktur hilang tanpa jejak.** Setiap faktur di daftar harus ada di `Faktur`, di `Gagal`, atau terhitung di pesan Stop/error.
- **Angka jadi teks atau NPWP kehilangan nol di depan.**
- **Total sheet `Faktur` tidak cocok dengan jumlah baris `Barang`** untuk faktur yang sama, dengan toleransi pembulatan 1 rupiah per faktur. Untuk PK/PM: DPP, DPP Nilai Lain, PPN dan PPnBM. Untuk retur: keempat kolom Retur.
- **Membuka halaman edit faktur**, terutama Pajak Masukan dengan `shouldModifyStatus=true`.
- **Download PDF jadi berubah perilaku** karena pemindahan bagian bersama.

## Pengujian

- **Fungsi murni:** payload contoh sintetis (bentuk sama dengan respons asli, data karangan; data asli CoreTax tidak masuk repo) untuk faktur dan retur.
  - Kolom dan urutannya, label kode, kode tanpa label.
  - Nama pembeli tanpa sensor, `ReportingPeriod` kosong, angka tetap angka, NPWP tetap string.
  - Lawan transaksi PK vs PM.
- **Alur dengan fake API:**
  - Daftar beberapa halaman, detail per batch, retry sekali, semua gagal.
  - 401 sekali dan dua kali, error browser, Stop di antara batch, daftar tidak tertangkap / menu lain, daftar kosong.
  - Isi file XLSX (sheet `Faktur`, `Barang`, `Gagal`, tipe sel) dan JSON (bersarang).
- **Script `view` dijalankan di Node** dengan `XMLHttpRequest` palsu: urutan hasil, paralel, jawaban `null`/bukan JSON/`IsSuccessful: false`, dan `FormData` tidak ikut dikirim.
- **Tes download PDF yang ada** tetap lulus setelah pemindahan ke mixin.
- **Verifikasi langsung di CoreTax** untuk PK, PM, RPK dan RPM:
  - jumlah faktur sama dengan daftar;
  - total `Faktur` sama dengan jumlah `Barang`;
  - waktu tercatat;
  - tidak ada `Bearer`/`Authorization`/`eyJ` di log.
