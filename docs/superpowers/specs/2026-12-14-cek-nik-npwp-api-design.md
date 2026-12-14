# Cek NIK/NPWP via API `getTaxpayerDetail` — Desain

Tanggal: 2026-12-14. Pendekatan dan rancangan disetujui user di percakapan ("ok lanjut rancang pakai getTaxpayerDetail batch"; untuk WP INACTIVE: "ok pakai yang tetap valid plus kolom status_wp, lanjut").

## Tujuan dan alasan

Fitur Cek NIK NPWP sekarang mengetik tiap nomor di form e-Bupot, menekan Tab, lalu menunggu nama terisi atau popup "belum terdaftar". Satu nomor makan beberapa detik ditambah jeda acak, jadi ratusan nomor makan waktu lama. CoreTax punya API pencarian wajib pajak yang menjawab banyak nomor sekaligus dalam milidetik. User ingin validasi memakai API itu, dengan hasil Valid/Invalid yang sama seperti sekarang.

## Temuan di CoreTax (dicek langsung 2026-12-14, akun UMI → impersonate UNICHELL MAKMUR INDONESIA)

- CoreTax tidak punya menu khusus cek NIK/NPWP.
- Form e-Bupot memanggil `withholdingslipsportal/api/taxpayerdetail`, tetapi jawabannya terenkripsi dengan kunci yang dibuat halaman per sesi. Endpoint itu tidak dipakai.
- `POST https://coretaxdjp.pajak.go.id/registrationportal/api/search/getTaxpayerDetail`, body `{"NIKTIN": [<id>, ...]}`:
  - Jawaban: `{"IsSuccessful": true, "Payload": {"Payload": [<item>, ...]}}`. Hanya nomor yang ditemukan yang muncul. Nomor kembar dijawab sekali.
  - Tiap item punya `UniqueIdentificationNumber` yang sama persis dengan nomor yang dikirim, plus `Name`, `TaxpayerStatus` (`ACTIVE`/`INACTIVE`) dan `TaxpayerType`.
  - Kolom `IsValid` bernilai `false` untuk NPWP yang aktif. Kolom ini tidak dipakai.
  - 200 nomor per permintaan dijawab dalam 151 ms. Permintaan 50 dan 100 nomor juga berhasil.
  - Item membawa banyak data pribadi (email, HP, alamat, anggota keluarga, dll.).
- Header yang dibutuhkan: `Content-Type`, `Authorization`, `Request_From`, `X-DGT-CODE`, `Accept`. Halaman `withholding-slips-portal/id-ID/ebupotbpu/create` sudah mengirim permintaan `registrationportal/api/...` dengan header itu saat dimuat.
- Kesesuaian dengan form e-Bupot:
  - NIK terdaftar berstatus INACTIVE: form mengisi nama (Valid), API menemukannya.
  - NPWP 15 digit: form memunculkan popup "belum terdaftar" (Invalid), API tidak menemukannya.
  - Nomor tidak terdaftar: popup di form, tidak ditemukan di API.

## Tujuan

- Validasi memakai `getTaxpayerDetail`, 500 nomor per permintaan (semula 100; lihat "Pengukuran kecepatan").
- Arti hasil sama dengan sekarang: ditemukan = Valid (apa pun status WP-nya), tidak ditemukan = Invalid, gagal memeriksa = Error.
- Kolom baru `status_wp` (ACTIVE/INACTIVE) di tabel, ekspor Excel dan impor ulang.

## Bukan tujuan

- Tidak mengubah NPWP 15 digit menjadi 16 digit. NPWP 15 digit tetap Invalid seperti sekarang.
- Tidak mengubah tombol, alur impor, aturan format, atau tab lain.
- Tidak menghapus cara lama (form e-Bupot).

## Anti-tujuan

- Token, header dan data pribadi selain nomor, nama dan status WP keluar dari halaman ke Python, log atau file.
- Nomor yang gagal diperiksa (sesi habis, error server) tercatat Invalid.
- NIK asli atau data CoreTax nyata masuk ke repo (fixture harus sintetis).

## Pendekatan

1. **`getTaxpayerDetail` batch (dipilih user).** Satu permintaan untuk banyak nomor, nama lengkap, status WP. Data pribadi lain harus dibuang di halaman.
2. `search/taxpayerbytin` satu per satu. Nama disamarkan (`UN****** MA****`), jadi kolom Nama tidak bisa diisi. Ditolak.
3. Tetap memakai form e-Bupot. Lambat, dan itulah yang ingin diperbaiki. Tetap dipakai sebagai cadangan.

## Rancangan

### Modul baru `src/actions/taxpayer_api.py`

Polanya sama dengan `pdf_api.py`: header ditangkap dan dipakai ulang di dalam halaman, token tidak pernah keluar.

- Skrip penangkap header dipasang lewat CDP `Page.addScriptToEvaluateOnNewDocument` sebelum halaman e-Bupot dibuka. Skrip itu menyimpan header permintaan `.../registrationportal/api/...` yang membawa `Authorization` di `window`, bersama penghitung yang bertambah tiap tangkapan. Permintaan ulang buatan aplikasi sendiri tidak ditangkap.
- Skrip lookup (async) menerima daftar nomor, mengirim `{"NIKTIN": ids}` dengan header tangkapan, lalu mengembalikan hanya `{status, found: [{id, name, status_wp}], error}`. `id` diambil dari `UniqueIdentificationNumber`, `name` dari `Name` (di-trim), `status_wp` dari `TaxpayerStatus`. Kolom lain dibuang di halaman.
- Gagal berarti: HTTP bukan 200, `IsSuccessful` bukan `true`, jawaban tidak terbaca, atau `Payload.Payload` bukan array. Hasilnya `status` ≠ 200 atau `error` terisi.

### Alur di `CekNikNpwpAction`

- Konstruktor menerima `use_api: Optional[bool] = None`. `None` berarti ikut config `validation.use_api` (default `true`).
- `execute()` dengan API:
  1. Tiap baris diproses dengan aturan yang sama seperti sekarang: Valid dilewati, format salah → Invalid, tanpa nomor → dilewati. Pemilihan nomornya juga sama: NIK kalau formatnya benar, selain itu NPWP.
  2. Pasang penangkap header, buka halaman e-Bupot, lalu tunggu header tertangkap paling lama 15 detik.
  3. Nomor unik dikirim 500 per permintaan, dengan jeda 0,2 detik antar kelompok. Stop dicek sebelum tiap kelompok.
  4. Hasil per baris:
     - ditemukan → `status` Valid, `nama` terisi, `status_wp` terisi;
     - tidak ditemukan → `status` Invalid, `nama` dan `status_wp` dikosongkan.
  5. Kelompok yang gagal dicoba sekali lagi setelah halaman di-refresh dan header baru tertangkap.
- **Cadangan ke cara lama:** dipakai untuk semua baris yang belum diperiksa, dengan loop form yang ada sekarang, bila:
  - header tidak tertangkap;
  - driver tidak mendukung CDP;
  - sebuah kelompok tetap gagal setelah dicoba ulang.

  Batas 5 error berturut-turut di cara lama tetap berlaku.
- **Stop:** baris yang belum diperiksa tidak diubah. Pesannya "Proses dihentikan oleh user", dan `execute()` mengembalikan `False`, sama seperti sekarang.
- **Pesan akhir** tetap "Selesai: X valid, Y invalid, Z error dari N data".
- **Log:** API hanya mencatat jumlah, tidak mencatat nama.
- Baris yang divalidasi lewat cara lama tidak mendapat `status_wp`. Nilai lamanya dibiarkan.

### GUI dan data

- `build_entry` menambah `"status_wp": ""`.
- `to_export_frame` memakai kolom `nik, npwp, nama, status_wp, status`.
- Tabel tab Cek NIK/NPWP memakai kolom No, NIK, NPWP, Nama, Status WP, Status.
- Ekspor Excel menambah kolom "Status WP" setelah "Nama".
- Impor Excel: baris berstatus VALID tetap mempertahankan `nama`, dan sekarang juga kolom "Status WP" kalau ada.

### Config

- Default `validation.use_api: true` di `src/core/config.py`.
- Entri berkomentar di `config/settings.yaml.example`.

### Pengujian

- Driver palsu (MagicMock) dan data sintetis:
  - pemetaan ditemukan/tidak ditemukan;
  - nomor kembar;
  - pembagian 500 per kelompok;
  - retry lalu cadangan ke cara lama;
  - header tidak tertangkap → cadangan;
  - Stop di antara kelompok;
  - `use_api=False` memakai cara lama;
  - baris Valid dilewati dan format salah tetap Invalid.
- Skrip lookup diuji dengan Node dan XHR palsu, seperti `tests/test_session_keepalive.py`: hanya `id`/`name`/`status_wp` yang dikembalikan, dan kegagalan HTTP/`IsSuccessful` terbaca sebagai gagal.
- Test lama untuk cara form tetap jalan dengan `use_api=False`.
- Uji langsung di CoreTax sebelum rilis: NPWP UNICHELL, nomor palsu, dan NIK uji dari user. NIK uji itu tidak ditulis ke repo.

## Pengukuran kecepatan (2026-12-14, setelah rilis v1.0.20)

Diukur langsung dengan nomor sintetis yang tidak terdaftar, plus dua penanda yang terdaftar (selalu terbaca benar):

| Uji | Hasil |
|---|---|
| Membuka halaman e-Bupot | 4,4 detik, header tertangkap 0,5 detik kemudian |
| 1 permintaan: 100 / 500 / 1.000 / 2.000 / 5.000 nomor | 74 ms / 161 ms / 318 ms / 961 ms / 5,7 detik |
| 10 × 500 nomor berturut-turut tanpa jeda | 1,1 detik, semua 200, tanpa pembatasan |
| 4 × 500 / 8 × 500 paralel | 0,12 / 0,16 detik |

Keputusan user: 500 nomor per kelompok dengan jeda 0,2 detik, berurutan (tidak paralel, agar tidak membanjiri server DJP). Jeda tetap 3 detik setelah membuka halaman hanya dipakai cara lama (form). Perkiraan untuk 5.000 nomor: dari ±62 detik menjadi ±8 detik.

## Nama lengkap lewat `search/nik` (2026-12-14, setelah rilis v1.0.21)

Disetujui user: "ok kerjakan perbaikan nama lengkap lewat search/nik, pastikan berjalan dengan baik".

**Temuan (dicek langsung dengan NIK uji dari user, dibandingkan dengan nama di form e-Bupot):**
- `getTaxpayerDetail` (juga `search/taxpayerbytin` dan `generalinformation/taxpayerbytin`) mengembalikan nama **orang pribadi** yang disensor dengan `*`. Nama badan tidak disensor. v1.0.20 dan v1.0.21 karena itu mengisi nama tersensor untuk NIK.
- `POST registrationportal/api/search/nik`, body `{"nik": <id>}` → `Payload.FirstName` sama persis dengan nama di form e-Bupot, tanpa sensor, ±50 ms. Frontend CoreTax sendiri memakai `FirstName` sebagai nama. Nomor tidak terdaftar → `Payload` kosong.
- `search/nik` hanya menerima satu nomor. Paralel tidak mempercepat: 60 permintaan 3,3 detik berurutan, 3,0 / 2,6 detik dengan 4 / 8 paralel. Jadi permintaan dikirim berurutan.
- `generalinformation/TaxpayerGeneralInfoByTin` ditolak ("Unauthorized").

**Rancangan:**
1. `getTaxpayerDetail` tetap menentukan Valid/Invalid dan `status_wp`, 500 nomor per permintaan.
2. Nomor yang ditemukan dengan nama mengandung `*` diambil nama lengkapnya lewat `search/nik`, berurutan, 25 nomor per panggilan skrip (agar Stop tetap cepat terasa). Hanya `{id, name, error}` yang keluar dari halaman.
3. Kalau `search/nik` gagal, kosong, atau tetap bersensor, nomor itu dicek lewat form e-Bupot (yang menampilkan nama lengkap), dengan `status_wp` dari `getTaxpayerDetail`. Nama bersensor tidak pernah ditulis ke baris.
4. Baris berstatus Valid yang namanya mengandung `*` (hasil v1.0.20/v1.0.21 atau Excel ekspornya) tidak dilewati, tetapi dicek ulang.
5. Log hanya berisi jumlah. Biaya: ±50 ms per orang pribadi yang ditemukan (1.000 NIK terdaftar ±50 detik).

## Diserahkan ke pembangun

- Nama fungsi dan konstanta internal.
- Teks pesan progres selama proses API, asal tetap berbahasa Indonesia.
