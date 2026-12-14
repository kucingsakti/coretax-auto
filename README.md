# CoreTax Auto

Aplikasi desktop Windows untuk mengotomasi pekerjaan rutin di portal pajak CoreTax DJP (`coretaxdjp.pajak.go.id`). Aplikasi membuka Google Chrome sungguhan, login dengan akun yang Anda simpan, lalu mengunduh dokumen dan mengambil data faktur tanpa perlu diklik satu per satu.

Versi saat ini: **1.0.17** (lihat `src/__init__.py`).

## Fitur

Aplikasi punya lima tab.

### Ekstrak Data CoreTax

Pilih tipe pajak (Pajak Keluaran, Pajak Masukan, Retur Pajak Keluaran, Retur Pajak Masukan), atur filter, lalu pilih salah satu aksi.

Ada dua filter, masing-masing dengan kotak centang. Filter yang tidak dicentang berarti "Semua".

- **Masa Pajak** (bulan dan tahun). Bawaan: mati.
- **Tanggal Faktur Pajak**, rentang `Dari`–`Sampai` dengan format `dd-mm-yyyy`. Bawaan: aktif. Jika filter ini aktif tetapi kedua tanggal kosong, proses tidak dimulai.

| Kelompok | Aksi | Hasil |
|---|---|---|
| Download dokumen | Download PDF | PDF faktur di `data/pdf/<tipe_pajak>/<YYYY-MM-DD>/` |
| | Download XLSX (Ekspor Excel) | File ekspor Excel dari CoreTax |
| | Download XML Monitoring | File XML monitoring |
| Ambil data faktur | Ambil Data (XLSX / JSON) | Daftar faktur di `data/xlsx/` atau `data/json/` |
| | Ambil Detail Data (XLSX / JSON) | XLSX dengan sheet `Faktur`, `Barang`, dan `Gagal` jika ada faktur yang gagal diambil. Di JSON, item barang/jasa disimpan di dalam tiap faktur. |

Aksi download punya dua mode: **Otomatis penuh** (aplikasi mengklik sendiri) atau **Manual (pantau klik)** (Anda yang mengklik di browser, aplikasi memantau dan mencatat file yang terunduh).

Download PDF dan Ambil Detail Data memanggil API CoreTax langsung dari halaman yang sedang terbuka dan memproses beberapa faktur sekaligus, jadi jauh lebih cepat daripada mengklik baris satu per satu. Jika API gagal, Download PDF kembali mengklik baris. Nama file PDF berisi tipe, referensi, tanggal, nama lawan transaksi, dan nomor faktur. Referensi dan nama dipotong menjadi 50 karakter agar path tidak melewati batas Windows. Faktur tanpa tanggal masuk folder `tanpa-tanggal`.

### Cek NIK NPWP

Validasi NIK dan NPWP secara massal lewat CoreTax. Data bisa diimpor dari Excel (kolom `NIK` dan `NPWP`) atau ditambah manual. Format nomor diperiksa dulu sebelum dicek ke situs. Hasilnya bisa diekspor ke XLSX. Jeda antar-validasi diacak (lihat `validation.*` di konfigurasi) supaya tidak membanjiri server.

### Cek Import CoreTax

Mencocokkan berkas yang sudah diimpor (`.xlsx` atau `.xml`) dengan data di CoreTax untuk masa pajak tertentu. Ada mode **Rename PDF offline (massal)** yang mengganti nama PDF faktur di sebuah folder berdasarkan berkas masukan tanpa membuka browser.

### XML Parser

Membaca Excel error impor dan XML CoreTax, lalu menampilkan baris yang bermasalah (`LineNo`, `BuyerIDTKU`, `RefDesc`, `Keterangan`). Tabel bisa disalin atau diekspor ke Excel. Tidak butuh browser.

### Settings

- Kelola beberapa akun CoreTax (ID pengguna NIK/NPWP dan kata sandi). Akun yang dipilih dipakai untuk login otomatis.
- **Login otomatis**: mencentang "Saya bukan robot" lalu menekan "Masuk" setelah terverifikasi.
- **Impersonate otomatis** (bawaan: aktif): setelah login, berpindah ke akun kedua di menu profil kanan atas, yaitu perusahaan yang diwakili akun login. Aplikasi menunggu login manual sampai 3 menit. Jika perpindahan gagal, aplikasi hanya mencatat peringatan di log.
- **Versi Chrome**: kosongkan agar mengikuti Chrome yang terpasang.

Tombol **Cek Pembaruan** di header memeriksa dan memasang versi baru, lalu memulai ulang aplikasi.

## Kebutuhan sistem

- Windows 10 atau 11
- Python 3.11 atau 3.12, dengan opsi "Add Python to PATH" dicentang saat instalasi
- Google Chrome
- Koneksi internet. Saat pertama dijalankan, ChromeDriver diunduh sekali per versi mayor Chrome lalu disimpan di `%APPDATA%\undetected_chromedriver`.

## Instalasi

```bat
setup.bat
```

`setup.bat` membuat virtual environment `venv\`, memasang dependensi dari `requirements.txt`, membuat folder `data\` dan `logs\`, lalu menyalin `config\settings.yaml.example` menjadi `config\settings.yaml` jika belum ada.

> `setup.bat` **menghapus `venv\` yang sudah ada** lalu membuatnya ulang. `config\settings.yaml` tidak disentuh.

## Menjalankan

```bat
run.bat
```

Atau langsung: `venv\Scripts\python main.py`.

Alur kerja di tab Ekstrak Data CoreTax:

1. Isi akun di tab **Settings**, klik **Simpan & Aktifkan**.
2. Klik **Buka Browser**. Chrome terbuka dan login otomatis dengan akun aktif.
3. Setelah halaman utama CoreTax terbuka dan akun perwakilan aktif, pilih tipe pajak, atur filter Masa Pajak/Tanggal Faktur, lalu pilih aksi.
4. Klik **Mulai Proses**. Proses bisa dihentikan kapan saja dengan **Hentikan Proses**.

## Konfigurasi

Konfigurasi ada di `config/settings.yaml`. Nilai bawaan dari kode digabung dengan isi file ini, jadi Anda cukup menulis bagian yang ingin diubah. Jika file tidak ada, aplikasi memakai `settings.yaml.example`.

> `settings.yaml` menyimpan kata sandi CoreTax dan kunci R2 dalam teks biasa. File ini sudah di-`.gitignore`. Jangan dibagikan.
>
> Tombol simpan di tab Settings menulis **seluruh** konfigurasi (termasuk nilai bawaan) kembali ke `settings.yaml`.

Kunci yang paling sering diubah:

| Kunci | Fungsi |
|---|---|
| `coretax.accounts` | Daftar akun: `name`, `username`, `password`. Isi lewat tab Settings. |
| `coretax.selected_account` | Nama akun yang dipakai untuk login. |
| `coretax.auto_submit_login` | `true` untuk menekan "Masuk" otomatis. |
| `coretax.auto_impersonate` | `true` (bawaan) untuk berpindah ke akun perwakilan setelah login. |
| `browser.version_main` | Versi mayor Chrome. `null` = deteksi otomatis. |
| `browser.headless` | `true` untuk menjalankan Chrome tanpa jendela. |
| `browser.download_path` | Folder unduhan, bawaan `./data`. |
| `proxy.manual` | Proxy tetap, format `ip:port` atau `ip:port:user:pass`. Kosong = ambil dari `proxy.url`. |
| `validation.*` | Jeda dan batas waktu acak untuk Cek NIK NPWP. |
| `export.*` | Indentasi JSON, nama sheet XLSX, format tanggal. |
| `update.mode`, `update.r2.*`, `update.path` | Sumber pembaruan (lihat di bawah). |
| `urls.*` | Alamat halaman dan API CoreTax. Ubah hanya jika CoreTax memindahkan URL-nya. |

Blok `credentials:` di file contoh tidak dipakai. Akun disimpan di `coretax.accounts`.

Proxy hanya dipakai jika kotak **Gunakan proxy** di bagian bawah tab dicentang. Bawaannya tidak dicentang.

## Lokasi berkas

| Folder | Isi |
|---|---|
| `data/json/`, `data/xlsx/`, `data/pdf/` | Hasil ekstraksi dan unduhan |
| `logs/` | Log aplikasi. Lampirkan saat melaporkan masalah. |
| `config/` | `settings.yaml`, contoh konfigurasi, salinan `latest.json` |

Saat dijalankan sebagai `.exe` (PyInstaller), semua path dihitung dari folder executable, bukan dari folder kerja.

## Pembaruan

Pembaruan dicek dari `latest.json` dengan urutan:

1. `update.r2.public_custom_domain` (HTTP biasa, tanpa autentikasi)
2. Bucket R2 dengan kredensial `update.r2.endpoint_url`, `access_key`, `secret_key`, `bucket_name`
3. Folder jaringan `update.path`

Versi dibandingkan dengan `src/__init__.py`. Jika ada versi baru, aplikasi mengunduhnya, menjalankan skrip batch yang mengganti file, lalu memulai ulang.

## Pemecahan masalah

**Chrome tidak terbuka atau ChromeDriver tidak cocok.** Kosongkan "Versi Chrome" di Settings (atau set `browser.version_main: null`) supaya versi mengikuti Chrome yang terpasang. Jika masih gagal, hapus isi `%APPDATA%\undetected_chromedriver` agar ChromeDriver diunduh ulang.

**Login tidak berjalan.** Pastikan akun yang benar dipilih dan sudah disimpan. Jika verifikasi "Saya bukan robot" tidak muncul, aplikasi memuat ulang halaman login. Jika tetap macet, matikan Login otomatis lalu login manual di jendela Chrome.

**Data yang diambil kosong atau terlalu sedikit.** Periksa filter. Masa Pajak yang tidak cocok dengan rentang Tanggal Faktur menghasilkan daftar kosong, dan aplikasi menampilkan peringatan untuk kasus itu. Pastikan juga akun perwakilan yang benar sudah aktif di menu profil.

**Koneksi lambat atau ditolak.** Jika **Gunakan proxy** dicentang, coba matikan, atau isi `proxy.manual` dengan proxy yang Anda percaya. Daftar proxy otomatis berasal dari sumber publik dan sering tidak stabil.

**Muncul peringatan `settings.yaml` gagal dibaca.** Biasanya karena YAML tidak valid, misalnya kata sandi yang diawali `@` tanpa tanda kutip. Selama file tidak terbaca, aplikasi berjalan dengan nilai bawaan dan menolak menyimpan agar akun dan kunci R2 Anda tidak tertimpa. Beri tanda kutip pada nilai tersebut (`password: "@rahasia"`) atau kembalikan dari cadangan `settings.yaml.bak-*`, lalu buka ulang aplikasi.

## Pengembangan

### Tes

```bat
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest
```

Tes di `tests/` berjalan tanpa jaringan dan tanpa login CoreTax (ChromeDriver di-mock). Setiap tes dibatasi 60 detik (`CORETAX_TEST_TIMEOUT`). Perilaku terhadap situs CoreTax yang sebenarnya tetap harus dicek manual lewat GUI.

### Struktur

```
main.py                  titik masuk -> src/gui/app.py:run_app()
src/
  gui/                   CustomTkinter: app.py (semua tab), widgets.py, notifications/
  actions/               satu kelas per otomasi, turunan BaseAction
  core/                  browser_controller, config, updater, chrome_version,
                         chromedriver_cache, proxy_manager
  models/enums.py        TaxType, ActionType, AppState
  utils/                 logger, data_handler, excel_io, xml_parser, download_watch, ...
  upload_to_r2.py        skrip rilis
tests/                   pytest
config/                  settings.yaml.example, latest.json
docs/                    audit bug, spesifikasi dan rencana kerja (docs/superpowers/)
```

Hal penting saat mengubah kode:

- Pekerjaan panjang berjalan di thread terpisah. Pembaruan UI dari thread tersebut wajib lewat `self.after(0, ...)`.
- Setiap action harus memeriksa `is_stop_requested()` di dalam loop agar tombol Hentikan berfungsi.
- Browser diluncurkan dengan undetected-chromedriver, jadi network capture (Selenium Wire) biasanya **tidak** tersedia. Untuk memanggil API CoreTax, `pdf_api.py` dan `detail_api.py` memasang hook `XMLHttpRequest` di halaman, lalu memutar ulang request dengan header request CoreTax terakhir. Token tidak pernah dibawa ke Python. Action lain mengambil data dari DOM PrimeNG.
- Filter daftar faktur (Masa Pajak, Tahun, Tanggal Faktur) ada di `src/actions/invoice_filters.py`. Navigasi dan paging daftar faktur ada di `InvoiceListMixin` (`src/actions/invoice_list.py`).

Menambah aksi baru di tab Ekstrak Data CoreTax:

1. Buat subclass `BaseAction` di `src/actions/` yang mengimplementasikan `execute() -> bool`.
2. Tambahkan nilai di `ActionType` (`src/models/enums.py`).
3. Tambahkan cabang di `CoreTaxAutoGUI.create_action()`.
4. Daftarkan di `DOWNLOAD_ACTIONS` atau `DATA_ACTIONS` beserta labelnya di `ACTION_LABELS` (`src/gui/widgets.py`).

### Rilis

1. Naikkan `__version__` di `src/__init__.py`.
2. Unggah ke Cloudflare R2:

   ```bat
   venv\Scripts\python src\upload_to_r2.py <folder-atau-file> --version 1.0.18 --notes "Ringkasan perubahan"
   ```

   Jika yang diberikan folder, skrip membuat zip tanpa `venv`, `data`, `logs`, `tests`, `config/settings.yaml` dan cadangannya. Pakai `--dry-run` untuk melihat apa yang akan diunggah, `--generate-only` untuk hanya membuat zip tanpa mengunggah, dan `--write-local-manifest` untuk memperbarui `config/latest.json`.

### Dokumentasi lama

Isi `src/docs/` masih menyebut Playwright dan network capture sebagai jalur utama. Aplikasi sekarang hanya memakai Selenium dan undetected-chromedriver. Jika dokumen tersebut bertentangan dengan kode, ikuti kode.
