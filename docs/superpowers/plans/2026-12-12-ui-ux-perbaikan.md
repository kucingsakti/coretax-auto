# Perbaikan UI/UX CoreTax Auto — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Semua kontrol utama terlihat tanpa menggulir pada jendela 900×600, label seragam berbahasa Indonesia, status browser terlihat dari semua tab.

**Architecture:** Widget baru yang bisa dipakai ulang masuk `src/gui/widgets.py`:
- `BrowserStatus`, `CollapsibleLog`, `make_action_bar`, `style_treeviews`, `ACTION_LABELS`.

`app.py` dirombak per tab. Di setiap tab kerja, bilah aksi di-`pack(side="bottom")` sebelum area gulir yang `expand=True`. State browser diperbarui dari satu method `_set_browser_state`. Update widget dari worker thread lewat `self.after(0, ...)`.

**Tech Stack:** Python 3.12, CustomTkinter, tkinter.ttk, pytest.

**Spec:** `docs/superpowers/specs/2026-12-12-ui-ux-perbaikan-design.md`

## Global Constraints

- Tidak ada dependency baru. Tidak mengubah apa pun di `src/actions/`.
- Teks yang dilihat user berbahasa Indonesia. `ActionType.value` dan `TaxType.value` tidak diubah.
- Jendela bawaan 1000×720, minimum 900×600. Semua test layout berjalan di 900×600.
- Atribut widget yang sudah ada tetap memakai nama yang sama, karena dipakai handler yang sudah ada:
  - Ekstrak: `launch_button`, `start_button`, `progress_bar`, `progress_label`;
  - Cek NIK NPWP: `launch_button_nik`, `start_validation_button`, `stop_validation_button`, `nik_npwp_status`;
  - Cek Import: `launch_import_btn`, `start_import_btn`, `stop_import_btn`, `download_pdf_import_btn`;
  - Settings dan lainnya: `save_settings_btn`, `log_text`, `update_btn`, `tree`, `import_tree`, `xml_tree`.
- Perintah test: `venv\Scripts\python -m pytest <path> -v`. Suite lengkap tidak boleh menambah kegagalan selain 9 test lama di `tests/test_download_pdf.py`.
- Satu commit per task, dengan trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Label aksi diterjemahkan, tapi `action_var` harus tetap menyimpan `ActionType.value` yang sama → Task 4: `test_action_radios_keep_enum_values`.
2. Peluncuran browser gagal → tombol kembali aktif dan status kembali "tidak aktif", tidak macet di "Meluncurkan" → Task 3: `test_failed_launch_returns_to_idle`.
3. Tab Cek Import mode Offline, lalu state browser berubah → tombol Mulai harus tetap aktif karena offline tidak butuh browser. Sekarang malah dinonaktifkan → Task 3: `test_offline_import_start_stays_enabled_when_browser_idle`.
4. Proses selesai, gagal atau dihentikan → tombol kembali ke "Mulai Proses" lewat `after` → Task 4: `test_process_finish_resets_start_button`.
5. Pesan log sangat panjang → baris pratinjau dipotong, layout tidak melebar → Task 1: `test_log_preview_truncates_long_line`.

---

### Task 1: Widget bersama di `src/gui/widgets.py`

**Files:**
- Create: `src/gui/widgets.py`
- Test: `tests/test_gui_widgets.py`

**Interfaces:**
- Produces:
  - `ACTION_LABELS: dict[ActionType, str]`:
    - PDF → "Download PDF"
    - XLSX → "Download XLSX (Ekspor Excel)"
    - XML Monitoring → "Download XML Monitoring"
    - GET_DATA_XLSX → "Ambil Data (XLSX)"
    - GET_DETAIL_DATA_XLSX → "Ambil Detail Data (XLSX)"
    - GET_DATA_JSON → "Ambil Data (JSON)"
    - GET_DETAIL_DATA_JSON → "Ambil Detail Data (JSON)"
  - `DOWNLOAD_ACTIONS: tuple[ActionType, ...]` = (DOWNLOAD_PDF, DOWNLOAD_XLSX, DOWNLOAD_XML_MONITORING)
  - `DATA_ACTIONS: tuple[ActionType, ...]` = 4 aksi Get Data, urutan XLSX, Detail XLSX, JSON, Detail JSON.
  - `class BrowserStatus(ctk.CTkLabel)` dengan `set_state(state: str, account: str | None = None) -> None`, di mana `state` ∈ {"idle", "launching", "ready"}:
    - idle → "● Browser tidak aktif" (abu-abu);
    - launching → "● Meluncurkan browser…" (kuning);
    - ready → "● Browser aktif · akun {account}" (hijau), atau tanpa " · akun …" kalau `account` kosong;
    - properti `state`.
  - `class CollapsibleLog(ctk.CTkFrame)` dengan:
    - `textbox: ctk.CTkTextbox`;
    - `append(message: str) -> None`: menghindari duplikat baris berurutan dan memperbarui pratinjau;
    - `toggle() -> None` dan properti `expanded: bool` (bawaan False);
    - tombol `toggle_button` bertuliskan "Tampilkan Log" / "Sembunyikan Log";
    - `preview_label` berisi pesan terakhir, dipotong ke 120 karakter dengan "…".
  - `make_action_bar(parent) -> ctk.CTkFrame`: frame yang sudah di-`pack(side="bottom", fill="x")`.
  - `style_treeviews() -> None`: gaya ttk gelap untuk `Treeview`, `Treeview.Heading` dan `Vertical.TScrollbar`.

- [ ] **Step 1: Tulis test yang gagal** di `tests/test_gui_widgets.py`. Fixture module-scope `root` = `ctk.CTk()` yang di-`withdraw()`, di-skip kalau `tk.TclError` (tidak ada display).
  - `test_action_groups_cover_all_actions`: `set(DOWNLOAD_ACTIONS) | set(DATA_ACTIONS) == set(ActionType)`, keduanya disjoint, dan `set(ACTION_LABELS) == set(ActionType)`.
  - `test_browser_status_texts`: setelah `set_state("idle")` teksnya "● Browser tidak aktif"; `set_state("launching")` → "● Meluncurkan browser…"; `set_state("ready", "Default")` → "● Browser aktif · akun Default".
  - `test_log_append_skips_consecutive_duplicates`: append "a", "a", "b" → isi textbox `"a\nb\n"`.
  - `test_log_preview_truncates_long_line`: append `"x" * 500` → `len(preview_label.cget("text")) <= 120` dan berakhir dengan "…".
  - `test_log_toggle`: bawaan `expanded is False` dan textbox tidak dipetakan (`winfo_ismapped()` False setelah `update()`); setelah `toggle()` → True dan teks tombol "Sembunyikan Log".
- [ ] **Step 2:** `venv\Scripts\python -m pytest tests/test_gui_widgets.py -v` → FAIL (ImportError `src.gui.widgets`).
- [ ] **Step 3: Implementasi** `src/gui/widgets.py` sesuai Interfaces. Textbox `CollapsibleLog` font Consolas 11, tinggi 140, hanya di-pack saat `expanded`.
- [ ] **Step 4:** test yang sama → PASS.
- [ ] **Step 5: Commit** `feat(gui): shared widgets for status, collapsible log and action bars`.

### Task 2: Kerangka jendela — ukuran, header, log lipat

**Files:**
- Modify: `src/gui/app.py` (`__init__`, `create_widgets`, `add_log`)
- Modify: `tests/conftest.py` (fixture `gui_app`)
- Test: `tests/test_gui_layout.py`

**Interfaces:**
- Consumes: `BrowserStatus`, `CollapsibleLog` (Task 1).
- Produces:
  - `self.browser_status: BrowserStatus`;
  - `self.log_panel: CollapsibleLog` dengan `self.log_text = self.log_panel.textbox`;
  - `add_log(message)` yang aman dipanggil dari thread mana pun (dijadwalkan lewat `after(0, ...)` kalau bukan main thread);
  - fixture `gui_app` dan helper `assert_fully_visible(app, widget)` di `tests/conftest.py`.

- [ ] **Step 1: Tambah fixture di `tests/conftest.py`.**
  - `gui_app` (scope module):
    - `config.load_config(<abs path settings.yaml.example>)`;
    - `CoreTaxAutoGUI.check_update` di-stub menjadi no-op;
    - buat app dan `geometry("900x600")`, lalu `update()`;
    - skip kalau `tk.TclError`;
    - teardown: `destroy()`, lalu `config.load_config()`.
  - `assert_fully_visible(app, widget)`:
    - `app.update()`;
    - `widget.winfo_ismapped()`;
    - kotak root widget berada di dalam kotak root `app`.
- [ ] **Step 2: Tulis test yang gagal** di `tests/test_gui_layout.py`.
  - `test_window_defaults`: `gui_app.minsize() == (900, 600)` dan judul jendela == `f"CoreTax Auto v{__version__}"`.
  - `test_header_visible`: `browser_status` dan `update_btn` fully visible. `update_btn.cget("text")` berisi "Cek Pembaruan". Status awal "● Browser tidak aktif".
  - `test_log_toggle_visible_and_collapsed`: `log_panel.toggle_button` fully visible dan `log_panel.expanded is False`.
  - `test_add_log_from_worker_thread`: jalankan `add_log("dari thread")` di `threading.Thread` lalu join. Pump `update()` sampai 1 detik. Preview berisi "dari thread".
- [ ] **Step 3:** pytest file itu → FAIL.
- [ ] **Step 4: Implementasi.**
  - `geometry("1000x720")`, `minsize(900, 600)`, judul `f"CoreTax Auto v{__version__}"`.
  - Header: judul + `BrowserStatus` (state "idle") + `update_btn` "Cek Pembaruan".
  - `CollapsibleLog` di-pack `side="bottom"` **sebelum** tabview.
  - `add_log` memakai `log_panel.append` lewat `after` kalau `threading.current_thread() is not threading.main_thread()`.
- [ ] **Step 5:** pytest → PASS. Suite lengkap tidak menambah kegagalan.
- [ ] **Step 6: Commit** `feat(gui): compact header with browser status and collapsible log`.

### Task 3: Satu sumber state browser

**Files:**
- Modify: `src/gui/app.py`:
  - `_launch_browser_generic`, `_stop_browser_generic`, `_set_browser_buttons_state`, `_update_ui_after_browser_change`;
  - hapus definisi ganda `_update_ui_after_browser_change` (yang memanggil `super()`, sekitar baris 1294) beserta blok string komentar di bawahnya.
- Test: `tests/test_gui_layout.py`

**Interfaces:**
- Produces: `_set_browser_state(state: str) -> None` dengan `state` ∈ {"idle", "launching", "ready"}. Method ini satu-satunya yang mengubah tombol browser di 3 tab dan `browser_status`. Harus dipanggil di main thread; worker thread memakai `self.after(0, lambda: self._set_browser_state(...))`.
  - launching → ketiga tombol browser disabled.
  - ready → ketiga tombol bertuliskan "Tutup Browser" (merah) dan aktif; `start_button`, `start_validation_button`, `start_import_btn` aktif. Nama akun diambil dari `config.get("coretax.selected_account")`.
  - idle → ketiga tombol bertuliskan "Buka Browser" (hijau) dan aktif. Tombol Mulai dinonaktifkan, **kecuali** `start_import_btn` saat `import_mode_var == "offline"`.

- [ ] **Step 1: Tulis test yang gagal.**
  - `test_browser_state_launching_disables_all_launch_buttons`: ketiga tombol `cget("state") == "disabled"`, dan teks status "● Meluncurkan browser…".
  - `test_browser_state_ready`: ketiga tombol bertuliskan "Tutup Browser" dan aktif. Ketiga tombol Mulai berstatus "normal". Status berisi "· akun".
  - `test_failed_launch_returns_to_idle`:
    - monkeypatch `src.gui.app.BrowserController` dengan kelas palsu yang `launch()` mengembalikan False;
    - panggil `toggle_browser()`;
    - pump `update()` sampai status kembali idle (maks 3 detik);
    - ketiga tombol "Buka Browser" dan aktif.
  - `test_offline_import_start_stays_enabled_when_browser_idle`: `import_mode_var.set("offline")` lalu `_set_browser_state("idle")` → `start_import_btn` "normal". Setelah test, kembalikan mode ke "auto" dan state ke "idle".
- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementasi** `_set_browser_state`.
  - `_launch_browser_generic`/`_stop_browser_generic` memakainya: launching saat mulai, ready/idle di akhir lewat `after`.
  - `_update_ui_after_browser_change(running)` jadi pembungkus `_set_browser_state("ready" if running else "idle")`.
  - `_set_browser_buttons_state` dihapus dan pemanggilnya diganti.
  - `status_callback` dari worker thread juga lewat `after`.
- [ ] **Step 4:** pytest → PASS. Suite lengkap juga.
- [ ] **Step 5: Commit** `fix(gui): one browser state for all tabs, no double launch from Cek Import`.

### Task 4: Tab Ekstrak Data CoreTax

**Files:**
- Modify: `src/gui/app.py` (`create_coretax_tab`, `start_process`, `update_progress`)
- Test: `tests/test_gui_layout.py`

**Interfaces:**
- Consumes: `make_action_bar`, `ACTION_LABELS`, `DOWNLOAD_ACTIONS`, `DATA_ACTIONS`.
- Produces:
  - `self.mode_frame` (judul "Mode Download" + 2 radio: "Otomatis penuh" = "auto", "Manual (pantau klik)" = "manual");
  - `_refresh_mode_visibility() -> None`, dipanggil sebagai `command` setiap radio aksi;
  - `_finish_process(message: str) -> None` (main thread): menulis log dan mengembalikan `start_button`.

- [ ] **Step 1: Tulis test yang gagal.**
  - `test_extract_controls_visible`: `tabview.set("Ekstrak Data CoreTax")`. `launch_button`, `start_button`, `progress_bar` dan `progress_label` fully visible.
  - `test_action_radios_keep_enum_values`: untuk tiap `a in ActionType`, set `action_var` ke `a.value` lalu panggil `_refresh_mode_visibility()`. `next(x for x in ActionType if x.value == action_var.get()) is a`.
  - `test_mode_only_for_download_actions`: untuk DOWNLOAD_PDF, `mode_frame.winfo_ismapped()` True. Untuk GET_DATA_XLSX, False.
  - `test_process_finish_resets_start_button`: set teks `start_button` "Hentikan Proses", panggil `_finish_process("Proses selesai dengan sukses!")`, lalu `update()` → teks "Mulai Proses".
- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementasi.**
  - Bilah aksi dibuat **sebelum** scrollable frame. Isinya:
    - baris 1: checkbox proxy, `launch_button` "Buka Browser", `start_button` "Mulai Proses";
    - baris 2: `progress_bar` dan `progress_label`.
  - Formulir: Tipe Pajak, Masa Pajak, "Aksi" dengan dua kolom berjudul "Download dokumen" dan "Ambil data faktur" (teks dari `ACTION_LABELS`, `value=a.value`), lalu `mode_frame`.
  - `update_progress` dan blok `finally` di `start_process` dijadwalkan lewat `after`. Teks tombol saat berjalan "Hentikan Proses", lalu kembali "Mulai Proses".
- [ ] **Step 4:** pytest → PASS. Suite lengkap juga.
- [ ] **Step 5: Commit** `feat(gui): extract tab with grouped actions and fixed action bar`.

### Task 5: Tab Cek NIK NPWP dan Cek Import

**Files:**
- Modify: `src/gui/app.py` (`create_nik_npwp_tab`, `start_nik_npwp_validation`, `create_cek_import_tab`)
- Test: `tests/test_gui_layout.py`

**Interfaces:**
- Consumes: `make_action_bar`, `style_treeviews`.

- [ ] **Step 1: Tulis test yang gagal.**
  - `test_nik_controls_visible`: tab "Cek NIK NPWP". `launch_button_nik`, `start_validation_button`, `stop_validation_button` dan `nik_npwp_status` fully visible. Teks tombol: "Mulai Validasi", "Hentikan".
  - `test_import_controls_visible`: tab "Cek Import CoreTax". `launch_import_btn`, `start_import_btn`, `stop_import_btn` dan `download_pdf_import_btn` fully visible. Teks tombol: "Mulai Proses", "Hentikan".
- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementasi.**
  - Kedua tab mendapat bilah aksi bawah berisi checkbox proxy dan tombol-tombol di atas; label status NIK ikut di bilah.
  - Tombol Ekspor/Hapus di NIK pindah ke header tabel ("Ekspor XLSX", "Hapus Data"), mengikuti tab Import.
  - Label Inggris diganti: "Browser Control" dihapus (tombolnya sudah di bilah), "Clear Data" → "Hapus Data", "Copy Table" → "Salin Tabel", "Export Excel" → "Ekspor Excel".
  - `style_treeviews()` dipanggil sekali di `create_widgets`, dan konfigurasi `ttk.Style` lokal di tab NIK dihapus.
  - Blok `finally` dan `progress_callback` validasi lewat `after`.
- [ ] **Step 4:** pytest → PASS. Suite lengkap juga.
- [ ] **Step 5: Commit** `feat(gui): fixed action bars for NIK and import tabs`.

### Task 6: Settings dan XML Parser

**Files:**
- Modify: `src/gui/app.py` (`create_settings_tab`, `create_xml_parser_tab`, `add_new_account` (judul dialog saja))
- Test: `tests/test_gui_layout.py`

- [ ] **Step 1: Tulis test yang gagal.**
  - `test_settings_save_visible`: tab "Settings". `save_settings_btn` fully visible dan teksnya berisi "Simpan & Aktifkan".
  - `test_settings_labels_indonesian`: kumpulkan teks semua `CTkLabel` dan `CTkCheckBox` di tab Settings (rekursif lewat `winfo_children`). Tidak ada "Username", "Password", "Select Account", "Browser Settings" maupun "Version Main". Ada "Kata Sandi".
  - `test_xml_parse_visible`: tab "XML Parser". `parse_btn` fully visible.
- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementasi.**
  - Settings: bilah bawah berisi `save_settings_btn` "Simpan & Aktifkan" dan teks info akun aktif. Isinya dalam `CTkScrollableFrame`.
  - Label Settings:
    - "Akun CoreTax", "Pilih Akun", tombol "+ Akun Baru";
    - "ID Pengguna (NIK/NPWP)", "Kata Sandi";
    - checkbox "Login otomatis" dengan keterangan yang sudah ada;
    - "Pengaturan Browser", "Versi Chrome (angka mayor)", hint "Kosongkan untuk mengikuti Chrome yang terpasang".
  - XML Parser: "Berkas Masukan", "Proses XML", "Salin Tabel", "Ekspor Excel".
  - Nama tab tidak diubah, karena dipakai `tabview.tab(...)` di banyak tempat.
- [ ] **Step 4:** pytest → PASS. Suite lengkap juga.
- [ ] **Step 5: Commit** `feat(gui): scrollable settings with fixed save bar, Indonesian labels`.

### Task 7: Verifikasi visual

- [ ] **Step 1:** Ambil screenshot kelima tab pada 900×700 dan 900×600 dengan config contoh (skrip di scratchpad, cara yang sama dengan audit awal). Bandingkan dengan screenshot sebelum. Tidak ada kontrol yang terpotong, dan tidak ada teks Inggris tersisa di tombol atau judul.
- [ ] **Step 2:** Suite lengkap: hanya 9 kegagalan lama `test_download_pdf.py`.
- [ ] **Step 3:** Perbaiki temuan visual (kalau ada) dalam commit `fix(gui): …`.
