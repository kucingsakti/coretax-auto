# Temuan Bug — CoreTax Auto v1.0.16

Tanggal audit: 2026-10-12. Cakupan: seluruh `src/`, `main.py`, file `.bat`, `requirements.txt`, `config/settings.yaml.example`.

Metode: static review per area. Setiap temuan dicek ulang di kode. Temuan yang ditandai ✅ juga sudah dibuktikan lewat log, repro script, atau source library di venv.

Sudah diperbaiki sebelum audit ini (belum di-commit): rekursi tak hingga `execute()` ↔ `execute_with_network_capture()` di `src/actions/get_data.py`.

Severity: **K** = kritis, **T** = tinggi, **S** = sedang, **R** = rendah.

---

## 1. Keamanan & rilis

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| SEC-1 | K | `src/upload_to_r2.py:31,168-212` | Zip rilis hanya mengecualikan `venv` dan `dist`. Akibatnya `config/settings.yaml` (password CoreTax dan key R2), `logs/`, `data/` (PDF/XLSX pajak), `.git`, dan `__pycache__` ikut di-upload ke URL publik. ✅ |
| SEC-2 | T | `src/core/updater.py:298-320` | Script update meng-extract zip langsung ke folder instalasi (`Expand-Archive -Force`). Jika zip berisi `config/settings.yaml` atau `data/` (lihat SEC-1), milik user tertimpa. Tidak ada pengecekan path traversal di zip dan tidak ada hash integritas. |

> **Tindakan segera (di luar kode):** cek isi zip yang sudah pernah di-publish ke R2. Jika berisi `config/settings.yaml`, ganti password akun CoreTax dan rotate access key R2.

## 2. Browser (launch, opsi, proxy)

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| BRW-1 | K | `src/gui/app.py:1736-1741` → `browser_controller.py:192-198,242-248` | `save_settings` menyimpan `browser.version_main` sebagai string `'144'`. `undetected_chromedriver` lalu crash di `version_main <= 114` (TypeError). Di build exe, browser tidak bisa diluncurkan sama sekali setelah user menekan Save. ✅ |
| BRW-2 | T | `browser_controller.py:68-88,120-157` | Opsi Selenium (`excludeSwitches`, `useAutomationExtension`) ditolak chromedriver dalam mode uc, sehingga launch cara 1 (uc) dan 2 (Selenium Wire) selalu gagal. Hanya "minimal launch" yang jalan, dan cara ini mengabaikan headless, user-agent, folder download, dan proxy. Network capture tidak pernah aktif, dan setiap launch meninggalkan 1 Chrome yatim. ✅ (log 2026-03-13) |
| BRW-3 | S | `config.py:97`, `settings.yaml.example:16` | `version_main` default di-pin ke 144. Chrome auto-update ke versi lain → launch gagal. Versi yang terdeteksi oleh `_get_chrome_version()` hanya di-log. |
| BRW-4 | S | `browser_controller.py:69,160-174`, `proxy_manager.py:76-79` | "Gunakan Proxy" (default ON) tetap memblokir launch ±100 detik untuk mengetes proxy, padahal proxy tidak dipakai oleh jalur launch yang berhasil. URL tes untuk proxy `ip:port:user:pass` juga salah format. |
| BRW-5 | R | `browser_controller.py:782-792,509-513` | `close()` tidak meng-set `driver = None`. Probe versi Chrome lewat `reg`/`powershell` tanpa `CREATE_NO_WINDOW` sehingga jendela console berkedip di exe. |

## 3. Integritas data Excel / identitas

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| DATA-1 | T | `src/utils/data_handler.py:200` | `merge_xlsx_files` memakai `pd.read_excel` tanpa `dtype=str`. NPWP kehilangan nol di depan, dan Nomor Faktur 17 digit menjadi float (`…678.0`, presisi hilang). ✅ |
| DATA-2 | T | `cek_import_coretax.py:133-149`, `app.py:1238` | Kolom Referensi numerik yang punya sel kosong dibaca sebagai float, jadi `"12345.0"` ≠ `"12345"`. Akibatnya semua baris "Not Found". |
| DATA-3 | T | `offline_bulk_rename_pdf.py:342-348` | Pencocokan substring (`key in x or x in key`) bisa me-rename PDF yang tidak terkait dengan data faktur lain. Segmen kosong `""` cocok dengan semua key. ✅ |
| DATA-4 | S | `offline_bulk_rename_pdf.py:135-138,192-206,220` | Nomor faktur float menjadi `…0920` (`"…092.0"` → `.replace(".","")`). Sel tanggal menghasilkan nama file `2025-01-15 00_00_00`. |
| DATA-5 | R | `offline_bulk_rename_pdf.py:466-471` | Suffix nama file yang bentrok menumpuk (`x_1_2_3.pdf`), dan nama yang dilaporkan bukan nama file sebenarnya. |
| DATA-6 | R | `data_handler.py:213-217,239` | Trim whitespace tidak jalan di pandas 3 (`StringDtype` ≠ `object`). File merged `{prefix}_{tanggal}_merged.xlsx` tertimpa jika dijalankan dua kali di hari yang sama. |

## 4. Validasi NIK/NPWP

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| NIK-1 | T | `cek_nik_npwp.py:538,164,1278` | Penantian field Nama menunggu nilai yang berbeda dari nama baris sebelumnya. Jika baris berikutnya punya nama yang sama, hasilnya timeout dan baris ditandai Invalid. ✅ |
| NIK-2 | T | `app.py:2010-2017` | Entri yang ditambah manual dengan format benar langsung berstatus "Valid", sehingga dilewati validasi online. Export juga gagal (`KeyError 'nama'`) jika semua baris manual. ✅ |
| NIK-3 | S | `cek_nik_npwp.py:552-557` | "Stability check" mereset timer setiap kali dipanggil. Dengan `poll_frequency` < 0,3 detik, semua NIK timeout. |
| NIK-4 | S | `cek_nik_npwp.py:827-849`, `browser_controller.py:96` | `implicitly_wait(10)` mengalahkan wait eksplisit yang pendek (`popup_check_timeout` 3 detik menjadi ±10 detik per baris). |
| NIK-5 | S | `cek_nik_npwp.py:165-172,1254-1387` | Error sementara (session habis, field tidak ditemukan, exception) dicatat sebagai "Invalid" dan nama dihapus, sehingga tidak bisa dibedakan dari NIK yang memang tidak terdaftar. |
| NIK-6 | S | `cek_nik_npwp.py:1567-1575,1621-1629`, `app.py:1902-1922` | Pembersihan NIK/NPWP mem-pad nol dan memotong digit yang kelebihan. NIK salah ketik bisa menjadi NIK orang lain, dan cabang "format invalid" saat import tidak pernah tercapai. |

## 5. GUI & threading

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| GUI-1 | T | `app.py:780-781,1979-1980,2714,2723,2781-2789` | Lambda `self.after(0, lambda: …e…)` dibuat di dalam `except … as e`. Saat lambda dijalankan, `e` sudah dihapus → `NameError`, sehingga pesan error tidak pernah tampil. ✅ |
| GUI-2 | T | `app.py:2457-2545,1328,1403,2262` | State proses (`process_running`, `current_action`) dipakai bersama oleh semua tab. Akibatnya Start di satu tab bisa menghentikan proses di tab lain, `set_stop_flag` dipanggil pada action offline yang tidak punya method itu (AttributeError), dan dua action bisa menjalankan driver yang sama bersamaan. ✅ |
| GUI-3 | S | `app.py` (lihat B6 di laporan): 1348-1389, 1420-1459, 2285-2326, 2370-2388, 2503-2530, 2631 | Widget Tk diubah langsung dari worker thread → `TclError` sporadis. |
| GUI-4 | S | `app.py:2419-2422` | Tombol launch di tab Cek Import tidak di-disable saat launch sedang berjalan, sehingga bisa muncul 2 Chrome dan satu menjadi yatim. |
| GUI-5 | S | `app.py:590-593,2279` | List NIK diubah (Clear/Tambah/Import) saat validasi masih berjalan → proses berhenti lebih awal atau progress salah. |
| GUI-6 | S | `app.py:1703-1707,1769-1772` | Settings disimpan ke path relatif CWD, padahal dibaca dari folder exe. Akun baru hilang, atau `FileNotFoundError` jika app dijalankan dari folder lain. |
| GUI-7 | R | `app.py:2493-2545`, `get_detail_data.py:81-105`, `cek_nik_npwp.py:1196-1387`, `app.py:2803-2808` | Stop tidak efektif di beberapa tempat: Stop sebelum `current_action` ter-set, loop detail data, retry NIK, dan `on_closing` tidak mengirim stop. Thread parse XML juga non-daemon. |
| GUI-8 | R | `app.py:1286-1297` vs `2424-2455` | `_update_ui_after_browser_change` didefinisikan dua kali. Versi yang aktif tidak memperhitungkan mode offline. |
| GUI-9 | R | `app.py:1868-1875,1520,1735,2654,2737` | Header Excel numerik menyebabkan crash per baris. `export_import_results` tidak punya try/except. Password di-`strip()`. Tombol update bisa diklik dua kali saat download. |
| GUI-10 | R | `notifications/overlay_component.py:56,207`, `alert_manager.py:215-252` | Overlay tidak pernah di-destroy (leak, binding `<Configure>` menumpuk). Ada race `_is_showing` sehingga dua modal bisa muncul bersamaan. |

## 6. Action download & ekstraksi data

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| DL-1 | T | `download_xml_monitoring.py:57-96,685-698` | XML Monitoring tidak mengatur folder download, sehingga file masuk ke Downloads OS sementara action menunggu di `data/xlsx` → timeout. |
| DL-2 | T | `get_data.py:63-121` | Jalur HTML (yang selalu dipakai, lihat BRW-2) hanya mengambil halaman yang terlihat: tanpa filter masa pajak, tanpa pagination, dengan nama file generik, tapi tetap melapor sukses. |
| DL-3 | S | `get_data.py:183-244`, `browser_controller.py:638-673` | Jalur network capture membaca response lama: `clear_network_responses` tidak membersihkan `driver.requests`, sehingga filter dilewati atau halaman terduplikasi. Saat ini laten, karena jalur ini tidak pernah aktif. |
| DL-4 | S | `download_xml_monitoring.py:420,442-464,572,690,337-400` | Selector `:contains` invalid sehingga wait modal langsung selesai. Hitungan file `~$` tidak konsisten. Kegagalan dilaporkan sukses. Stop melewati proses merge. |
| DL-5 | S | `download_pdf.py:673-757,108,392-396,720` | Deteksi file berbasis jumlah: satu download yang telat menggeser nama semua PDF berikutnya. Mode manual mengambil snapshot setelah klik. Selector `a[href*".pdf"]` invalid. |
| DL-6 | S | `get_detail_data.py:160-175` | Nilai field `input`/`textarea` selalu kosong, karena yang dibaca `textContent`, bukan `.value`. |
| DL-7 | S | `download_pdf.py:336`, `download_xlsx.py:329`, `download_xml_monitoring.py:178` | Gagal set filter atau navigasi hanya di-log. Action tetap mengunduh data periode yang salah. |
| DL-8 | R | `get_data.py:179,483,457,1008-1016`, `download_*.py` | Progress bisa > 100%. Response berupa list menyebabkan crash di baris log. Kolom tanpa header saling menimpa. |
| DL-9 | R | `cek_import_coretax.py:85-87` | Halaman pertama kosong → return True sebelum post-processing "Not Found", sehingga semua item tetap "Pending". |

## 7. Updater, konfigurasi, logging, setup

| ID | Sev | Lokasi | Temuan |
|---|---|---|---|
| UPD-1 | S | `updater.py:309-320` | `%errorlevel%` di dalam blok `if ( … )` di-expand saat parse, sehingga fallback `tar` yang sukses tetap dilaporkan "Update Failed". |
| UPD-2 | S | `updater.py:376-393`, `app.py:2777` | `sys.exit(0)` di daemon thread tidak menutup app. `taskkill /F` meninggalkan Chrome yatim. Perintah restart pada exe hanya mengenali nama exe yang di-hardcode. |
| UPD-3 | R | `updater.py:307,335` | `-Path` (bukan `-LiteralPath`). Path dengan `'` atau `[` gagal. Encoding `.bat` merusak path non-ASCII. |
| UPD-4 | S | `upload_to_r2.py:220-255` | Versi diambil dari nama folder input (`…-v1.0.16`), mengalahkan `__version__`, sehingga manifest mengumumkan versi lama. |
| CFG-1 | R | `config.py:75-82` | Section YAML yang kosong (`update:` → `None`) menimpa dict default, dan `config.set` berikutnya akan crash. |
| CFG-2 | R | `config/settings.yaml.example` | Key tidak cocok dengan yang dibaca kode: blok `credentials:` tidak dipakai (yang dipakai `coretax.accounts`); `update.mode` dan `update.r2` tidak ada; `download_path` dan `log_level` tidak dibaca. |
| LOG-1 | S | `logger.py:85-91` | Sink console `sys.stdout` berencoding cp1252 saat di-pipe, sehingga log berisi `✓`/`❌` → "Logging error in Loguru Handler". ✅ |
| LOG-2 | R | `browser_controller.py:601,666`, `logger.py:159` | `exc_info=True` di loguru tidak mencetak traceback, dan teks error yang mengandung `{}` menyebabkan KeyError. `app.log_level` tidak pernah diterapkan. |
| SET-1 | S | `setup.bat:11`, `check_system.bat:12`, `requirements.txt` | Pesan setup bilang "Python 3.8+", padahal pin dependency hanya bisa di-install di 3.11–3.12. Venv lama sudah dihapus sebelum `pip install` gagal. |
| SET-2 | R | `run.bat:9,25`, `check_system.bat:57-58` | Merujuk `setup_distribution.bat` dan `run_distribution.bat` yang tidak ada. |

## 8. Butuh verifikasi di situs CoreTax live (tidak masuk plan)

Temuan-temuan ini bergantung pada perilaku situs yang tidak bisa dicek dari kode:

- `download_xlsx.py:137-166`: jika tombol Excel mengekspor seluruh hasil filter (bukan per halaman), hasil merge berisi data duplikat N×.
- `data_handler.py:82-103`: jika `Payload.Data` berisi dict/list bersarang, `save_xlsx` gagal.
- `cek_import_coretax.py:100-106`: `sleep(3)` tetap setelah klik next bisa memindai halaman lama dua kali.
- `offline_bulk_rename_pdf.py:236-237`: mode XML offline mencari tag `faktur` yang mungkin tidak ada di skema XML CoreTax.
- `xml_parser.py:181,200-203`: pencocokan tag per baris rapuh untuk XML ber-namespace atau minified.
- `get_data.py:617`: nama bulan yang diketik manual peka huruf besar/kecil.
