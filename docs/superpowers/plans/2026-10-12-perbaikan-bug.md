# Perbaikan Bug Audit 2026-10-12 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Memperbaiki semua temuan bug di dokumen audit (kecuali bagian 8, "butuh verifikasi live"). Urutannya dari yang kritis ke yang rendah.

**Architecture:** Logika yang bisa dites dikeluarkan ke helper murni (`src/utils/excel_io.py`, `src/utils/download_watch.py`, `src/utils/paths.py`, fungsi level-modul di action/updater), lalu dites dengan pytest. Perubahan yang terikat ke Selenium/Tk dites dengan mock jika praktis. Sisanya diverifikasi manual di Task 22. Struktur file besar (`app.py`, `cek_nik_npwp.py`) tidak direstrukturisasi.

**Tech Stack:** Python 3.12 (venv), pytest (dev saja), pandas 3.0.1, openpyxl, selenium 4.39 + undetected-chromedriver 3.5.5, CustomTkinter.

**Spec:** `docs/bug-audit/2026-10-12-temuan-bug.md`. ID temuan (SEC-1, BRW-2, …) dirujuk di setiap task.

## Global Constraints

- Python 3.11–3.12, Windows 10/11. Tidak boleh ada dependency runtime baru. `pytest` hanya masuk `requirements-dev.txt`.
- Logging selalu lewat `from src.utils.logger import log`. Teks yang dilihat user tetap berbahasa Indonesia.
- Jangan mengubah selector DOM CoreTax, kecuali yang disebut eksplisit di sebuah task.
- Semua pekerjaan di branch `fix/bug-audit-2026-10`. Satu commit per task, dengan trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Perintah test: `venv\Scripts\python -m pytest <path> -v`. Seluruh suite harus hijau di akhir setiap task.

## Review Focus

1. User lama yang `settings.yaml`-nya sudah berisi `version_main: '144'` (string) atau `''` → app harus tetap bisa launch tanpa edit manual. Ditest di Task 3.
2. Excel dengan sel kosong, kolom campuran angka/teks, dan sel tanggal → NPWP, Nomor Faktur, dan Referensi tidak berubah sedikit pun. Ditest di Task 6.
3. Update dipasang di atas instalasi yang punya `config/settings.yaml`, `data/`, dan `logs/` milik user → ketiganya tidak tertimpa. Ditest di Task 2.
4. App dijalankan dari working directory lain (shortcut dengan "Start in" berbeda) → settings, data, dan log tetap ditulis ke folder app. Ditest di Task 17.
5. Stop ditekan saat proses panjang (retry NIK, menunggu file download) → proses berhenti dalam ≤ 1 detik poll dan tidak merusak status baris. Ditest di Task 9 dan Task 12.

---

## Fase 0 — Persiapan

### Task 0: Branch dan infrastruktur test

**Files:**
- Create: `requirements-dev.txt`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_get_data_fallback.py`

- [ ] **Step 1:** `git checkout -b fix/bug-audit-2026-10`. Commit perubahan yang sudah ada sebagai commit pertama: fix rekursi `get_data.py`, `CLAUDE.md`, dan `docs/`.
- [ ] **Step 2:** `requirements-dev.txt` berisi `-r requirements.txt` dan `pytest==8.3.5`. Jalankan `venv\Scripts\python -m pip install -r requirements-dev.txt`.
- [ ] **Step 3:** `tests/conftest.py` menambahkan root repo ke `sys.path` dan menyediakan fixture `fake_driver` (sebuah `MagicMock`).
- [ ] **Step 4:** Pindahkan repro rekursi menjadi test:

```python
def test_html_fallback_when_network_capture_unavailable():
    bc = MagicMock(); bc.is_network_tracking_available.return_value = False
    action = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock(), output_format="json", browser_controller=bc)
    # stub wait_for_element→True, extract_table_data→[{"col":"val"}], data_handler.save_json
    assert action.execute() is True
    assert bc.is_network_tracking_available.call_count == 1
```

- [ ] **Step 5:** Run `venv\Scripts\python -m pytest tests -v` → PASS.

  Catatan: setelah Task 11 mengubah jalur HTML, test ini perlu diperbarui untuk men-stub filter dan pagination.
- [ ] **Step 6:** Commit `test: add pytest infrastructure`.

---

## Fase 1 — Kritis

### Task 1: Zip rilis tidak boleh membawa rahasia atau data (SEC-1, UPD-4)

**Files:**
- Modify: `src/upload_to_r2.py:31,158-255,294-306`
- Test: `tests/test_upload_to_r2.py`

**Interfaces:**
- Produces:
  - `DEFAULT_ZIP_EXCLUDES: list[str]` = `["venv", ".venv", "dist", ".git", "__pycache__", "*.pyc", ".ruff_cache", ".pytest_cache", "logs", "data", "config/settings.yaml", "config/*.bak*", ".env", "update_installer.bat", "tests"]`
  - `should_exclude(relative_path: PurePosixPath, patterns: list[str]) -> bool`
  - `build_manifest(..., sha256: str)`, yang menulis key `"sha256"` ke manifest.

- [ ] **Step 1: Test gagal**

```python
@pytest.mark.parametrize("path,expected", [
    ("config/settings.yaml", True), ("config/settings.yaml.example", False),
    ("logs/app.log", True), ("data/pdf/a.pdf", True), ("src/x/__pycache__/a.pyc", True),
    (".git/HEAD", True), ("src/core/config.py", False), ("config/latest.json", False),
])
def test_should_exclude(path, expected):
    assert should_exclude(PurePosixPath(path), DEFAULT_ZIP_EXCLUDES) is expected

def test_zip_from_project_dir_has_no_secrets(tmp_path):  # bangun mini-tree: config/settings.yaml, data/x.pdf, src/a.py
    ...; names = zipfile.ZipFile(out).namelist()
    assert "src/a.py" in names and not any(n.startswith(("config/settings.yaml", "data/")) for n in names)

def test_directory_input_uses_package_version(tmp_path):
    d = tmp_path / "coretax-auto-v1.0.16"; d.mkdir()
    assert resolve_release_version(d, None) == src.__version__

def test_manifest_contains_sha256():
    assert build_manifest("https://x", "coretax-auto", "a.zip", "1.0.17", None, sha256="ab"*32)["sha256"] == "ab"*32
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - `should_exclude` memakai `fnmatch` terhadap path posix lengkap dan terhadap setiap segmen. Pakai di `generate_zip_from_directory_with_excludes` menggantikan pencocokan nama segmen.
  - `resolve_release_version`: untuk input direktori pakai `__version__`. Inferensi dari nama file hanya untuk input file.
  - `main()` menghitung sha256 artifact sebelum upload.
- [ ] **Step 4:** Run → PASS. Jalankan juga `venv\Scripts\python src/upload_to_r2.py . --generate-only --zip-output-dir %TEMP%`, lalu pastikan isi zip tanpa `config/settings.yaml`, `data/`, dan `logs/`.
- [ ] **Step 5 (manual, oleh user):** Unduh zip versi yang sudah dipublish (URL di `config/latest.json` dan versi-versi sebelumnya), lalu cek daftar isinya. Jika ada `config/settings.yaml`, ganti password CoreTax dan rotate key R2.
- [ ] **Step 6:** Commit `fix(release): exclude secrets and user data from release zip`.

### Task 2: Updater aman dan tidak menimpa data user (SEC-2, UPD-1, UPD-2, UPD-3)

**Files:**
- Modify: `src/core/updater.py:140-155,196-393`, `src/gui/app.py:2737-2801`
- Test: `tests/test_updater.py`

**Interfaces:**
- Produces:
  - `safe_extract_zip(zip_path: Path, dest: Path) -> None`. Raise `ValueError` jika ada member absolut, mengandung `..`, atau berada di luar `dest`.
  - `Updater.expected_sha256: Optional[str]`, di-set oleh `_process_version_data` dari manifest.
  - `Updater.download_update(...)` memverifikasi sha256 jika tersedia. Jika tidak cocok, raise `ValueError("Checksum update tidak cocok")`.
  - `Updater.create_update_script(staging_dir: Path, restart: bool = True) -> Path`
  - `Updater.perform_update(zip_path: Path) -> bool`. Melakukan extract ke `temp_dir/"staging"`, menulis script, menjalankan script dengan `CREATE_NEW_CONSOLE`, lalu return True **tanpa** `sys.exit`.
  - GUI: `CoreTaxAutoGUI._shutdown_for_update() -> None`, dijalankan di UI thread: close browser, `self.destroy()`, lalu `os._exit(0)`.

- [ ] **Step 1: Test gagal**

```python
def test_safe_extract_rejects_traversal(tmp_path):  # zip dengan member "../evil.txt"
    with pytest.raises(ValueError): safe_extract_zip(z, tmp_path / "out")

def test_update_script_preserves_user_files(tmp_path):
    s = Updater().create_update_script(tmp_path / "staging").read_text(encoding="mbcs")
    assert "robocopy" in s and "/XD data logs venv" in s and "/XF settings.yaml" in s
    assert "if errorlevel 8" in s and "%errorlevel%" not in s
    assert 'cd /d "' in s

def test_restart_uses_sys_executable_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False); monkeypatch.setattr(sys, "executable", str(tmp_path / "Nama Lain.exe"))
    assert '"' + str(tmp_path / "Nama Lain.exe") + '"' in Updater()._get_restart_command(tmp_path)

def test_checksum_mismatch_raises(tmp_path): ...  # expected_sha256 = "0"*64, download dari path lokal → ValueError
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - Script `.bat` ditulis dengan `encoding="mbcs"`. Isinya: tunggu PID, `taskkill /F /T`, lalu `robocopy "<staging>" "<base_dir>" /E /XD data logs venv /XF settings.yaml`, lalu `if errorlevel 8` → pesan gagal, lalu `cd /d "<base_dir>"` dan perintah restart.
  - Saat source mode, restart memakai `start "" "<base_dir>\run.bat"`.
  - PowerShell dan `tar` tidak dipakai lagi.
  - Di `app.py`, `update_thread` memanggil `perform_update`. Jika True, `self.after(0, self._shutdown_for_update)`.
  - Tombol update di-disable di awal `start_update_process`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(updater): verify, stage and preserve user files during update`.

### Task 3: `version_main` selalu integer atau auto (BRW-1, BRW-3)

**Files:**
- Modify: `src/core/config.py:39-125`, `src/gui/app.py:1730-1793`, `src/core/browser_controller.py:192-198,242-248`, `config/settings.yaml.example:16`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `normalize_version_main(value) -> Optional[int]` di `src/core/config.py`.
  - `None`, `""`, dan `"auto"` (case-insensitive) → `None`.
  - `144`, `"144"`, `" 144 "`, dan `144.0` → `144`.
  - Nilai lain → `None` + `log.warning`.
- `Config.load_config` menormalkan `browser.version_main` setelah merge.
- Default `browser.version_main` menjadi `None` (auto-detect oleh uc).

- [ ] **Step 1: Test gagal**

```python
@pytest.mark.parametrize("raw,expected", [(None,None),("",None),("auto",None),(144,144),("144",144),(" 144 ",144),(144.0,144),("abc",None)])
def test_normalize_version_main(raw, expected):
    assert normalize_version_main(raw) == expected

def test_legacy_string_version_main_is_loaded_as_int(tmp_path, monkeypatch):  # Review Focus 1
    (tmp_path/"config").mkdir(); (tmp_path/"config/settings.yaml").write_text("browser:\n  version_main: '144'\n")
    monkeypatch.setattr(Config, "get_executable_dir", lambda self: tmp_path)
    c = Config(); c.load_config()
    assert c.get("browser.version_main") == 144
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - `save_settings`: input kosong → `None`. Input non-numerik → `self.notifications.error("Versi Chrome harus angka atau kosong (auto)")` lalu return tanpa menyimpan. Selain itu simpan `int`.
  - `browser_controller` meneruskan `normalize_version_main(config.get(...))`.
  - Example config: `version_main: null  # kosong = deteksi otomatis`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(config): store browser.version_main as int or auto`.

### Task 4: Launch undetected-chromedriver berhasil dan folder download terpusat (BRW-2, BRW-5, DL-1 bagian launch)

**Files:**
- Modify: `src/core/browser_controller.py:48-260,782-792`, `src/actions/download_pdf.py:40-60`, `src/actions/download_xlsx.py:60-75`, `src/actions/download_xml_monitoring.py:57-96`, `src/actions/cek_import_coretax.py:333+`
- Test: `tests/test_browser_controller.py`

**Interfaces:**
- Consumes: `normalize_version_main` (Task 3), `get_app_dir()` (Task 17). Jika Task 17 belum selesai, buat `src/utils/paths.py` di task ini dengan `get_app_dir() -> Path`: folder exe saat frozen, root repo saat source.
- Produces:
  - `BrowserController._build_options(headless: bool) -> uc.ChromeOptions`. Objek baru setiap percobaan launch. Tanpa `excludeSwitches` dan `useAutomationExtension`. Prefs download → `get_app_dir()/"data"/"pdf"`.
  - `BrowserController.set_download_dir(path: Path) -> bool`. Membuat folder lalu menjalankan `execute_cdp_cmd("Page.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(path.resolve())})`. Return False jika driver None atau CDP error.
  - `close()` meng-set `self.driver = None` dan `self.is_running = False`.

- [ ] **Step 1: Test gagal**

```python
def test_build_options_is_uc_compatible():
    opts = BrowserController()._build_options(headless=True)
    assert isinstance(opts, uc.ChromeOptions)
    assert "excludeSwitches" not in opts.experimental_options and "useAutomationExtension" not in opts.experimental_options
    assert any(a.startswith("--headless") for a in opts.arguments)
    assert opts.experimental_options["prefs"]["download.default_directory"].endswith(str(Path("data/pdf")))

def test_each_attempt_gets_fresh_options():
    bc = BrowserController(); assert bc._build_options(False) is not bc._build_options(False)

def test_set_download_dir_calls_cdp(tmp_path):
    bc = BrowserController(); bc.driver = MagicMock()
    assert bc.set_download_dir(tmp_path / "xlsx") is True
    bc.driver.execute_cdp_cmd.assert_called_once_with("Page.setDownloadBehavior", {"behavior": "allow", "downloadPath": str((tmp_path/"xlsx").resolve())})

def test_close_clears_driver():
    bc = BrowserController(); bc.driver = MagicMock(); bc.close(); assert bc.driver is None
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - `launch()` memanggil `_build_options` terpisah untuk masing-masing dari tiga percobaan.
  - Ganti kode CDP per-action dengan `self.browser_controller.set_download_dir(<dir action>)` di awal `execute()` (atau `download_pdf()` untuk Cek Import). Folder: PDF → `data/pdf`, XLSX dan XML Monitoring → `data/xlsx`, keduanya di bawah `get_app_dir()`.
- [ ] **Step 4:** Run → PASS. Manual: `python main.py` → Launch Browser. Log harus menunjukkan `✓ Browser launched with undetected_chromedriver`, tanpa `unrecognized chrome option`, dan hanya ada satu jendela Chrome.
- [ ] **Step 5:** Commit `fix(browser): make undetected-chromedriver launch work and centralise download dir`.

### Task 5: Pesan error di lambda tidak hilang (GUI-1)

**Files:**
- Modify: `src/gui/app.py:780-781,1977-1982,2708-2724,2781-2789`
- Test: `tests/test_no_late_exception_capture.py`

- [ ] **Step 1: Test gagal.** Test berbasis AST ini mencegah pola yang sama terulang di mana pun.

```python
def test_no_lambda_captures_except_variable():
    offenders = []
    for py in Path("src").rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.name):
            for lam in (n for n in ast.walk(h) if isinstance(n, ast.Lambda)):
                if any(isinstance(x, ast.Name) and x.id == h.name for x in ast.walk(lam.body)):
                    offenders.append(f"{py}:{lam.lineno}")
    assert offenders == []
```

- [ ] **Step 2:** Run → FAIL. Test ini mendaftar lokasi-lokasi yang bermasalah.
- [ ] **Step 3:** Di setiap lokasi, ikat pesan error dulu: `msg = str(e)`, lalu `lambda m=msg: ...`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(gui): bind exception messages before scheduling UI callbacks`.

---

## Fase 2 — Integritas data

### Task 6: Pembacaan Excel sebagai teks (DATA-1, DATA-2, DATA-4 sebagian, DATA-6)

**Files:**
- Create: `src/utils/excel_io.py`
- Modify:
  - `src/utils/data_handler.py:181-247`
  - `src/actions/cek_import_coretax.py:125-189`
  - `src/gui/app.py:1198-1274`
  - `src/actions/download_xlsx.py:~455`
  - `src/actions/download_xml_monitoring.py:~763`
- Test: `tests/test_excel_io.py`, `tests/test_data_handler.py`

**Interfaces:**
- Produces:
  - `read_excel_text(path, **kwargs) -> pd.DataFrame`, yaitu `pd.read_excel(path, dtype=str, keep_default_na=False, **kwargs)`.
  - `cell_to_text(value) -> str`, dengan aturan:
    - `None` atau NaN → `""`
    - float bernilai bulat → `str(int(v))`
    - `datetime`/`Timestamp` → `"%Y-%m-%d"`
    - string `"YYYY-MM-DD 00:00:00"` → `"YYYY-MM-DD"`
    - lainnya → `str(v).strip()`
- Nama file merged: `{prefix}_{YYYY-MM-DD_HHMMSS}_merged.xlsx`.

- [ ] **Step 1: Test gagal** (Review Focus 2)

```python
@pytest.mark.parametrize("raw,expected", [(None,""),(float("nan"),""),(12345.0,"12345"),("  0012 ","0012"),
    (pd.Timestamp("2025-01-15"),"2025-01-15"),("2025-01-15 00:00:00","2025-01-15")])
def test_cell_to_text(raw, expected): assert cell_to_text(raw) == expected

def test_merge_preserves_identifiers(tmp_path):
    # buat 2 xlsx via openpyxl: kolom "NPWP Pembeli / Identitas lainnya"="0012345678901234" (teks),
    # "Nomor Faktur Pajak"="04002500012345678" dan satu baris kosong
    out = DataHandler().merge_xlsx_files([a, b], "m.xlsx")
    df = pd.read_excel(out, dtype=str)
    assert "'0012345678901234" in df["NPWP Pembeli / Identitas lainnya"].tolist()
    assert "'04002500012345678" in df["Nomor Faktur Pajak"].tolist()

def test_merge_trims_string_columns(tmp_path): ...  # "  PT A  " → "PT A"
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - `merge_xlsx_files` memakai `read_excel_text`, dan trim dilakukan untuk kolom yang lolos `pd.api.types.is_string_dtype`.
  - `cek_import_coretax._parse_file` dan preview di `app.py` memakai `read_excel_text` + `cell_to_text` untuk referensi.
  - Pemanggil merge memakai format nama baru.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(data): read Excel identifiers as text`.

### Task 7: Rename PDF offline hanya pada kecocokan pasti (DATA-3, DATA-4, DATA-5)

**Files:**
- Modify: `src/actions/offline_bulk_rename_pdf.py:127-280,283-400,450-478`
- Test: `tests/test_offline_rename.py`

**Interfaces:**
- Consumes: `read_excel_text`, `cell_to_text` (Task 6).
- Produces:
  - `match_faktur_keys(nomor_from_file: str, keys: Iterable[str]) -> list[str]` (level modul). Hanya mempertimbangkan segmen yang semuanya digit dengan panjang 16 atau 17. Cocok jika sama persis, atau sama setelah `lstrip("0")`.
  - `_rename_file(...) -> Optional[Path]`, yang mengembalikan path akhir sebenarnya.
  - Status baru `"Ambiguous"` jika ada lebih dari 1 kecocokan. File itu tidak di-rename.

- [ ] **Step 1: Test gagal**

```python
KEYS = ["04002500012345678", "04002500012345679"]
def test_exact_match(): assert match_faktur_keys("04002500012345678", KEYS) == ["04002500012345678"]
def test_leading_zero_match(): assert match_faktur_keys("4002500012345678", KEYS) == ["04002500012345678"]
@pytest.mark.parametrize("seg", ["", "01", "copy", "0400250001234567890"])
def test_rejects_short_or_garbage(seg): assert match_faktur_keys(seg, KEYS) == []
def test_collision_suffix_does_not_stack(tmp_path): ...  # tiga file ke nama sama → x.pdf, x_1.pdf, x_2.pdf; nilai return = path final
def test_date_cell_has_no_time_component(tmp_path): ...  # Excel dengan sel tanggal → nama file memuat "2025-01-15", tidak memuat "00_00_00"
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi:
  - Ganti blok pencocokan substring di `_process_single_pdf` dengan `match_faktur_keys`.
  - `_parse_file` memakai `read_excel_text`/`cell_to_text`. Hapus trik `.replace(".", "")` pada angka.
  - Pada `_rename_file`, base name dihitung sekali di luar loop suffix.
  - Pesan sukses memakai path yang dikembalikan `_rename_file`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(rename): match faktur numbers exactly and keep names stable`.

### Task 8: Pembersihan NIK/NPWP tidak lagi memalsukan data (NIK-6)

**Files:**
- Modify: `src/actions/cek_nik_npwp.py:1505-1636`, `src/gui/app.py:1880-1960`
- Test: `tests/test_nik_cleaning.py`

**Interfaces:**
- Produces:
  - `clean_nik_data(raw) -> str` dan `clean_npwp_data(raw) -> str` mengembalikan string **digit saja** tanpa pemotongan. Hasilnya bisa saja panjangnya salah, dan `validate_*` yang akan menolaknya.
  - Zero-padding hanya jika `raw` bertipe `int`/`float` (nol di depan hilang karena Excel):
    - NIK dengan 15 digit → 16 digit;
    - NPWP dengan 14 digit → 15 digit.
- Import Excel: baris yang hasil cleaning-nya kosong dihitung sebagai error, bukan dibuang diam-diam. Baris yang formatnya tidak valid masuk dengan status `"Invalid"`.

- [ ] **Step 1: Test gagal**

```python
def test_nik_not_truncated(): assert CekNikNpwpAction.clean_nik_data("32012345678901234") == "32012345678901234"
def test_nik_short_string_not_padded(): assert CekNikNpwpAction.clean_nik_data("1234567890") == "1234567890"
def test_nik_numeric_lost_zero_padded(): assert CekNikNpwpAction.clean_nik_data(123456789012345) == "0123456789012345"
def test_nik_separators_removed(): assert CekNikNpwpAction.clean_nik_data("3201-2345 6789.0123") == "3201234567890123"
def test_npwp_numeric_14_padded(): assert CekNikNpwpAction.clean_npwp_data(12345678901234) == "012345678901234"
def test_npwp_not_truncated(): assert CekNikNpwpAction.clean_npwp_data("12345678901234567") == "12345678901234567"
def test_invalid_after_clean_fails_validation(): assert CekNikNpwpAction.validate_nik(CekNikNpwpAction.clean_nik_data("1234567890")) is False
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. Di `import_excel`, setiap baris diberi status `"Pending"` jika formatnya valid, atau `"Invalid"` jika tidak. Pesan ringkasan menyebut jumlah baris yang formatnya invalid.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(nik): stop padding/truncating identifiers into different numbers`.

### Task 9: Validasi NIK online yang akurat (NIK-1, NIK-3, NIK-4, NIK-5, GUI-7 bagian retry)

**Files:**
- Modify: `src/actions/cek_nik_npwp.py:30-200,352-600,800-860,1066-1390`, `src/actions/base_action.py`, `src/gui/app.py:2031-2050` (tag warna status)
- Test: `tests/test_nik_validation.py`

**Interfaces:**
- Produces:
  - `NameFieldStable(locator: tuple, stable_for: float = 0.3, clock: Callable[[], float] = time.monotonic)`: callable `(driver) -> str | False`. Mengembalikan nilai non-kosong yang **sama** dan teramati terus-menerus selama ≥ `stable_for` detik. Menggantikan pembanding "≠ nilai lama". Field Nama sudah dikosongkan sebelum setiap input, jadi yang dibandingkan adalah `""`. Pastikan `_clear_all_fields()` dipanggil sebelum input. Tambahkan pemanggilannya jika belum ada.
  - `BaseAction.no_implicit_wait()`: context manager yang memanggil `driver.implicitly_wait(0)` lalu memulihkan ke `10` di `finally`. Dipakai di semua wait eksplisit pendek di `cek_nik_npwp.py` (popup, tombol reject, `_clear_name_field`, `_verify_field_state`) dan probe clear-icon di `cek_import_coretax.py:246`.
  - `validate_id_on_website(id_number, previous_name=None, max_retries=2) -> tuple[str, Optional[str]]`. Status yang mungkin:
    - `"Valid"`, dengan nama;
    - `"Invalid"`, hanya jika popup "tidak ditemukan" terdeteksi;
    - `"Error"`, untuk timeout, field tidak ditemukan, atau exception;
    - `"Stopped"`, jika `is_stop_requested()` di awal retry atau sebelum sleep.
  - `execute()`:
    - `"Error"` → `item["status"] = "Error"`, `nama` lama dipertahankan.
    - 5 `"Error"` berturut-turut → berhenti dengan `update_progress("Dihentikan: 5 error berturut-turut, cek sesi login", …)` dan return False.
    - `"Stopped"` → break tanpa mengubah item.
    - Baris berstatus `"Error"` diproses ulang pada run berikutnya. Hanya `"Valid"` yang dilewati.

- [ ] **Step 1: Test gagal**

```python
def test_same_name_twice_is_detected():  # NIK-1
    clock = FakeClock(); drv = fake_driver_with_name_sequence(["", "BUDI", "BUDI", "BUDI"], clock)
    cond = NameFieldStable(("id","name"), stable_for=0.3, clock=clock)
    results = [cond(drv) for _ in range(4)]   # clock maju 0.15 per panggilan
    assert results[-1] == "BUDI"

def test_stability_with_fast_polling():  # NIK-3: poll 0.1s tetap sukses
    ...; assert any(r == "BUDI" for r in results)

def test_changing_value_is_not_stable():  # "B"→"BU"→"BUDI" tidak boleh mengembalikan "B"/"BU"
    ...

def test_no_implicit_wait_restores(fake_driver):
    a = CekNikNpwpAction(...); 
    with a.no_implicit_wait(): pass
    assert [c.args[0] for c in fake_driver.implicitly_wait.call_args_list] == [0, 10]

def test_error_keeps_existing_name_and_aborts_after_5(monkeypatch):
    rows = [{"nik": "3201234567890123", "npwp": "", "status": "Pending", "nama": "LAMA"} for _ in range(6)]
    monkeypatch.setattr(CekNikNpwpAction, "validate_id_on_website", lambda self, *a, **k: ("Error", None))
    ok = action_for(rows).execute()
    assert ok is False and rows[0]["status"] == "Error" and rows[0]["nama"] == "LAMA" and rows[5]["status"] == "Pending"

def test_stop_during_retry_leaves_row_untouched(monkeypatch): ...  # Review Focus 5: return ("Stopped", None) → status tetap "Pending"
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. `FieldValueChanged` lama dan cabang stale-data yang mati (`~1328`) dihapus. Tabel GUI memberi tag atau warna untuk status `"Error"` dengan pola yang sama seperti `"Invalid"`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(nik): reliable name detection, error status and responsive stop`.

### Task 10: Entri NIK manual dan export (NIK-2)

**Files:**
- Modify: `src/actions/cek_nik_npwp.py` (static helpers), `src/gui/app.py:1991-2030,2052-2157`
- Test: `tests/test_nik_entries.py`

**Interfaces:**
- Consumes: `clean_nik_data`, `clean_npwp_data` (Task 8).
- Produces:
  - `CekNikNpwpAction.build_entry(nik_raw, npwp_raw) -> Optional[dict]`. Mengembalikan `{"nik", "npwp", "status", "nama": ""}`:
    - `None` jika keduanya kosong;
    - status `"Pending"` jika minimal satu ID formatnya valid dan tidak ada yang invalid;
    - selain itu `"Invalid"`.
  - `CekNikNpwpAction.to_export_frame(rows: list[dict]) -> pd.DataFrame` dengan kolom tetap `["nik", "npwp", "nama", "status"]` (`reindex` + `fill_value=""`).
- `add_nik_npwp` dan `import_excel` memakai `build_entry`. `export_to_xlsx` memakai `to_export_frame`.

- [ ] **Step 1: Test gagal**

```python
def test_manual_valid_format_is_pending():
    assert CekNikNpwpAction.build_entry("3201234567890123", "012345678901234")["status"] == "Pending"
def test_entry_has_nama_key(): assert CekNikNpwpAction.build_entry("3201234567890123", "")["nama"] == ""
def test_export_without_nama_key():
    df = CekNikNpwpAction.to_export_frame([{"nik": "1", "npwp": "", "status": "Pending"}])
    assert list(df.columns) == ["nik", "npwp", "nama", "status"]
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. Import Excel memakai `str(col)` untuk header numerik (GUI-9). Nama kolom di-resolve sekali di luar loop baris.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(nik): manual entries go through online validation`.

### Task 11: Get Data jalur HTML mengikuti filter dan pagination (DL-2, DL-3, DL-8)

**Files:**
- Modify:
  - `src/actions/get_data.py:46-125,183-250,450-490,965-1021`
  - `src/actions/base_action.py:71-81`
  - `src/core/browser_controller.py:553-680`
- Test: `tests/test_get_data.py`, `tests/test_get_data_fallback.py`

**Interfaces:**
- Produces:
  - `BaseAction.update_progress` meng-clamp persentase ke `0..100`. Ini berlaku untuk semua action.
  - `GetDataAction.execute_with_html_extraction() -> bool`, dengan urutan:
    1. `_select_tahun_pajak()` dan `_select_masa_pajak()`, jika diisi. Jika salah satunya False, return False.
    2. Loop: `extract_table_data` → `_click_next_page()`, sampai False atau stop.
    3. De-dupe baris (tuple item yang berurutan).
    4. Simpan dengan `_generate_filename()`.
  - `extract_table_data`: header kosong → `f"Column_{i}"`.
  - `BrowserController.clear_network_responses()` juga memanggil `clear_request_history()`.
  - Interceptor menyimpan URL yang mengandung `invoice` dan `/list`, sehingga endpoint retur ikut tersimpan.
  - Di jalur network, filter halaman 1 selalu diterapkan. Log `response_json.keys()` dijaga dengan `isinstance(..., dict)`.

- [ ] **Step 1: Test gagal**

```python
def test_progress_is_clamped():
    a = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock()); seen = []
    a.set_progress_callback(lambda m, p: seen.append(p)); a.update_progress("x", 150); a.update_progress("y", -5)
    assert seen == [100, 0]

def test_html_path_paginates_and_dedupes():
    a = html_action(pages=[[{"A":"1"},{"A":"2"}], [{"A":"2"},{"A":"3"}]], filters_ok=True)
    assert a.execute_with_html_extraction() is True
    assert a.data_handler.save_json.call_args.args[0] == [{"A":"1"},{"A":"2"},{"A":"3"}]
    assert a.data_handler.save_json.call_args.args[1] == a._generate_filename()

def test_html_path_fails_when_filter_fails():
    assert html_action(pages=[[{"A":"1"}]], filters_ok=False).execute_with_html_extraction() is False

def test_clear_network_responses_clears_history():
    bc = BrowserController(); bc.driver = MagicMock(); bc.clear_network_responses()
    # driver.requests dihapus (del) → cek via PropertyMock / spy
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. Perbarui `test_get_data_fallback.py` dari Task 0 agar men-stub filter dan pagination.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(get-data): apply period filter, paginate and dedupe in HTML extraction`.

---

## Fase 3 — Action download

### Task 12: Helper deteksi file download dan perbaikan XML Monitoring (DL-1, DL-4, DL-7)

**Files:**
- Create: `src/utils/download_watch.py`
- Modify: `src/actions/download_xml_monitoring.py:57-100,170-190,330-500,560-700,760-770`
- Test: `tests/test_download_watch.py`, `tests/test_download_xml_monitoring.py`

**Interfaces:**
- Produces:
  - `list_completed_files(directory: Path, suffix: str) -> set[Path]`. Mengabaikan `~$*`, `*.crdownload`, `*.tmp`, dan file berukuran 0.
  - `wait_for_new_file(directory: Path, suffix: str, before: set[Path], timeout: float, should_stop: Callable[[], bool], poll: float = 0.5) -> Optional[Path]`. Mengembalikan file baru yang paling tua, atau None jika timeout atau stop.
  - `wait_for_partials_to_settle(directory: Path, timeout: float) -> None`. Menunggu sampai tidak ada `*.crdownload`.
- XML Monitoring:
  - `execute()` memanggil `set_download_dir(xlsx_dir)` (Task 4).
  - Selector `:contains` dihapus.
  - Setiap jalur error di loop halaman membuat `_process_xml_monitoring_pages` return False.
  - Merge dijalankan di `finally` jika ada ≥ 1 file, termasuk saat Stop.
  - Kegagalan filter atau navigasi → return False.

- [ ] **Step 1: Test gagal**

```python
def test_ignores_lock_and_partial_files(tmp_path):
    for n in ["a.xlsx", "~$a.xlsx", "b.xlsx.crdownload"]: (tmp_path/n).write_bytes(b"x")
    assert list_completed_files(tmp_path, ".xlsx") == {tmp_path/"a.xlsx"}

def test_wait_for_new_file_detects_by_set_diff(tmp_path): ...  # before={a}, thread menulis b setelah 0.3s → returns b

def test_wait_for_new_file_honours_stop(tmp_path):  # Review Focus 5
    t = time.monotonic(); assert wait_for_new_file(tmp_path, ".pdf", set(), 30, lambda: True, poll=0.1) is None
    assert time.monotonic() - t < 1

def test_xml_monitoring_reports_failure_on_download_timeout(monkeypatch): ...  # stub wait → None; execute() is False

def test_xml_monitoring_merges_on_stop(monkeypatch): ...  # 1 file terunduh lalu stop → merge_xlsx_files dipanggil
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. `_wait_for_new_file` lama diganti dengan `wait_for_new_file`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(xml-monitoring): correct download dir, detection and failure reporting`.

### Task 13: Download PDF dan XLSX memakai deteksi berbasis snapshot (DL-5, DL-7)

**Files:**
- Modify:
  - `src/actions/download_pdf.py:60-160,330-400,600-760`
  - `src/actions/download_xlsx.py:110-170,320-340`
- Test: `tests/test_download_pdf.py`

**Interfaces:**
- Consumes: `list_completed_files`, `wait_for_new_file`, `wait_for_partials_to_settle` (Task 12), `set_download_dir` (Task 4).
- Perilaku:
  - Sebelum setiap klik baris: `wait_for_partials_to_settle(dir, 15)`, lalu `before = list_completed_files(dir, ".pdf")`.
  - File yang muncul dari baris yang timeout sebelumnya ikut masuk `before`, sehingga tidak dipakai untuk baris berikutnya. File itu di-log sebagai "file yatim".
  - Mode manual:
    - JS menyimpan klik ke array `window._clickQueue` (bukan satu slot).
    - Snapshot `known_files` diperbarui di setiap iterasi poll sebelum klik dibaca.
  - Selector `'a[href*".pdf"]'` diganti `'a[href*=".pdf"]'`.
  - Kegagalan filter atau navigasi → return False (PDF dan XLSX).

- [ ] **Step 1: Test gagal**

```python
def test_late_file_not_attributed_to_next_row(tmp_path, monkeypatch):
    # baris 5 timeout; saat baris 6 menunggu, file baris 5 selesai lebih dulu lalu file baris 6
    # → file baris 6 yang di-rename dengan referensi baris 6
    ...

def test_no_invalid_css_selectors_in_actions():
    src = "".join(p.read_text(encoding="utf-8") for p in Path("src/actions").glob("*.py"))
    assert 'a[href*".pdf"]' not in src and ":contains(" not in src

def test_filter_failure_aborts(monkeypatch): ...  # _set_filter → False ⇒ execute() is False, tidak ada klik download
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(downloads): snapshot-based file detection and fatal filter errors`.

### Task 14: Detail data dan Cek Import (DL-6, DL-9, GUI-7 bagian detail)

**Files:**
- Modify: `src/actions/get_detail_data.py:75-200`, `src/actions/cek_import_coretax.py:60-120`
- Test: `tests/test_detail_and_import.py`

**Interfaces:**
- `get_detail_data`:
  - JS ekstraksi membaca `.value` jika node-nya `INPUT` atau `TEXTAREA`.
  - Label dipasangkan dengan kontrol di dalam container field yang sama, tidak lagi berdasarkan indeks dua NodeList.
  - Loop baris: cek `is_stop_requested()` di setiap iterasi, dan tombol di-query ulang per indeks.
- `cek_import_coretax.execute`: halaman pertama kosong → `break`, bukan `return True`, sehingga post-processing "Not Found" tetap jalan.

- [ ] **Step 1: Test gagal**

```python
def test_detail_loop_honours_stop(monkeypatch): ...  # stop di-set setelah baris 1 → hanya 1 detail dibuka
def test_import_empty_first_page_marks_not_found(monkeypatch):
    a = import_action(items=[{"referensi": "R1", "status": "Pending"}]); a._scan_table_rows = lambda: []
    a.execute(); assert a.items[0]["status"] == "Not Found"
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. Perubahan JS diverifikasi manual di Task 22.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(actions): detail input values, stop handling, empty import page`.

---

## Fase 4 — GUI, konfigurasi, infrastruktur

### Task 15: Satu proses aktif di satu waktu (GUI-2, GUI-4, GUI-5, GUI-7, GUI-8)

**Files:**
- Modify: `src/gui/app.py` (start/stop di keempat tab, `_launch_browser_generic`, `_set_browser_buttons_state`, `_update_ui_after_browser_change`, `on_closing`, `run_xml_parsing`), `src/actions/offline_bulk_rename_pdf.py:57`
- Test: `tests/test_offline_rename.py` (tambahan), verifikasi manual

**Interfaces:**
- Produces di `CoreTaxAutoGUI`:
  - `self.active_task: Optional[str]` (`"coretax"`, `"nik"`, `"import"`, atau `"offline"`).
  - `_begin_task(name: str) -> bool`. Return False dan memanggil `notifications.warning("Proses lain masih berjalan")` jika sedang sibuk.
  - `_end_task() -> None`.
  - `_request_stop_current() -> None`, yang memanggil `self.current_action.set_stop_flag(True)`.
  - `self.browser_launching: bool`, yang menolak launch kedua. Semua tombol launch, termasuk `launch_import_btn`, di-disable selama launch.
- `OfflineBulkRenamePDFAction.set_stop_flag(stop: bool)` menjadi alias `request_stop()`.
- Action dibuat **sebelum** thread dijalankan, sehingga Stop yang ditekan segera setelah Start tetap tercatat.
- Saat validasi NIK berjalan, tombol Tambah, Import, dan Clear di-disable, dan action menerima `list(self.nik_npwp_data)`.
- Hapus definisi pertama `_update_ui_after_browser_change` (`~1286`). Definisi yang tersisa tidak men-disable start import saat mode offline.
- `on_closing` memanggil `_request_stop_current()`. Thread parse XML dijadikan `daemon=True`.

- [ ] **Step 1: Test gagal:** `test_offline_action_supports_set_stop_flag`: `a.set_stop_flag(True); assert a.is_stop_requested()`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces.
- [ ] **Step 4:** Run → PASS. Lalu verifikasi manual:
  1. Saat validasi NIK berjalan, tekan Start di tab CoreTax → muncul peringatan, dan validasi NIK tetap berjalan.
  2. Klik dua kali tombol Launch (tab berbeda) dengan cepat → hanya satu Chrome.
  3. Mode offline tanpa browser → tombol Start tetap aktif.
- [ ] **Step 5:** Commit `fix(gui): single active task guard and launch guard`.

### Task 16: Update widget hanya dari UI thread dan perbaikan GUI kecil (GUI-3, GUI-9)

**Files:**
- Modify: `src/gui/app.py` (lokasi yang didaftar di GUI-3; `export_import_results:1513`; `save_settings` password)
- Test: `tests/test_gui_thread_safety.py`

**Interfaces:**
- Produces:
  - `CoreTaxAutoGUI._ui(func, *args, **kwargs) -> None`, yaitu `self.after(0, lambda: func(*args, **kwargs))`.
  - `CoreTaxAutoGUI._threadsafe_progress(message: str, percentage: int) -> None`. Inilah yang diberikan ke `set_progress_callback` di semua tab.
- Di semua worker thread, panggilan `.configure`, `add_log`, `refresh_*_table`, `update_*_status`, dan `status_callback` dibungkus `_ui(...)`.
- `export_import_results` dibungkus try/except + `notifications.error`.
- Password tidak lagi di-`strip()`.

- [ ] **Step 1: Test gagal:** `test_threadsafe_progress_uses_after`. Buat instance via `CoreTaxAutoGUI.__new__`, set `after = MagicMock()`, panggil `_threadsafe_progress("x", 5)`, lalu `after.assert_called_once()`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces.
- [ ] **Step 4:** Run → PASS. Manual: jalankan validasi NIK 20 baris dan Download XLSX. Pastikan tidak ada `TclError` di console atau log.
- [ ] **Step 5:** Commit `fix(gui): marshal widget updates to the UI thread`.

### Task 17: Path app dan penyimpanan config yang konsisten (GUI-6, CFG-1, CFG-2, path data)

**Files:**
- Create/Modify: `src/utils/paths.py` (buat jika belum ada dari Task 4)
- Modify:
  - `src/core/config.py`
  - `src/utils/data_handler.py:15-25`
  - `src/utils/logger.py:21-30`
  - `src/core/browser_controller.py`
  - `src/gui/app.py:1680-1793`
  - `config/settings.yaml.example`
- Test: `tests/test_paths_and_config.py`

**Interfaces:**
- Produces:
  - `get_app_dir() -> Path`.
  - `Config.settings_path() -> Path` = `get_app_dir()/"config"/"settings.yaml"`.
  - `Config.save() -> Path`, yang melakukan mkdir lalu `yaml.safe_dump(self._config, sort_keys=False, allow_unicode=True)`.
  - `_recursive_update` melewati nilai `None` dan tidak menimpa dict default dengan non-dict.
- `DataHandler` memakai `get_app_dir()/"data"`. `add_new_account` dan `save_settings` memakai `config.save()` dalam try/except + notifikasi.
- Example config:
  - blok `credentials:` dihapus dan diganti `coretax.accounts` / `selected_account`;
  - ditambah template `update.mode: r2` dan `update.r2.{public_custom_domain,endpoint_url,bucket_name,access_key,secret_key}`;
  - `download_path` dan `log_level` dihapus.

- [ ] **Step 1: Test gagal** (Review Focus 4)

```python
def test_save_goes_to_app_dir_not_cwd(tmp_path, monkeypatch):
    app = tmp_path/"app"; other = tmp_path/"other"; other.mkdir()
    monkeypatch.setattr("src.utils.paths.get_app_dir", lambda: app); monkeypatch.chdir(other)
    p = Config().save(); assert p == app/"config"/"settings.yaml" and p.exists() and not (other/"config").exists()

def test_data_handler_uses_app_dir(tmp_path, monkeypatch): ...  # chdir ke folder lain → json_dir di bawah app/data/json

def test_empty_yaml_section_keeps_defaults(tmp_path, monkeypatch):  # "update:\n" → config.get("update.mode") == "r2"
    ...
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. Tiga fungsi `get_executable_dir` yang duplikat (config, logger, updater) diarahkan ke `get_app_dir`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(config): resolve settings, data and logs from the app directory`.

### Task 18: Notifikasi (GUI-10)

**Files:**
- Modify: `src/gui/notifications/overlay_component.py:50-60,200-210`, `src/gui/notifications/alert_manager.py:200-260`
- Test: `tests/test_notifications.py`

**Interfaces:**
- `OverlayComponent` menyimpan funcid dari `bind("<Configure>", …, add="+")`. `destroy()` memanggil `unbind("<Configure>", funcid)`.
- `AlertManager._dismiss_overlay` memanggil `destroy()` setelah animasi.
- `_is_showing` tetap True selama masih ada alert di antrean yang terjadwal tampil.
- Exception dari callback di-log dengan `log.opt(exception=True).error(...)`.

- [ ] **Step 1: Test gagal:** dengan `tk.Tk()` tersembunyi (lewati test via `pytest.skip` jika Tk tidak tersedia), tampilkan lalu tutup 5 alert berturut-turut, kemudian assert jumlah binding `<Configure>` pada root kembali seperti semula.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(notifications): destroy overlays and serialise alerts`.

### Task 19: Logging (LOG-1, LOG-2)

**Files:**
- Modify: `src/utils/logger.py`, `main.py`, semua pemakaian `exc_info=True` di `src/` (cari dengan grep)
- Test: `tests/test_logger.py`

**Interfaces:**
- `setup()` memanggil `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` jika atributnya ada, sebelum `logger.add`.
- `set_level(level: str) -> None` dipanggil dari `main.py` setelah config dimuat, dengan nilai `config.get("app.log_level", "INFO")`.
- `log.error(..., exc_info=True)` diganti `log.opt(exception=True).error(...)`.

- [ ] **Step 1: Test gagal**

```python
def test_unicode_log_through_pipe():
    r = subprocess.run([sys.executable, "-c", "from src.utils.logger import log; log.info('✓ ok ❌')"],
                       capture_output=True, cwd=ROOT)
    assert b"Logging error" not in r.stderr

def test_no_exc_info_kwarg_in_src():
    assert not [p for p in Path("src").rglob("*.py") if "exc_info=True" in p.read_text(encoding="utf-8")]
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi sesuai Interfaces.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(logging): utf-8 console, real tracebacks, configurable level`.

### Task 20: Proxy dan probe versi Chrome (BRW-4, BRW-5)

**Files:**
- Modify: `src/core/proxy_manager.py:65-140,175-207`, `src/core/browser_controller.py:160-174,477-540`
- Test: `tests/test_proxy.py`

**Interfaces:**
- `ProxyManager.proxy_url(proxy: str) -> str`:
  - `ip:port` → `http://ip:port`;
  - `ip:port:user:pass` → `http://user:pass@ip:port`, dengan kredensial di-`quote`.
- `test_proxy` memakai `proxy_url`.
- `_build_options` (Task 4) menambahkan `--proxy-server=http://ip:port` jika proxy tanpa auth. Untuk proxy ber-auth: `log.warning("Proxy dengan autentikasi tidak didukung mode undetected; launch tanpa proxy")`, dan proxy **tidak** dites sama sekali.
- Panggilan `subprocess` untuk `reg`/`powershell` memakai `creationflags=subprocess.CREATE_NO_WINDOW` (Windows saja).

- [ ] **Step 1: Test gagal**

```python
def test_proxy_url_plain(): assert ProxyManager().proxy_url("1.2.3.4:8080") == "http://1.2.3.4:8080"
def test_proxy_url_auth(): assert ProxyManager().proxy_url("1.2.3.4:8080:u:p@ss") == "http://u:p%40ss@1.2.3.4:8080"
def test_options_include_proxy_server():
    assert "--proxy-server=http://1.2.3.4:8080" in BrowserController()._build_options(False, proxy="1.2.3.4:8080").arguments
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementasi. Signature `_build_options` diperluas menjadi `_build_options(headless: bool, proxy: Optional[str] = None)`. Perbarui pemanggil di Task 4.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `fix(proxy): apply proxy to undetected launch and fix auth URL`.

### Task 21: Setup dan skrip batch (SET-1, SET-2)

**Files:**
- Modify: `setup.bat`, `run.bat`, `check_system.bat`, `requirements.txt` (komentar saja)

- [ ] **Step 1:** Di `setup.bat`, sebelum venv lama dihapus, jalankan `python -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,12) else 1)"`. Jika gagal, tampilkan "Python 3.11 atau 3.12 diperlukan" dan berhenti. Ubah teks "3.8+" di `setup.bat` dan `check_system.bat`.
- [ ] **Step 2:** Ganti `setup_distribution.bat` → `setup.bat` dan `run_distribution.bat` → `run.bat`. Tambahkan `cd /d "%~dp0"` di awal `run.bat` dan `setup.bat`.
- [ ] **Step 3:** Tambahkan komentar di `requirements.txt` di atas `blinker`/`setuptools`: "jangan dinaikkan: selenium-wire 5.1.0 butuh blinker<1.8 dan pkg_resources".
- [ ] **Step 4:** Verifikasi: `findstr /n "distribution 3.8" *.bat` → tidak ada hasil. `setup.bat` dengan Python 3.12 → selesai normal.
- [ ] **Step 5:** Commit `fix(setup): enforce supported Python and fix script names`.

### Task 22: Verifikasi akhir

- [ ] **Step 1:** `venv\Scripts\python -m pytest tests -v` → semua PASS.
- [ ] **Step 2 (manual, dengan login CoreTax sungguhan):** jalankan masing-masing berikut dan catat hasilnya:
  - Launch browser.
  - Get Data JSON, untuk PK masa yang punya lebih dari 1 halaman.
  - Get Detail Data.
  - Download PDF, XLSX, dan XML Monitoring.
  - Cek NIK/NPWP, 10 baris termasuk 2 nama kembar.
  - Cek Import.
  - Offline rename.
  - Save Settings lalu restart.
  - Cek update dengan `--dry-run` di sisi upload.

  Saat menjalankan semua itu, cek juga: tidak ada `Logging error` di console, file berada di `data/` folder app, dan Stop di setiap action berhenti dalam ≤ 2 detik.
- [ ] **Step 3:** Naikkan `__version__` di `src/__init__.py` ke `1.0.17`. Perbarui bagian arsitektur `CLAUDE.md` yang berubah: urutan launch, `set_download_dir`, `get_app_dir`, `Config.save`, dan guard task. Commit.
- [ ] **Step 4:** Gunakan superpowers:finishing-a-development-branch.
