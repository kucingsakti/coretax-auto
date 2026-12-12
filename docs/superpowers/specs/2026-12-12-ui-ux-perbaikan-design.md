# Perbaikan UI/UX CoreTax Auto — Desain

Tanggal: 2026-12-12. Disetujui user di percakapan ("oke, kerjakan sesuai desain itu").

## Tujuan dan alasan

Pada ukuran jendela bawaan (900×700), sebagian kontrol penting tidak terlihat:
- panel Log tidak terlihat sama sekali;
- tombol "Save & Activate" di Settings terpotong dan tidak bisa digulir, jadi settings tidak bisa disimpan tanpa memaksimalkan jendela;
- progress, Launch/Start dan Stop di tab kerja ada di bawah dan harus digulir dulu.

Labelnya campur Inggris–Indonesia, urutan pilihan di tab Ekstrak membingungkan, tabel tidak menyatu dengan tema gelap, dan status browser tidak terlihat dari tab lain. Targetnya: semua kontrol utama terlihat dan bisa dipakai tanpa menggulir, pada ukuran jendela sekecil 900×600.

## Sasaran

1. **Bilah aksi tetap** di bawah setiap tab kerja (Ekstrak, Cek NIK NPWP, Cek Import), di luar area yang digulir:
   - Ekstrak: Proxy · Buka/Tutup Browser · Mulai/Hentikan Proses · progress bar + label.
   - Cek NIK NPWP: Proxy · Buka/Tutup Browser · Mulai Validasi · Hentikan + label status.
   - Cek Import: Proxy · Buka/Tutup Browser · Mulai Proses · Hentikan · Download PDF.
   Formulir dan tabel di atasnya tetap bisa digulir.
2. **Log bisa dibuka/tutup** di bawah jendela. Saat tertutup, tampil satu baris berisi pesan log terakhir dan tombol "Tampilkan Log". Saat terbuka, tampil kotak teks seperti sekarang. Bawaan: tertutup.
3. **Ukuran jendela**: bawaan 1000×720, minimum 900×600.
4. **Settings bisa digulir**, dengan tombol "Simpan & Aktifkan" di bilah tetap bawah.
5. **Tab Ekstrak dirapikan**: Tipe Pajak → Masa Pajak → Aksi, yang dikelompokkan menjadi:
   - "Download dokumen": PDF, XLSX, XML Monitoring;
   - "Ambil data faktur": 4 pilihan Get Data.

   "Mode Download" hanya muncul kalau aksi yang dipilih termasuk Download dokumen, karena hanya aksi itu yang memakai `mode`. Label "Pilih Action:" yang berdiri sendiri dihapus.
6. **Semua teks yang dilihat user berbahasa Indonesia**: tombol, judul, label Settings dan judul jendela. Nilai `ActionType.value` tidak berubah. Label yang tampil diambil dari peta tampilan, sedangkan radio tetap menyimpan `.value` (lihat CLAUDE.md: GUI mencocokkan pilihan ke enum lewat `.value`).
7. **Tabel bergaya gelap** dari satu helper: heading, baris, warna seleksi dan scrollbar ttk gelap. Dipakai ketiga Treeview.
8. **Status browser di header**: "● Browser tidak aktif" (abu-abu), "● Meluncurkan browser…" (kuning), "● Browser aktif · akun <nama>" (hijau). Diperbarui dari satu tempat yang menangani perubahan state browser.

## Bukan sasaran

- Tidak ganti framework, tidak ada dependency baru, tidak ada tema terang.
- Tidak ada fitur baru dan tidak ada perubahan perilaku action (`src/actions/`).
- Tidak merestrukturisasi `app.py` di luar bagian yang disentuh.

## Anti-sasaran (gagal walau secara teknis jalan)

- Ada kontrol yang sebelumnya bisa dipakai, sekarang hilang atau tidak terjangkau.
- Pilihan yang dikirim ke action berubah artinya (misalnya `.value` ikut diterjemahkan sehingga `create_action()` tidak cocok lagi).
- UI macet atau crash karena widget diubah dari worker thread.

## Batasan

- CustomTkinter. Teks user dalam bahasa Indonesia.
- Perubahan widget dari worker thread lewat `self.after(0, ...)` (CLAUDE.md). Bagian yang disentuh dan sekarang melanggar aturan ini ikut dirapikan: `update_progress`, blok `finally` proses/validasi, dan callback status browser.
- Widget baru yang bisa dipakai ulang (bilah aksi, status browser, log lipat, gaya tabel) masuk `src/gui/widgets.py` supaya `app.py` tidak makin besar.

## Pendekatan

Dipertimbangkan:
- **A. Perbaiki di tempat di CustomTkinter** dengan bilah aksi tetap, log lipat dan helper di `widgets.py`. **Dipilih**: memperbaiki semua masalah yang terlihat tanpa mengganti alur yang sudah dikenal user.
- B. Tata ulang total menjadi sidebar navigasi dan layout baru. Ditolak: mengubah alur kerja yang sudah dikenal user dan risikonya besar untuk file 2800 baris.
- C. Hanya memperbesar jendela. Ditolak: laptop 1366×768 tetap terpotong, dan masalah label, urutan serta status tidak terselesaikan.

## Temuan terkait yang ikut diperbaiki (call builder)

- Ada dua definisi `_update_ui_after_browser_change`. Yang pertama (sekitar baris 1294, memanggil `super()`) adalah kode mati yang tertimpa; dihapus.
- `_set_browser_buttons_state` tidak menonaktifkan tombol browser di tab Cek Import saat browser sedang diluncurkan, sehingga browser bisa diluncurkan dua kali. Diperbaiki bersama status browser.

## Verifikasi

- Test GUI (pytest, butuh display; di-skip kalau tidak ada) pada jendela 900×600 memastikan:
  - tombol utama setiap tab, progress bar dan tombol Simpan terlihat dan sepenuhnya di dalam jendela;
  - Mode Download tersembunyi untuk aksi Get Data;
  - aksi yang dipilih tetap menghasilkan `ActionType` yang sama;
  - status browser berubah sesuai state;
  - log bisa dibuka dan ditutup.
- Screenshot sebelum/sesudah untuk kelima tab pada 900×700 dan 900×600.

## Diserahkan ke builder

Warna persis, jarak, ukuran font dan teks Indonesia yang detail (selama ringkas dan konsisten).
