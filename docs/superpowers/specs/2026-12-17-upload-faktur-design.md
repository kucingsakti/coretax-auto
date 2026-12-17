# Upload Faktur Pajak Keluaran: desain

Tanggal: 2026-12-17. Status: disetujui pengguna (pendekatan "Lewat API dari dalam halaman").

## Tujuan

Pengguna sekarang meng-upload faktur Pajak Keluaran secara manual:
1. Filter Masa Pajak dan Status Faktur = CREATED.
2. Centang semua faktur, lalu klik **Upload Faktur**.
3. Isi password penanda tangan, lalu klik **Konfirmasi Tanda Tangan**.
4. Baca notifikasi sukses atau error, lalu refresh daftar.

Langkah centang dan upload harus diulang untuk setiap halaman tabel. Fitur ini mengotomatiskan semuanya untuk satu Masa Pajak, dengan tanda tangan memakai `sign_pass` akun yang sedang login.

**Bukan tujuan:**
- Retur, Pajak Masukan, dan Dokumen Lain.
- Terbitkan massal (`bulk-sign-invoice`).
- Provider tanda tangan berbasis OTP.
- Membuat atau mengubah faktur.

**Anti-tujuan, yang membuat fitur ini gagal walaupun "jalan":**
- Mengirim faktur tanpa persetujuan eksplisit pengguna.
- Mengirim faktur yang bukan CREATED.
- Mengirim ulang kelompok yang hasilnya belum diketahui.
- Password muncul di log, file, atau pesan.
- Password salah dicoba berulang kali sampai sertifikat terkunci.

## Temuan dari kode halaman CoreTax (2026-12-17, baca-saja)

**Tombol Upload Faktur** (`SubmitSelectedInvoicesButton` di `einv-output-invoice-grid-form`) membuka modal `dcmshr-sign-outside-document-popup`. Isi modal:
- **Jenis:** `02` (Tanda Tangan Pembayar Pajak), tetap.
- **Provider:** hasil `POST /registrationportal/api/DigitalCertificate/digitalCertificateList {SignerId}`, diurutkan menurut `Code`, lalu yang pertama dipilih. Untuk akun UMI hasilnya satu: `00` (Kode Otorisasi DJP). Request ini sudah dicoba dan berhasil.
- **ID Penanda Tangan:** `RepresentativeTin` bila `Impersonating`, kalau tidak `user_name`. Keduanya klaim di token login.
- **Kata Sandi Penandatangan.**

**Konfirmasi Tanda Tangan** untuk provider `00` atau `08` berjalan begini:
1. `POST /documentmanagementportal/api/documentOutbound/validate-sign {Nik, Passphrase}`. Jawabannya `Payload.KodeResponse == 1` bila benar, kalau tidak `Payload.ErrMessage`. URL ini diturunkan dari pola gateway, yaitu nama portal tanpa tanda hubung + `/api`, dan perlu dipastikan saat implementasi.
2. Lalu modal mengirim `SignParameter = {Type: "02", Provider, SignerID, SignerPassword}`.

**Pengiriman:** `POST /einvoiceportal/api/outputinvoice/submit-list` dengan body:
- `RecordIds`: baris yang dicentang;
- `EinvoiceVATStatus`: `sessionStorage` (kunci kemungkinan `vatStatus`, dipastikan saat implementasi);
- `SignParameter`;
- `SignedTaxpayerAggregateIdentifier`: `RepresentativeId` bila impersonate, kalau tidak `taxpayer_id`.

Jawabannya `IsSuccessful` beserta `Message`. Bila sukses, CoreTax menampilkan "Berhasil upload Faktur Pajak Keluaran!".

**Daftar faktur:** `outputinvoice/list` membawa filter `TaxInvoiceStatus` (`MatchMode: contains`, nilai berupa daftar, bawaannya `["CREATED","APPROVED","SAVED_INVALID"]`), `TaxInvoicePeriod` dan `TaxInvoiceYear`. Setiap record punya `TaxInvoiceStatus`.

**Token login:** di dalam halaman tersedia klaim `Impersonating` (teks `"true"`), `RepresentativeId`, `RepresentativeTin`, `taxpayer_id` dan `user_name`.

## Pendekatan

1. **Lewat API dari dalam halaman (dipilih pengguna).** Panggil endpoint yang sama dengan tombol CoreTax, dengan header request CoreTax terakhir, seperti fitur PDF dan Detail. Cepat, tidak perlu mencentang per halaman, dan hasil per faktur bisa dilaporkan.
2. **Terbitkan massal `bulk-sign-invoice`.** Ditolak: dibatasi ke bulan berjalan, hasilnya asinkron, dan cara servernya menandatangani tidak bisa dipastikan tanpa benar-benar menjalankannya.
3. **Meniru klik di layar.** Ditolak: lambat dan rapuh, karena centang hanya berlaku per halaman tabel.

## Perilaku

### Menu

Di tab CoreTax, bagian Aksi, ada kelompok baru **"Upload faktur"** berisi dua aksi:
- **"Pratinjau Upload Faktur"** (`ActionType.UPLOAD_FAKTUR_PREVIEW`).
- **"Upload Faktur (tanda tangan)"** (`ActionType.UPLOAD_FAKTUR`).

Syarat menjalankan kedua aksi:
- **Tipe Pajak harus Pajak Keluaran.** Kalau lain, proses ditolak sebelum mulai dengan pesan "Upload Faktur hanya untuk Pajak Keluaran".
- **Filter Masa Pajak harus aktif dengan bulan dan tahun terisi**, bukan Semua. Kalau tidak, proses ditolak dengan "Upload Faktur memerlukan Masa Pajak (bulan dan tahun)". Filter Tanggal Faktur tetap diterapkan bila dicentang.

### Alur Upload Faktur

1. **Password.** Ambil `sign_pass` milik akun yang dipakai browser login (`self.browser_account`). Kalau kosong, gagal dengan pesan "Kata sandi penanda tangan untuk akun {nama} belum diisi (tab Settings)". Langkah ini terjadi sebelum navigasi.
2. **Buka daftar.** Buka menu Pajak Keluaran dan terapkan filter (`InvoiceListMixin._navigate_and_filter`), lalu tangkap request daftar.
3. **Ambil faktur CREATED.** Ambil semua halaman daftar dengan body request yang ditangkap, ditambah `TaxInvoiceStatus` diganti `["CREATED"]`. Sebagai pengaman tambahan, hanya record yang `TaxInvoiceStatus == "CREATED"` yang dipakai. Kalau tidak ada, selesai dengan pesan "Tidak ada faktur CREATED pada Masa Pajak {bulan} {tahun}" dan hasil sukses.
4. **Konfirmasi.** Tampilkan dialog Ya/Tidak lewat callback `confirm(message)` dari GUI: "{N} faktur CREATED Masa Pajak {bulan} {tahun} akan di-upload dan ditandatangani atas nama akun {nama}. Tindakan ini tidak bisa dibatalkan. Lanjutkan?". Kalau jawabannya Tidak (atau dialog ditutup, atau Stop ditekan), berhenti dengan "Upload dibatalkan, tidak ada faktur yang dikirim".
5. **Penanda tangan.** Baca klaim dari token di dalam halaman, lalu ambil daftar sertifikat.
   - Provider = `Code` terkecil.
   - Kalau provider bukan `00`/`08`, gagal dengan "Penyedia tanda tangan {kode} {deskripsi} tidak didukung (perlu OTP)".
   - Kalau daftar sertifikat kosong atau gagal, gagal dengan "Sertifikat digital penanda tangan tidak ditemukan".
6. **Cek password, sekali saja.** Panggil `validate-sign`. Kalau `KodeResponse != 1`, gagal dengan "Kata sandi penanda tangan ditolak CoreTax: {ErrMessage}" dan tanpa percobaan ulang.
   - **Keputusan saya:** password yang ditolak diingat selama aplikasi terbuka. Disimpan hanya di memori, berupa nama akun + hash password, tidak ditulis ke disk.
   - Pratinjau dan Upload berikutnya untuk akun itu langsung ditolak tanpa memanggil `validate-sign`, dengan pesan "Kata sandi penanda tangan akun {nama} sudah ditolak CoreTax; perbaiki di tab Settings". Penolakan ini hilang setelah `sign_pass` diubah atau aplikasi dibuka ulang.
   - Tujuannya: percobaan ulang yang berulang tidak sampai mengunci sertifikat, karena batas kuncinya belum diketahui.
7. **Kirim per kelompok.** Kirim `submit-list` per kelompok `UPLOAD_BATCH = 25` RecordId, berurutan, dengan batas waktu skrip 300 detik. **Keputusan saya:** 25, bukan 50, karena lama satu kelompok belum pernah diukur. Kelompok yang melewati batas waktu menghentikan pengiriman, jadi kelompok kecil memperkecil jumlah faktur yang hasilnya tidak diketahui.
   - Sebelum tiap kelompok, cek Stop. Kelompok yang sudah terkirim tidak bisa ditarik.
   - **401:** sesi diperbarui sekali lewat `_with_auth_retry`. Ini aman karena request yang ditolak 401 belum diproses.
   - **`IsSuccessful` true:** kelompok itu diberi keterangan "Terkirim".
   - **`IsSuccessful` false:** `Message` dicatat untuk RecordId kelompok itu, lalu lanjut ke kelompok berikutnya.
   - **Status 0, HTTP lain, atau jawaban tidak terbaca:** berhenti mengirim. Kelompok itu dicatat "Hasil tidak diketahui (koneksi), cek di CoreTax" dan tidak dikirim ulang.
   - Progres: "Upload kelompok {i}/{n} ({x}/{N} faktur)...".
8. **Ambil ulang.** Ambil ulang daftar **tanpa filter status** (filter `TaxInvoiceStatus` dihapus dari body yang ditangkap), supaya status apa pun ikut terbaca, lalu cocokkan `RecordId` untuk status akhir, `ESignStatus` dan Nomor Faktur.
   - **Keputusan saya:** belum diketahui apakah CoreTax menyetujui faktur langsung di dalam `submit-list` atau memprosesnya belakangan. Karena itu daftar diambil ulang tiap 10 detik, paling lama 60 detik, sampai tidak ada lagi faktur terkirim yang masih CREATED.
   - Status lain dilaporkan apa adanya.
   - Kalau pengambilan ulang gagal, laporan memakai keterangan per kelompok saja.
9. **Laporan.** Tulis XLSX dan ringkasan: "Selesai: {a} faktur APPROVED, {c} masih CREATED, {g} gagal/tidak diketahui. File: {path}". Hasil aksi:
   - sukses bila semua faktur yang dikirim berstatus APPROVED;
   - gagal (`False`) bila ada yang belum, tapi laporan tetap ditulis.

   Kalau ada kelompok yang hasilnya tidak diketahui, pesan akhir dan laporan memuat peringatan: "{u} faktur hasilnya tidak diketahui; cek statusnya di CoreTax sebelum menjalankan Upload lagi, karena faktur yang masih CREATED akan dikirim ulang". **Keputusan saya:** tidak ada daftar tersimpan antar-proses. Peringatan ini dianggap cukup.

### Alur Pratinjau

Langkahnya:
1. Langkah 1–3 di atas.
2. Cek penanda tangan dan password (langkah 5–6). Ini tidak menandatangani atau mengirim apa pun, dan berguna untuk memastikan `sign_pass` benar sebelum upload sungguhan. **Ini panggilan sungguhan ke CoreTax: satu percobaan password per pratinjau.**
3. Tulis XLSX daftar faktur yang akan di-upload, dengan keterangan "Pratinjau, belum dikirim".

Pesan akhir: "Pratinjau: {N} faktur CREATED akan di-upload. Kata sandi penanda tangan benar. File: {path}". Tanpa dialog konfirmasi.

### Laporan XLSX

- **Lokasi:** `data/xlsx/upload_faktur_{yyyymm}_{yyyymmdd_HHMMSS}.xlsx`, atau `pratinjau_upload_faktur_...` untuk pratinjau.
- **Sheet "Upload Faktur", satu baris per faktur:**
  - Nomor Faktur (dari daftar setelah upload; kosong bila belum terbit);
  - Tanggal Faktur;
  - NPWP Pembeli, Nama Pembeli;
  - Referensi;
  - Harga Jual, DPP Nilai Lain, PPN, PPnBM;
  - Status Awal, Status Akhir, Status e-Sign;
  - Keterangan;
  - RecordId.

### Settings

Form akun di tab Settings mendapat kolom **"Kata Sandi Penanda Tangan"** (tersamar `*`), dimuat dan disimpan sebagai `sign_pass` akun itu. **Keputusan saya**: tanpa kolom ini, `sign_pass` akun lain hanya bisa diisi dengan mengedit `settings.yaml`.

### Keamanan

- **Password:** hanya dikirim sebagai argumen `execute_async_script` ke halaman, lalu ke CoreTax seperti modal aslinya. Password tidak pernah masuk `update_progress`, log, pesan exception, laporan, atau hasil skrip yang kembali ke Python.
- **Token:** tetap di halaman. Klaim dibaca di dalam halaman, dan yang kembali ke Python hanya nilai yang perlu: ID penanda tangan, ID wajib pajak, kode provider.
- **ID penanda tangan (NIK)** tidak ditulis ke log.
- **Konfirmasi** wajib sebelum kelompok pertama dikirim. Tanpa jawaban Ya eksplisit, tidak ada pengiriman.

## Struktur kode

- `src/actions/upload_api.py`: skrip halaman dan kelas `CoreTaxUploadApi`:
  - `fetch_created_page(first, rows)`;
  - `signer()`;
  - `validate_sign(nik, password)`;
  - `submit(record_ids, sign_parameter, signed_taxpayer_id)`.
- `src/actions/upload_faktur.py`: `UploadFakturAction(InvoiceListMixin, BaseAction)` dengan `preview: bool`, `sign_password`, `account_name`, `confirm`.
- GUI:
  - `ActionType` baru;
  - `UPLOAD_ACTIONS` dan label di `widgets.py`;
  - kolom ketiga di bagian Aksi;
  - pemeriksaan Tipe Pajak dan Masa Pajak di `start_process`;
  - cabang di `create_action`;
  - callback `confirm` yang menjalankan `messagebox.askyesno` di thread UI dan menunggu jawabannya;
  - kolom Settings.

## Pengujian

- **Unit:** semua dengan driver palsu yang mencatat panggilan skrip. Yang diuji:
  - menyaring hanya CREATED;
  - pembagian kelompok;
  - konfirmasi Tidak berarti tidak ada submit;
  - password kosong;
  - provider tidak didukung;
  - password ditolak, yang berarti validate dipanggil sekali dan tidak ada submit;
  - kelompok gagal dicatat lalu lanjut;
  - jawaban tidak terbaca membuat pengiriman berhenti tanpa kirim ulang;
  - Stop di antara kelompok;
  - 401 diperbarui sekali;
  - status akhir dari daftar ulang;
  - laporan XLSX;
  - password tidak muncul di pesan progres atau log mana pun.
- **GUI:** validasi Tipe Pajak dan Masa Pajak, `create_action`, dan kolom Settings tersimpan.
- **Uji langsung:**
  - Pratinjau di akun CAP (menyertakan satu cek password).
  - Upload sungguhan pertama dijalankan pengguna sendiri, di Masa Pajak dengan sedikit faktur CREATED.

## Diserahkan ke pembuat

- Nama fungsi dan skrip internal.
- Bentuk persis pesan selain yang tertulis di atas.
- Memastikan URL `validate-sign` dan kunci `vatStatus` dengan probe baca-saja sebelum menulis skripnya.


## Pembaruan 2026-12-17: 401 pada submit-list

Upload pertama di akun CAP berhenti di kelompok 1 karena `submit-list` menjawab 401, sehingga tidak ada faktur yang terkirim. Penyebabnya:
- Interceptor HTTP CoreTax menambahkan `TaxpayerAggregateIdentifier` (wajib pajak yang diwakili) ke body setiap POST. Body `submit-list` dari aplikasi tidak membawanya.
- Uji di akun UMI dengan `RecordIds: []` dan `SignParameter: null` (tidak ada faktur yang bisa ter-upload, tidak ada kata sandi yang dikirim):
  - tanpa field itu, jawabannya 401;
  - dengan field itu, jawabannya 400 dari logika aplikasi.
- Perbaikan: `submit-list` membawa `TaxpayerAggregateIdentifier` dari request daftar yang tertangkap. Kalau id itu tidak ada, proses berhenti sebelum konfirmasi.
- Interceptor yang sama menambahkan header `X-DGT-CODE` (hash body). Server tidak memeriksanya pada uji ini, tapi request yang dikirim ulang kini menghitungnya dari body-nya sendiri, sama seperti request CoreTax.
- Pesan akhir menyebut alasan pengiriman berhenti.
