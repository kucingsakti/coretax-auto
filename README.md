# CoreTax Auto

Aplikasi desktop Windows untuk mengotomasi pekerjaan rutin di portal CoreTax DJP (`coretaxdjp.pajak.go.id`): mengunduh PDF faktur, mengambil daftar dan detail faktur ke Excel atau JSON, memvalidasi NIK/NPWP secara massal, dan memeriksa hasil impor.

CoreTax Auto menjalankan Google Chrome sungguhan di komputer Anda. Aplikasi login dengan akun yang Anda simpan, lalu mengerjakan langkah-langkah yang biasanya dilakukan dengan mengklik satu per satu.

| | |
|---|---|
| Versi | 1.0.17 (`src/__init__.py`) |
| Platform | Windows 10 / 11 |
| Runtime | Python 3.11 atau 3.12, Google Chrome |
| Antarmuka | CustomTkinter |
| Otomasi browser | Selenium dengan undetected-chromedriver |

> **Penafian.** CoreTax Auto bukan aplikasi resmi Direktorat Jenderal Pajak dan tidak berafiliasi dengan DJP. Aplikasi ini bekerja dengan antarmuka CoreTax yang sewaktu-waktu bisa berubah. Periksa kembali hasilnya sebelum dipakai untuk pelaporan.

## Daftar isi

- [Fitur](#fitur)
- [Kebutuhan sistem](#kebutuhan-sistem)
- [Instalasi](#instalasi)
- [Mulai cepat](#mulai-cepat)
- [Panduan penggunaan](#panduan-penggunaan)
- [Konfigurasi](#konfigurasi)
- [Lokasi data dan log](#lokasi-data-dan-log)
- [Keamanan data](#keamanan-data)
- [Pembaruan aplikasi](#pembaruan-aplikasi)
- [Pemecahan masalah](#pemecahan-masalah)
- [Pengembangan](#pengembangan)

## Fitur

| Tab | Kegunaan | Butuh browser |
|---|---|---|
| Ekstrak Data CoreTax | Download PDF, XLSX dan XML Monitoring. Ambil daftar faktur dan detailnya ke XLSX atau JSON. | Ya |
| Cek NIK NPWP | Validasi NIK dan NPWP secara massal dari Excel atau input manual. | Ya |
| Cek Import CoreTax | Mencocokkan berkas impor (`.xlsx` / `.xml`) dengan data di CoreTax. Mengganti nama PDF faktur secara massal. | Ya, kecuali mode offline |
| XML Parser | Menampilkan baris yang gagal diimpor dari Excel error dan XML CoreTax. | Tidak |
| Settings | Akun CoreTax, login dan impersonate otomatis, versi Chrome. | Tidak |

Semua jenis faktur didukung: Pajak Keluaran, Pajak Masukan, Retur Pajak Keluaran dan Retur Pajak Masukan.

## Kebutuhan sistem

- Windows 10 atau 11.
- Python 3.11 atau 3.12. Centang **Add Python to PATH** saat memasang Python.
- Google Chrome versi terbaru yang terpasang di komputer.
- Koneksi internet. Saat pertama kali dijalankan, ChromeDriver diunduh satu kali untuk versi mayor Chrome Anda dan disimpan di `%APPDATA%\undetected_chromedriver`.
- Akun CoreTax yang valid.

Jalankan `check_system.bat` untuk memeriksa Python, pip, Chrome dan koneksi internet sekaligus.

## Instalasi

1. Salin atau ekstrak folder aplikasi ke lokasi yang Anda inginkan, misalnya `C:\CoreTaxAuto`.
2. Jalankan `setup.bat`.

`setup.bat` membuat virtual environment di `venv\`, memasang dependensi dari `requirements.txt`, membuat folder `data\` dan `logs\`, lalu menyalin `config\settings.yaml.example` menjadi `config\settings.yaml` jika file itu belum ada.

> `setup.bat` menghapus `venv\` yang sudah ada lalu membuatnya ulang. `config\settings.yaml` dan folder `data\` tidak disentuh.

## Mulai cepat

1. Jalankan `run.bat` (atau `venv\Scripts\python main.py`).
2. Buka tab **Settings**, isi ID pengguna dan kata sandi CoreTax, lalu klik **Simpan & Aktifkan**.
3. Kembali ke tab **Ekstrak Data CoreTax** dan klik **Buka Browser**. Chrome terbuka, login dengan akun aktif, lalu berpindah ke akun perwakilan.
4. Pilih tipe pajak, atur filter, dan pilih aksi.
5. Klik **Mulai Proses**. Hasilnya tersimpan di folder `data\`.

Proses yang sedang berjalan bisa dihentikan kapan saja dengan **Hentikan Proses**.

## Panduan penggunaan

### Ekstrak Data CoreTax

**Filter.** Setiap filter punya kotak centang. Filter yang tidak dicentang berarti semua data.

| Filter | Isi | Bawaan |
|---|---|---|
| Masa Pajak | Bulan dan tahun | Tidak aktif |
| Tanggal Faktur Pajak | Rentang `Dari` dan `Sampai`, format `dd-mm-yyyy` | Aktif |

Jika filter Tanggal Faktur aktif tetapi kedua tanggalnya kosong, proses tidak dimulai. Jika Masa Pajak tidak beririsan dengan rentang tanggal, aplikasi menampilkan peringatan karena hasilnya akan kosong.

**Aksi.**

| Aksi | Hasil |
|---|---|
| Download PDF | PDF faktur di `data\pdf\<tipe_pajak>\<YYYY-MM-DD>\` |
| Download XLSX (Ekspor Excel) | File ekspor Excel dari CoreTax |
| Download XML Monitoring | File XML monitoring |
| Ambil Data (XLSX / JSON) | Daftar faktur di `data\xlsx\` atau `data\json\` |
| Ambil Detail Data (XLSX / JSON) | XLSX dengan sheet `Faktur` dan `Barang`, ditambah sheet `Gagal` jika ada faktur yang tidak berhasil diambil. Pada JSON, item barang/jasa disimpan di dalam setiap faktur. |

**Mode download.** Aksi download bisa dijalankan dalam mode **Otomatis penuh**, atau **Manual (pantau klik)**: Anda mengklik tombol download di browser, aplikasi memantau dan mencatat file yang masuk.

**Kecepatan.** Download PDF dan Ambil Detail Data memanggil API CoreTax dari halaman yang sedang terbuka dan memproses beberapa faktur secara paralel. Jika jalur API gagal, Download PDF beralih ke cara mengklik baris satu per satu.

**Nama file PDF** berisi jenis faktur, referensi, tanggal faktur, nama lawan transaksi dan nomor faktur. Referensi dan nama dipotong menjadi 50 karakter agar path tidak melewati batas panjang path Windows. Faktur tanpa tanggal disimpan di folder `tanpa-tanggal`.

### Cek NIK NPWP

1. Klik **Impor dari Excel** dengan berkas yang memiliki kolom `NIK` dan `NPWP`, atau isi NIK (16 digit) dan NPWP (15 digit) lalu klik **Tambah**.
2. Klik **Buka Browser**, lalu **Mulai Validasi**.
3. Setelah selesai, klik **Ekspor XLSX** untuk menyimpan hasilnya.

Format nomor diperiksa sebelum dikirim ke CoreTax. Aplikasi memberi jeda acak antar-validasi (diatur di `validation.*`) agar tidak membebani server CoreTax.

### Cek Import CoreTax

Pilih tipe pajak, masa pajak, mode, dan berkas masukan (`.xlsx` atau `.xml`), lalu klik **Mulai Proses**. Hasil pengecekan tampil di tabel dan bisa disalin atau diekspor ke Excel.

Mode **Rename PDF offline (massal)** tidak membuka browser. Pilih folder berisi PDF faktur, dan aplikasi mengganti nama setiap file berdasarkan nomor faktur yang cocok di berkas masukan.

### XML Parser

Pilih **Excel Error** dan **XML CoreTax**, lalu klik **Proses XML**. Tabel hasil menampilkan `LineNo`, `BuyerIDTKU`, `RefDesc` dan `Keterangan` untuk setiap baris yang gagal, dan bisa disalin atau diekspor ke Excel.

### Settings

- **Akun.** Simpan beberapa akun CoreTax (contoh nama: `PT ABC`). Akun yang dipilih saat menekan **Simpan & Aktifkan** dipakai untuk semua proses.
- **Login otomatis.** Aplikasi mencentang "Saya bukan robot" lalu menekan **Masuk** setelah verifikasi berhasil. Jika verifikasi tidak muncul, halaman login dimuat ulang.
- **Impersonate otomatis** (aktif secara bawaan). Setelah login, aplikasi memilih akun kedua di menu profil kanan atas, yaitu perusahaan yang diwakili akun login. Aplikasi menunggu login manual hingga 3 menit. Jika perpindahan gagal, aplikasi hanya mencatat peringatan di log dan proses tetap bisa dilanjutkan.
- **Versi Chrome.** Biarkan kosong agar mengikuti Chrome yang terpasang.

## Konfigurasi

Konfigurasi disimpan di `config\settings.yaml`. Aplikasi menggabungkan nilai bawaan dari kode dengan isi file ini, sehingga Anda cukup menulis bagian yang ingin diubah. Jika file tidak ada, aplikasi memakai `settings.yaml.example`.

Tombol simpan di tab Settings menulis seluruh konfigurasi, termasuk nilai bawaan, kembali ke `settings.yaml`.

| Kunci | Fungsi |
|---|---|
| `coretax.accounts` | Daftar akun (`name`, `username`, `password`). Sebaiknya diisi lewat tab Settings. |
| `coretax.selected_account` | Nama akun yang aktif. |
| `coretax.auto_submit_login` | `true` untuk menekan **Masuk** secara otomatis. |
| `coretax.auto_impersonate` | `true` (bawaan) untuk berpindah ke akun perwakilan setelah login. |
| `browser.version_main` | Versi mayor Chrome. `null` berarti mengikuti Chrome yang terpasang. |
| `browser.headless` | `true` untuk menjalankan Chrome tanpa jendela. |
| `browser.download_path` | Folder unduhan. Bawaan: `./data`. |
| `proxy.manual` | Proxy tetap, format `ip:port` atau `ip:port:user:pass`. Jika kosong, proxy diambil dari daftar di `proxy.url`. |
| `validation.*` | Jeda dan batas waktu acak untuk Cek NIK NPWP. |
| `export.*` | Indentasi JSON, nama sheet XLSX dan format tanggal. |
| `update.mode`, `update.r2.*`, `update.path` | Sumber pembaruan. Lihat [Pembaruan aplikasi](#pembaruan-aplikasi). |
| `urls.*` | Alamat halaman dan API CoreTax. Ubah hanya jika CoreTax memindahkan alamatnya. |

Proxy hanya dipakai jika kotak **Gunakan proxy** di bagian bawah tab dicentang. Secara bawaan kotak ini tidak dicentang.

Blok `credentials:` di file contoh tidak dipakai. Akun disimpan di `coretax.accounts`.

## Lokasi data dan log

| Lokasi | Isi |
|---|---|
| `data\pdf\` | PDF faktur, dikelompokkan per tipe pajak dan tanggal faktur |
| `data\xlsx\`, `data\json\` | Hasil Ambil Data dan Ambil Detail Data |
| `logs\` | Log aplikasi. Lampirkan log terbaru saat melaporkan masalah. |
| `config\` | `settings.yaml`, contoh konfigurasi dan salinan manifest `latest.json` |

Jika aplikasi dijalankan sebagai `.exe` hasil PyInstaller, semua lokasi di atas dihitung dari folder tempat `.exe` berada.

## Keamanan data

- `config\settings.yaml` menyimpan kata sandi CoreTax dan kunci R2 sebagai teks biasa. Batasi akses ke folder aplikasi, dan jangan kirim file ini lewat email atau chat. File ini sudah dikecualikan dari git.
- Saat memanggil API CoreTax, token login tetap berada di dalam halaman browser dan tidak disalin ke kode Python maupun ke log.
- Folder `data\` dan `logs\` dapat berisi NIK, NPWP, nama wajib pajak dan nilai transaksi. Perlakukan isinya sebagai data rahasia.
- Daftar proxy otomatis (`proxy.url`) berasal dari sumber publik. Jika memakai proxy, gunakan `proxy.manual` dengan proxy yang Anda kelola sendiri.

## Pembaruan aplikasi

Klik **Cek Pembaruan** di header. Aplikasi membaca manifest `latest.json` dari sumber berikut, sesuai urutan:

1. `update.r2.public_custom_domain`, tanpa autentikasi.
2. Bucket Cloudflare R2 dengan `update.r2.endpoint_url`, `access_key`, `secret_key` dan `bucket_name`.
3. Folder jaringan di `update.path`.

Jika versi di manifest lebih baru dari `src/__init__.py`, aplikasi mengunduh paketnya, menutup diri, mengganti file, lalu membuka kembali. Folder `data\`, `logs\`, `venv\` dan file `settings.yaml` tidak ditimpa saat pembaruan.

## Pemecahan masalah

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| Chrome tidak terbuka, atau muncul error versi ChromeDriver | Versi Chrome yang diatur tidak sama dengan yang terpasang | Kosongkan **Versi Chrome** di Settings (`browser.version_main: null`). Jika masih gagal, hapus isi `%APPDATA%\undetected_chromedriver` agar ChromeDriver diunduh ulang. |
| Login berhenti di halaman masuk | Akun belum disimpan, atau verifikasi "Saya bukan robot" tidak selesai | Pastikan akun sudah dipilih lalu **Simpan & Aktifkan**. Jika tetap macet, matikan **Login otomatis** dan login manual di jendela Chrome. |
| Hasil kosong atau lebih sedikit dari perkiraan | Kombinasi filter tidak cocok, atau akun perwakilan belum aktif | Periksa Masa Pajak dan rentang Tanggal Faktur. Pastikan perusahaan yang benar aktif di menu profil CoreTax. |
| Koneksi lambat atau ditolak | Proxy publik tidak stabil | Matikan **Gunakan proxy**, atau isi `proxy.manual`. |
| Peringatan `settings.yaml` gagal dibaca | YAML tidak valid, misalnya kata sandi diawali `@` tanpa tanda kutip | Beri tanda kutip pada nilainya (`password: "@rahasia"`) atau pulihkan dari `settings.yaml.bak-*`, lalu buka ulang aplikasi. Selama file tidak terbaca, aplikasi menolak menyimpan pengaturan agar akun Anda tidak tertimpa. |

Jika masalah berlanjut, sertakan file log terbaru dari `logs\` dan langkah yang Anda lakukan saat melapor.

## Pengembangan

### Menyiapkan lingkungan

```bat
setup.bat
venv\Scripts\python -m pip install -r requirements-dev.txt
```

### Menjalankan tes

```bat
venv\Scripts\python -m pytest
venv\Scripts\python -m pytest tests\test_config.py -v
```

Tes di `tests\` tidak memakai jaringan maupun login CoreTax. Unduhan ChromeDriver di-mock, dan setiap tes dihentikan paksa setelah 60 detik (atur dengan `CORETAX_TEST_TIMEOUT`). Perilaku terhadap situs CoreTax yang sebenarnya tetap perlu diuji manual melalui GUI.

### Struktur proyek

```
main.py                 Titik masuk, memanggil src/gui/app.py:run_app()
src/
  gui/                  Antarmuka CustomTkinter: app.py, widgets.py, notifications/
  actions/              Satu kelas per otomasi, turunan BaseAction
  core/                 browser_controller, config, updater, chrome_version,
                        chromedriver_cache, proxy_manager
  models/enums.py       TaxType, ActionType, AppState
  utils/                logger, data_handler, excel_io, xml_parser, download_watch
  upload_to_r2.py       Skrip rilis ke Cloudflare R2
tests/                  Tes pytest
config/                 settings.yaml.example, latest.json
docs/                   Audit bug, spesifikasi dan rencana kerja
```

### Konvensi kode

- Pekerjaan panjang berjalan di thread terpisah. Pembaruan UI dari thread tersebut harus lewat `self.after(0, ...)`.
- Setiap action memeriksa `is_stop_requested()` di dalam loop agar tombol Hentikan bekerja.
- undetected-chromedriver biasanya menang saat peluncuran, sehingga network capture Selenium Wire tidak tersedia. Untuk memanggil API CoreTax, `pdf_api.py` dan `detail_api.py` memasang hook `XMLHttpRequest` di halaman dan memutar ulang request dengan header dari request CoreTax terakhir. Action lain membaca tabel PrimeNG dari DOM.
- Filter daftar faktur ada di `src/actions/invoice_filters.py`. Navigasi menu dan paging daftar faktur ada di `InvoiceListMixin` (`src/actions/invoice_list.py`).
- Teks antarmuka dan pesan log ditulis dalam Bahasa Indonesia.

### Menambah aksi di tab Ekstrak Data CoreTax

1. Buat subclass `BaseAction` di `src\actions\` yang mengimplementasikan `execute() -> bool`.
2. Tambahkan nilai baru di `ActionType` (`src\models\enums.py`).
3. Tambahkan cabang di `CoreTaxAutoGUI.create_action()`.
4. Daftarkan aksi di `DOWNLOAD_ACTIONS` atau `DATA_ACTIONS`, lalu beri label di `ACTION_LABELS` (`src\gui\widgets.py`).
5. Tambahkan tes di `tests\`.

### Merilis versi baru

1. Naikkan `__version__` di `src\__init__.py`.
2. Pastikan semua tes lulus.
3. Unggah paket dan manifest ke Cloudflare R2:

   ```bat
   venv\Scripts\python src\upload_to_r2.py <folder-atau-file> --version 1.0.18 --notes "Ringkasan perubahan"
   ```

| Opsi | Fungsi |
|---|---|
| `--dry-run` | Menampilkan rencana unggahan tanpa mengirim apa pun |
| `--generate-only` | Hanya membuat zip, tanpa mengunggah |
| `--write-local-manifest` | Memperbarui `config\latest.json` dengan manifest baru |
| `--zip-exclude <nama>` | Menambah file atau folder yang dikecualikan dari zip (bisa diulang) |

Jika yang diberikan adalah folder, skrip membuat zip tanpa `venv`, `data`, `logs`, `tests`, `config/settings.yaml` dan cadangannya.

### Dokumentasi lama

Dokumen di `src\docs\` masih menyebut Playwright dan network capture sebagai jalur utama. Aplikasi sekarang hanya memakai Selenium dan undetected-chromedriver. Jika isi dokumen tersebut bertentangan dengan kode, ikuti kode.
