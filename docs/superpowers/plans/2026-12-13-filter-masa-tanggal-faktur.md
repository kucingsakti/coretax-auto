# Masa Pajak Opsional dan Filter Tanggal Faktur Pajak — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Masa Pajak (bulan/tahun) bisa diatur ke "Semua", dan ada filter baru rentang Tanggal Faktur Pajak, untuk semua aksi di tab CoreTax yang memakai filter.

**Architecture:** Modul baru `src/actions/invoice_filters.py` berisi tiga hal:
- nilai filter `InvoiceFilters`;
- logika murni yang bisa diuji tanpa browser;
- `apply_invoice_filters(driver, filters)`, yang mengatur Masa Pajak, Tahun dan Tanggal Faktur di halaman daftar faktur lewat potongan JavaScript kecil (konstanta modul). Setelah itu fungsi ini memverifikasi hasilnya lalu mengklik refresh.

Tiga aksi download dan `GetDataAction` memanggil helper ini untuk menggantikan kode filter yang selama ini tersalin. GUI menyusun `InvoiceFilters` dari input user.

**Tech Stack:** Python 3.12, Selenium (`driver.execute_script`), CustomTkinter, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-filter-masa-tanggal-faktur-design.md`. Bagian "Temuan di CoreTax" di spec memuat semua selector DOM yang dipakai di sini.

## Global Constraints

- Tidak ada dependency baru.
- Tab Cek Import dan `CekImportCoretaxAction` tidak diubah.
- Teks yang dilihat user berbahasa Indonesia. `ActionType.value` dan `TaxType.value` tidak diubah.
- "Semua" berarti filter **dikosongkan** di CoreTax, bukan dibiarkan memakai default. Refresh **selalu** diklik, lewat JavaScript.
- Format tanggal di GUI dan di input CoreTax adalah `dd-mm-yyyy`. Isi `#TaxInvoiceDate` untuk rentang adalah `dd-mm-yyyy - dd-mm-yyyy`.
- Perintah test: `venv\Scripts\python -m pytest <path> -v`. Suite lengkap (255 test saat ini) harus tetap hijau.
- Satu commit per task, dengan trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Multiselect Pajak Masukan sudah berisi default "November, Desember" dan user memilih "Januari".** Hasil akhirnya harus tepat `[Januari]`, bukan tiga bulan. Diuji oleh `test_multiselect_replaces_default_months` (Task 2).
2. **User mengisi hanya tanggal "Sampai".** Filter harus menjadi satu hari di tanggal itu, bukan error. Diuji oleh `test_from_inputs_only_sampai_is_one_day` (Task 1).
3. **Rentang lintas dekade, misalnya 28-12-2029 s.d. 02-01-2030.** Kalender harus berpindah dekade sebelum memilih tahun. Diuji oleh `test_decade_steps` dan `test_date_range_across_decade` (Task 2).
4. **Bulan/tahun diketik bebas di combobox, misalnya "januari" atau "26".** Bulan dinormalisasi tanpa membedakan huruf besar/kecil. Tahun yang bukan 4 digit ditolak sebelum proses dimulai. Diuji oleh `test_from_inputs_normalizes_month_case` dan `test_from_inputs_rejects_bad_year` (Task 1).
5. **Filter gagal diterapkan, misalnya karena CoreTax tidak menyimpan nilai tahun.** Aksi berhenti dengan pesan `ERROR: Gagal menerapkan filter: ...` dan tidak memproses tabel. Diuji oleh `test_verification_mismatch_raises` (Task 2) dan `test_filter_error_aborts_action` (Task 3).

---

### Task 1: Nilai filter `InvoiceFilters` dan logika murni

**Files:**
- Create: `src/actions/invoice_filters.py`
- Test: `tests/test_invoice_filters.py`

**Interfaces:**
- Produces:
  - `BULAN: tuple[str, ...]` berisi "Januari" … "Desember", dan `SEMUA = "Semua"`.
  - `class InvoiceFilterError(Exception)`.
  - `@dataclass(frozen=True) class InvoiceFilters` dengan field `bulan: Optional[str] = None`, `tahun: Optional[str] = None`, `tanggal_dari: Optional[date] = None`, `tanggal_sampai: Optional[date] = None`.
  - `InvoiceFilters.from_inputs(bulan: str, tahun: str, dari_text: str, sampai_text: str) -> InvoiceFilters`, yang melempar `ValueError`.
  - `InvoiceFilters.describe() -> str`.
  - `InvoiceFilters.filename_suffix() -> str`.
  - `InvoiceFilters.expected_date_text() -> str`.
  - `months_to_toggle(selected: Sequence[str], bulan: Optional[str]) -> list[str]`.
  - `decade_steps(visible_years: Sequence[int], year: int) -> int`.

- [ ] **Step 1: Write the failing tests** in `tests/test_invoice_filters.py`

```python
from datetime import date
import pytest
from src.actions.invoice_filters import InvoiceFilters, months_to_toggle, decade_steps

F = InvoiceFilters.from_inputs

def test_from_inputs_semua_and_blank_are_none():
    assert F("Semua", "Semua", "", "  ") == InvoiceFilters()

def test_from_inputs_period_and_range():
    assert F("Desember", "2026", "10-12-2026", "11-12-2026") == InvoiceFilters(
        "Desember", "2026", date(2026, 12, 10), date(2026, 12, 11))

def test_from_inputs_only_dari_is_one_day():
    f = F("Semua", "Semua", "10-12-2026", "")
    assert (f.tanggal_dari, f.tanggal_sampai) == (date(2026, 12, 10), date(2026, 12, 10))

def test_from_inputs_only_sampai_is_one_day():
    f = F("Semua", "Semua", "", "11-12-2026")
    assert (f.tanggal_dari, f.tanggal_sampai) == (date(2026, 12, 11), date(2026, 12, 11))

def test_from_inputs_normalizes_month_case():
    assert F("januari", "2026", "", "").bulan == "Januari"

@pytest.mark.parametrize("text,msg", [
    ("2026-12-10", "Format tanggal '2026-12-10' salah, gunakan dd-mm-yyyy"),
    ("31-02-2026", "Tanggal '31-02-2026' tidak valid"),
])
def test_from_inputs_rejects_bad_dates(text, msg):
    with pytest.raises(ValueError, match=msg):
        F("Semua", "Semua", text, "")

def test_from_inputs_rejects_reversed_range():
    with pytest.raises(ValueError, match="Tanggal Dari tidak boleh setelah tanggal Sampai"):
        F("Semua", "Semua", "12-12-2026", "11-12-2026")

def test_from_inputs_rejects_bad_year():
    with pytest.raises(ValueError, match="Tahun '26' tidak valid"):
        F("Semua", "26", "", "")

def test_from_inputs_rejects_unknown_month():
    with pytest.raises(ValueError, match="Bulan 'Desmber' tidak dikenal"):
        F("Desmber", "2026", "", "")

def test_describe():
    assert InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11)).describe() == \
        "Masa Pajak: Semua 2026 | Tanggal Faktur: 10-12-2026 s.d. 11-12-2026"
    assert InvoiceFilters().describe() == "Masa Pajak: Semua Semua | Tanggal Faktur: Semua"

def test_filename_suffix():
    assert InvoiceFilters("Desember", "2026").filename_suffix() == "_202612"
    assert InvoiceFilters(None, "2026").filename_suffix() == "_202600"
    assert InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).filename_suffix() == "_20261210-20261211"
    assert InvoiceFilters().filename_suffix() == ""

def test_expected_date_text():
    assert InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)).expected_date_text() == "10-12-2026 - 11-12-2026"
    assert InvoiceFilters().expected_date_text() == ""

def test_months_to_toggle():
    assert months_to_toggle(["November", "Desember"], "Januari") == ["November", "Desember", "Januari"]
    assert months_to_toggle(["November", "Desember"], "Desember") == ["November"]
    assert months_to_toggle(["November"], None) == ["November"]
    assert months_to_toggle([], None) == []

def test_decade_steps():
    shown = list(range(2020, 2030))
    assert decade_steps(shown, 2025) == 0
    assert decade_steps(shown, 2030) == 1
    assert decade_steps(shown, 2009) == -2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filters.py -v`
Expected: FAIL dengan `ModuleNotFoundError: No module named 'src.actions.invoice_filters'`.

- [ ] **Step 3: Implement the interfaces above** in `src/actions/invoice_filters.py`

Aturan yang tidak ditentukan oleh test:
- `from_inputs` melakukan `strip()` pada semua input.
- Format tanggal dicek dengan regex `^\d{2}-\d{2}-\d{4}$` sebelum `datetime.strptime(..., "%d-%m-%Y")`. Kegagalan regex menghasilkan pesan "Format ...", sedangkan kegagalan `strptime` menghasilkan pesan "Tanggal ... tidak valid".
- Tahun valid adalah `^\d{4}$`.
- Di `filename_suffix`, kalau hanya `bulan` yang diisi, tahun yang dipakai adalah `datetime.now().year`. Ini mempertahankan perilaku lama `GetDataAction._generate_filename`.
- `decade_steps` menghitung selisih dekade: `year // 10 - min(visible_years) // 10`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filters.py -v`
Expected: semua PASS.

- [ ] **Step 5: Commit**

```bash
git add src/actions/invoice_filters.py tests/test_invoice_filters.py
git commit -m "feat(filters): add InvoiceFilters value object and pure filter logic"
```

---

### Task 2: `apply_invoice_filters` di halaman daftar faktur

**Files:**
- Modify: `src/actions/invoice_filters.py`
- Test: `tests/test_invoice_filters.py`

**Interfaces:**
- Consumes: semua yang dihasilkan Task 1.
- Produces: `apply_invoice_filters(driver, filters: InvoiceFilters, refresh_wait: float = 5.0) -> None`, yang melempar `InvoiceFilterError` dengan pesan Indonesia. Fungsi ini juga mendefinisikan konstanta skrip berikut. Test memalsukan driver dengan mencocokkan `execute_script(script, *args)` terhadap konstanta-konstanta ini:

| Konstanta | Argumen | Mengembalikan | Yang dilakukan |
|---|---|---|---|
| `READ_STATE_SCRIPT` | – | `{"period_kind": "dropdown"\|"multiselect"\|None, "selected_months": [str], "year": str, "date_text": str}` | Membaca `#filterTaxInvoicePeriod`: tag `p-dropdown` atau `p-multiselect`. Isi label dipecah per `", "` lalu disaring ke `BULAN`; label "Pilih Masa Pajak" menghasilkan `[]`. Juga membaca `#filterTaxInvoiceYear input` dan `#TaxInvoiceDate`. |
| `OPEN_PERIOD_SCRIPT` | – | – | Klik `#filterTaxInvoicePeriod .p-dropdown`/`.p-multiselect`. |
| `CLEAR_DROPDOWN_SCRIPT` | – | – | Klik `#filterTaxInvoicePeriod .p-dropdown-clear-icon` kalau ada. |
| `PICK_DROPDOWN_ITEM_SCRIPT` | `bulan` | `bool` | Klik `.p-dropdown-panel .p-dropdown-item` yang teksnya sama dengan `bulan`. |
| `READ_PANEL_MONTHS_SCRIPT` | – | `[str]` | Teks `.p-multiselect-panel .p-multiselect-item.p-highlight`. |
| `CLICK_PANEL_MONTHS_SCRIPT` | `[str]` | – | Klik `.p-multiselect-item` sesuai labelnya. |
| `CLOSE_PANEL_SCRIPT` | – | – | Klik `.p-multiselect-panel .p-multiselect-close`. |
| `SET_YEAR_SCRIPT` | `tahun` atau `""` | – | Isi `value`, lalu `dispatchEvent(new Event('input', {bubbles: true}))`. |
| `OPEN_DATEPICKER_SCRIPT` | – | – | Klik `#TaxInvoiceDate` kalau `.p-datepicker` belum ada. |
| `CLEAR_DATE_SCRIPT` | – | – | Klik tombol "Clear" di `.p-datepicker-buttonbar`. |
| `SHOW_YEAR_VIEW_SCRIPT` | – | `[int]` | Klik `.p-datepicker-year`, lalu kembalikan tahun-tahun `.p-yearpicker-year`. |
| `DECADE_NAV_SCRIPT` | `+1`/`-1` | `[int]` | Klik `.p-datepicker-next`/`.p-datepicker-prev`, lalu kembalikan tahun yang terlihat. |
| `PICK_YEAR_SCRIPT` | `year` | `bool` | Klik `.p-yearpicker-year` dengan tahun itu. |
| `PICK_MONTH_SCRIPT` | `index` (0–11) | `bool` | Klik `.p-monthpicker-month[index]`. |
| `PICK_DAY_SCRIPT` | `day` | `bool` | Klik `td > span:not(.p-disabled)` dengan tanggal itu. |
| `CLOSE_DATEPICKER_SCRIPT` | – | – | Kirim `keydown` Escape ke `document`, lalu klik `document.body`. |
| `REFRESH_SCRIPT` | – | `bool` | Klik `button[icon="pi pi-refresh"]`. |

Urutan langkah di `apply_invoice_filters`. Beri jeda `STEP_DELAY = 0.3` detik di antara langkah UI.

1. **Periode.**
   - Kalau `period_kind is None`, lempar `"Filter Masa Pajak tidak ditemukan di halaman"`.
   - Untuk dropdown: kalau `bulan` diisi, jalankan open lalu pick. Pick yang mengembalikan `False` melempar `f"Bulan '{bulan}' tidak ada di pilihan Masa Pajak"`. Kalau `bulan` kosong, jalankan clear.
   - Untuk multiselect: open → read panel → `months_to_toggle` → click → close.
2. **Tahun:** `SET_YEAR_SCRIPT(tahun or "")`.
3. **Tanggal:**
   - Buka datepicker lalu clear.
   - Untuk setiap tanggal di rentang:
     1. Buka datepicker.
     2. Tampilkan year view.
     3. Lakukan `decade_steps` kali `DECADE_NAV_SCRIPT`.
     4. Pilih tahun, bulan (`month - 1`), lalu hari. Hasil `False` melempar `f"Gagal memilih tanggal {d:%d-%m-%Y} di kalender"`.
   - Tutup datepicker.
4. **Verifikasi:** poll `READ_STATE_SCRIPT` sampai `VERIFY_TIMEOUT = 5.0` detik. Kondisinya:
   - `selected_months == ([bulan] if bulan else [])`;
   - `year == (tahun or "")`;
   - `date_text == expected_date_text()`.

   Kalau tidak tercapai, lempar `f"Filter tidak sesuai di CoreTax: masa {selected_months}, tahun '{year}', tanggal '{date_text}'"`.
5. **Refresh:** jalankan `REFRESH_SCRIPT`. Hasil `False` melempar `"Tombol refresh tidak ditemukan"`. Lalu `time.sleep(refresh_wait)`.

- [ ] **Step 1: Write the failing tests**

Tambahkan class `FakeFilterPage` ke `tests/test_invoice_filters.py`. Class ini menyimpan `kind`, `selected` (list bulan), `year`, `picks` (list `date` yang dipilih) dan `refreshed`, lalu mengimplementasikan `execute_script` berdasarkan tabel di atas.
- Year view menampilkan dekade dari `cursor_decade`.
- `date_text` dibentuk dari `picks` dengan format yang sama seperti CoreTax.
- `time.sleep` di-monkeypatch menjadi no-op, dan `VERIFY_TIMEOUT` di-set kecil.

Test yang harus ada:

```python
def test_multiselect_replaces_default_months(page):  # kind="multiselect", selected=["November","Desember"]
    apply_invoice_filters(page.driver, InvoiceFilters("Januari", "2026"))
    assert page.selected == ["Januari"] and page.year == "2026" and page.refreshed

def test_dropdown_selects_month(page_dropdown):       # selected=["Desember"]
    apply_invoice_filters(page_dropdown.driver, InvoiceFilters("Maret", "2026"))
    assert page_dropdown.selected == ["Maret"]

def test_semua_clears_period_year_and_date(page):     # selected=["November","Desember"], year="2026", picks=[old range]
    apply_invoice_filters(page.driver, InvoiceFilters())
    assert (page.selected, page.year, page.picks, page.refreshed) == ([], "", [], True)

def test_date_range_picks_start_then_end(page):
    apply_invoice_filters(page.driver, InvoiceFilters(None, None, date(2026, 12, 10), date(2026, 12, 11)))
    assert page.picks == [date(2026, 12, 10), date(2026, 12, 11)]

def test_date_range_across_decade(page):              # cursor_decade=2020
    apply_invoice_filters(page.driver, InvoiceFilters(None, None, date(2029, 12, 28), date(2030, 1, 2)))
    assert page.picks == [date(2029, 12, 28), date(2030, 1, 2)]

def test_verification_mismatch_raises(page):           # page.ignore_year = True
    with pytest.raises(InvoiceFilterError, match="Filter tidak sesuai di CoreTax"):
        apply_invoice_filters(page.driver, InvoiceFilters(None, "2026"))
    assert not page.refreshed

def test_missing_period_filter_raises(page):           # kind=None
    with pytest.raises(InvoiceFilterError, match="Filter Masa Pajak tidak ditemukan"):
        apply_invoice_filters(page.driver, InvoiceFilters())
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filters.py -v`
Expected: test baru FAIL dengan `ImportError` untuk `apply_invoice_filters`.

- [ ] **Step 3: Implement `apply_invoice_filters` and the script constants** sesuai tabel dan urutan langkah di atas. Pakai `log.info` untuk tiap filter yang diterapkan.

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filters.py tests/test_download_pdf.py::test_no_invalid_css_selectors_in_actions -v`
Expected: semua PASS. Tidak ada `:contains(` di skrip.

- [ ] **Step 5: Commit**

```bash
git add src/actions/invoice_filters.py tests/test_invoice_filters.py
git commit -m "feat(filters): apply period, year and invoice date filters on CoreTax lists"
```

---

### Task 3: Aksi download memakai helper filter

**Files:**
- Modify: `src/actions/download_pdf.py` (`__init__` baris 31–35, `_navigate_and_filter` langkah 4 baris 293–348)
- Modify: `src/actions/download_xlsx.py` (`__init__` baris 38–50, `_navigate_and_filter` langkah 4 baris 297–357)
- Modify: `src/actions/download_xml_monitoring.py` (`__init__` baris 41–53, `_navigate_and_filter` langkah 3 baris 148–208)
- Test: `tests/test_invoice_filter_actions.py` (baru)
- Modify tests: hapus `test_filter_failure_aborts_pdf` dan `test_filter_failure_aborts_xlsx` di `tests/test_download_pdf.py`, serta `test_filter_failure_returns_false` di `tests/test_download_xml_monitoring.py`. Ketiganya digantikan test baru.

**Interfaces:**
- Consumes: `InvoiceFilters`, `InvoiceFilterError` dan `apply_invoice_filters` dari Task 1–2.
- Produces: ketiga constructor menerima kwarg tambahan `tanggal_faktur_dari: Optional[date] = None` dan `tanggal_faktur_sampai: Optional[date] = None`, lalu menyimpan `self.invoice_filters = InvoiceFilters(masa_pajak_bulan, masa_pajak_tahun, tanggal_faktur_dari, tanggal_faktur_sampai)`. Atribut `masa_pajak_*` tetap ada.

- [ ] **Step 1: Write the failing tests** di `tests/test_invoice_filter_actions.py`

Test ini di-parametrize untuk `DownloadPDFAction`, `DownloadXLSXAction` dan `DownloadXMLMonitoringAction`. `time.sleep` modul di-monkeypatch menjadi no-op, dan `driver.find_element` mengembalikan `MagicMock`.

```python
def test_navigate_applies_filters(action_cls, monkeypatch):
    # monkeypatch <modul aksi>.apply_invoice_filters dengan MagicMock
    a = action_cls(TaxType.PAJAK_MASUKAN, MagicMock(), MagicMock(), masa_pajak_bulan=None,
                   masa_pajak_tahun="2026", tanggal_faktur_dari=date(2026, 12, 10),
                   tanggal_faktur_sampai=date(2026, 12, 11))
    assert a._navigate_and_filter() is True
    apply.assert_called_once_with(a.driver, InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11)))

def test_navigate_applies_filters_when_all_semua(action_cls, monkeypatch):
    # dengan semua filter None, apply tetap dipanggil sekali dengan InvoiceFilters()

def test_filter_error_aborts_action(action_cls, monkeypatch):
    # apply melempar InvoiceFilterError("Filter tidak sesuai di CoreTax: x")
    # _navigate_and_filter() is False
    # pesan progress terakhir == "ERROR: Gagal menerapkan filter: Filter tidak sesuai di CoreTax: x"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filter_actions.py -v`
Expected: FAIL dengan `TypeError: ... unexpected keyword argument 'tanggal_faktur_dari'`.

- [ ] **Step 3: Implement**
  - Di tiap `_navigate_and_filter`, seluruh blok `if self.masa_pajak_tahun or self.masa_pajak_bulan:`, termasuk klik refresh dan `time.sleep(5)` setelahnya, diganti dengan:
    1. `update_progress("Menerapkan filter...", 20)`;
    2. `apply_invoice_filters(self.driver, self.invoice_filters)`;
    3. `update_progress("Menunggu data setelah filter...", 25)`.
  - `InvoiceFilterError` ditangkap, lalu `log.error`, `update_progress(f"ERROR: Gagal menerapkan filter: {e}", 0)` dan `return False`.
  - Import `apply_invoice_filters` ke namespace modul aksi supaya bisa di-monkeypatch.

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_invoice_filter_actions.py tests/test_download_pdf.py tests/test_download_xml_monitoring.py tests/test_download_watch.py -v`
Expected: semua PASS.

- [ ] **Step 5: Commit**

```bash
git add src/actions/download_pdf.py src/actions/download_xlsx.py src/actions/download_xml_monitoring.py tests/test_invoice_filter_actions.py tests/test_download_pdf.py tests/test_download_xml_monitoring.py
git commit -m "refactor(actions): use shared invoice filters in download actions"
```

---

### Task 4: `GetDataAction` memakai helper filter

**Files:**
- Modify: `src/actions/get_data.py`
  - `__init__` baris 19–44;
  - `execute_with_html_extraction` baris 75–84;
  - `execute_with_network_capture` baris 233–262;
  - `_generate_filename` baris 634–690;
  - hapus `_select_tahun_pajak` (693–801) dan `_select_masa_pajak` (803–864).
- Test: `tests/test_get_data.py`, `tests/test_get_data_fallback.py`

**Interfaces:**
- Consumes: Task 1–2.
- Produces:
  - Constructor menerima `tanggal_faktur_dari` dan `tanggal_faktur_sampai`, sama seperti di Task 3, dan menyimpan `self.invoice_filters`.
  - Method baru `_apply_filters() -> bool`. Method ini memanggil `apply_invoice_filters`. Kalau terjadi `InvoiceFilterError`, ia menulis log dan `update_progress(f"ERROR: Gagal menerapkan filter: {e}", 0)`, lalu mengembalikan `False`.

- [ ] **Step 1: Update the tests to the new interface (they will fail)**
  - Di `html_action` (`tests/test_get_data.py`) dan `tests/test_get_data_fallback.py`, ganti stub `_select_tahun_pajak`/`_select_masa_pajak` dengan `a._apply_filters = MagicMock(return_value=filters_ok)`.
  - Di `test_html_path_paginates_and_dedupes`, assert diganti menjadi `a._apply_filters.assert_called_once()`.
  - Tambahkan test berikut:

```python
def test_html_path_applies_filters_even_when_all_semua():
    a = html_action(pages=[[{"A": "1"}]], bulan=None, tahun=None)
    assert a.execute_with_html_extraction() is True
    a._apply_filters.assert_called_once()

def test_filename_uses_filter_suffix():
    a = GetDataAction(TaxType.PAJAK_KELUARAN, MagicMock(), tanggal_faktur_dari=date(2026, 12, 10),
                      tanggal_faktur_sampai=date(2026, 12, 11))
    assert a._generate_filename().startswith("pajak_keluaran_20261210-20261211_")
    b = GetDataAction(TaxType.PAJAK_MASUKAN, MagicMock(), masa_pajak_bulan="Desember", masa_pajak_tahun="2026")
    assert b._generate_filename().startswith("pajak_masukan_202612_")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_get_data.py tests/test_get_data_fallback.py -v`
Expected: FAIL, karena `_apply_filters` tidak dipanggil oleh kode lama dan `tanggal_faktur_dari` belum dikenal.

- [ ] **Step 3: Implement**
  - Jalur HTML: ganti dua blok `_select_*` dengan `if not self._apply_filters(): return False`.
  - Jalur network: pada halaman 1, `response_data` selalu `None`, sehingga `has_filters` dihapus. Kedua panggilan `_select_*` diganti `_apply_filters()`.
  - `_generate_filename` menyusun `f"{base_name}{self.invoice_filters.filename_suffix()}_{timestamp}.{extension}"`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_get_data.py tests/test_get_data_fallback.py -v`
Expected: semua PASS.

- [ ] **Step 5: Commit**

```bash
git add src/actions/get_data.py tests/test_get_data.py tests/test_get_data_fallback.py
git commit -m "refactor(get-data): use shared invoice filters and filter-based file names"
```

---

### Task 5: GUI — opsi "Semua" dan isian Tanggal Faktur Pajak

**Files:**
- Modify: `src/gui/app.py`
  - bagian Masa Pajak di `create_coretax_tab` baris 275–306;
  - `start_process` baris 2249–2268;
  - `create_action` baris 2332–2405.
- Test: `tests/test_gui_layout.py`

**Interfaces:**
- Consumes: `InvoiceFilters` dan `SEMUA` dari Task 1. Kwarg constructor aksi dari Task 3–4.
- Produces:
  - `self.filter_bulan_options = [SEMUA, *self.bulan_options]` dan `self.filter_tahun_options = [SEMUA, *self.tahun_options]`. `bulan_options` dan `tahun_options` tidak berubah dan tetap dipakai tab Cek Import.
  - Widget baru `self.tanggal_dari_entry` dan `self.tanggal_sampai_entry`.
  - Method baru `_read_invoice_filters() -> Optional[InvoiceFilters]`.
  - Atribut `self.invoice_filters`.

- [ ] **Step 1: Write the failing tests** di `tests/test_gui_layout.py`

```python
def test_period_dropdowns_offer_semua(gui_app):
    assert gui_app.bulan_dropdown.cget("values")[0] == "Semua"
    assert gui_app.tahun_dropdown.cget("values")[0] == "Semua"
    assert "Semua" not in gui_app.bulan_options  # Cek Import tetap tanpa "Semua"

def test_invalid_invoice_date_blocks_start(gui_app):
    gui_app.browser_controller = MagicMock(is_running=True)
    gui_app.tanggal_dari_entry.insert(0, "31-02-2026")
    try:
        gui_app.start_process()
        assert gui_app.running_process is None
        assert "tidak valid" in gui_app.log_panel.preview_label.cget("text")
    finally:
        gui_app.tanggal_dari_entry.delete(0, "end")
        gui_app.browser_controller = None

def test_create_action_passes_invoice_filters(gui_app):
    gui_app.browser_controller = MagicMock()
    gui_app.selected_tax_type = TaxType.PAJAK_MASUKAN
    gui_app.selected_action = ActionType.GET_DATA_JSON
    gui_app.invoice_filters = InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11))
    try:
        assert gui_app.create_action().invoice_filters == gui_app.invoice_filters
    finally:
        gui_app.browser_controller = None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_gui_layout.py -v -k "semua or invoice"`
Expected: FAIL dengan `AttributeError` (`tanggal_dari_entry` atau `invoice_filters`) atau nilai pertama "Januari".

- [ ] **Step 3: Implement**
  - Dropdown Bulan dan Tahun di tab CoreTax memakai `filter_*_options`. Nilai default tetap `bulan_options[0]` dan tahun berjalan.
  - Di bawahnya tambahkan `_section_label(settings_frame, "Tanggal Faktur Pajak")` dan frame berisi label "Dari", `tanggal_dari_entry`, label "Sampai" dan `tanggal_sampai_entry`. Kedua entry memakai `CTkEntry(width=120, placeholder_text="dd-mm-yyyy")`.
  - `_read_invoice_filters()` memanggil `InvoiceFilters.from_inputs(bulan_var, tahun_var, dari, sampai)`. Kalau terjadi `ValueError`, ia memanggil `self.notifications.error(str(e))` dan `self.add_log(f"ERROR: {e}")`, lalu mengembalikan `None`.
  - Di `start_process`, setelah cek browser dan sebelum log apa pun: ambil filter. Kalau hasilnya `None`, `return`. Kalau tidak, simpan ke `self.invoice_filters`. Baris log `Masa Pajak: ...` diganti `self.add_log(self.invoice_filters.describe())`.
  - Di `create_action`, keempat kwarg filter disusun dari `self.invoice_filters` dalam satu dict, lalu diteruskan ke `DownloadPDFAction`, kedua `GetDataAction`, `DownloadXLSXAction` dan `DownloadXMLMonitoringAction`.

- [ ] **Step 4: Run the GUI tests and the full suite**

Run: `venv\Scripts\python -m pytest tests -q`
Expected: semua PASS, termasuk `test_extract_controls_visible` di ukuran 900×600.

- [ ] **Step 5: Commit**

```bash
git add src/gui/app.py tests/test_gui_layout.py
git commit -m "feat(gui): optional tax period and tax invoice date range on the CoreTax tab"
```

---

### Task 6: Verifikasi langsung di CoreTax

Task ini tidak mengubah kode produk, kecuali selector yang terbukti salah. Kalau ada yang diperbaiki, sertakan test yang menyesuaikan, lalu commit `fix(filters): ...`.

**Files:**
- Skrip sekali pakai di scratchpad. Skrip ini memakai `BrowserController().launch()` di dalam `if __name__ == "__main__":`, dengan akun `coretax.selected_account` (UMI) yang lalu impersonate otomatis.

- [ ] **Step 1: Uji skenario filter di keempat menu**

Untuk `output-tax`, `input-tax`, `output-return` dan `input-return`, buka menu lewat klik `li` seperti aksi. Untuk tiap skenario berikut, panggil `apply_invoice_filters`, lalu baca kolom Tanggal Faktur, Masa dan Tahun dari 50 baris pertama:
1. `InvoiceFilters()`;
2. `("Desember", "2026")`;
3. `(None, "2026")`;
4. `(None, None, 10-12-2026, 11-12-2026)`;
5. `(None, None, 28-11-2026, 03-12-2026)`;
6. `("Desember", "2026", 10-12-2026, 11-12-2026)`.

Expected:
- Tidak ada `InvoiceFilterError`.
- Semua baris memenuhi filter: tanggal di dalam rentang, masa dan tahun sesuai.
- Di skenario 1, data dari lebih dari satu masa muncul kalau datanya memang ada.
- Langkah yang paling perlu dipastikan karena belum dicek langsung: `PICK_DROPDOWN_ITEM_SCRIPT` di Pajak Keluaran, dan `SET_YEAR_SCRIPT` dengan nilai tahun.

- [ ] **Step 2: Uji end-to-end satu aksi**

Jalankan `GetDataAction(TaxType.PAJAK_KELUARAN, driver, output_format="json", browser_controller=bc, masa_pajak_bulan=None, masa_pajak_tahun=None, tanggal_faktur_dari=date(2026, 12, 10), tanggal_faktur_sampai=date(2026, 12, 11)).execute()` di halaman `output-tax`.

Expected:
- Hasilnya `True`.
- Nama file mengandung `_20261210-20261211_`.
- Semua record di JSON bertanggal 10-12-2026 atau 11-12-2026.

- [ ] **Step 3: Laporkan hasil**

Untuk tiap menu dan skenario, laporkan jumlah baris beserta tanggal atau masa yang ditemukan.
