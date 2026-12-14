# Cek NIK/NPWP via API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cek NIK/NPWP validates IDs in batches of 100 through CoreTax `search/getTaxpayerDetail` and adds a `status_wp` column. The e-Bupot form path stays as the fallback.

**Architecture:**
- A new `src/actions/taxpayer_api.py` follows `pdf_api.py`: it captures the headers of the page's own `registrationportal` request inside the page and replays them for the lookup. Only `{id, name, status_wp}` leave the page.
- `CekNikNpwpAction.execute()` first prepares the rows, then tries the API path. It hands any undecided rows to the existing form loop.
- The GUI table, Excel export and Excel import carry the new `status_wp` field.

**Tech Stack:** Python 3.12, Selenium / undetected_chromedriver (CDP), CustomTkinter/ttk, pandas/openpyxl, pytest, Node (JS tests, already used by `tests/test_session_keepalive.py`).

**Spec:** `docs/superpowers/specs/2026-12-14-cek-nik-npwp-api-design.md`

## Global Constraints

- Endpoint: `POST <origin>/registrationportal/api/search/getTaxpayerDetail`, body `{"NIKTIN": [ids]}`. Found items are in `Payload.Payload[]`. Map each one by `UniqueIdentificationNumber`.
- Found → `status` "Valid", `nama` = `Name` (trimmed), `status_wp` = `TaxpayerStatus`. Not found → "Invalid", `nama` "", `status_wp` "". Never use `IsValid`.
- 100 IDs per request (`BATCH_SIZE = 100`), with 1 s between batches (`BATCH_DELAY = 1.0`). Wait for captured headers for at most 15 s (`AUTH_TIMEOUT = 15.0`).
- The Authorization header and other headers never leave the page. Nothing returns to Python except `id`, `name` and `status_wp`. API logs hold counts only, no names.
- The e-Bupot page URL stays `https://coretaxdjp.pajak.go.id/withholding-slips-portal/id-ID/ebupotbpu/create`.
- Config: `validation.use_api`, default `true`.
- 15-digit NPWPs are sent as-is; there is no conversion.
- Test fixtures are synthetic (e.g. `3201234567890123`). Real NIKs never go in the repo.
- User-facing strings are in Indonesian. The final message format stays `Selesai: X valid, Y invalid, Z error dari N data`. The stop message stays `Proses dihentikan oleh user`.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **The same ID in two rows** → both rows get the result; the ID is sent once (Task 3 `test_api_duplicate_id_fills_both_rows`).
2. **The session expires mid-run** (lookup fails twice) → nothing from that batch on is marked Invalid; those rows go to the form path (Task 3 `test_api_failure_after_retry_falls_back_for_rest`).
3. **A row with both a valid NIK and an NPWP** → the NIK is sent, as today (Task 3 `test_api_sends_nik_when_both_present`).
4. **An item with no `Name`, or a padded `Name`** → still Valid; name trimmed or "" (Task 2 `test_lookup_script_trims_and_defaults_name`).
5. **A row already Valid (imported with its Status WP)** → skipped; `nama`/`status_wp` untouched (Task 3 `test_api_skips_valid_rows_and_keeps_status_wp`).

---

### Task 1: `status_wp` field and the `use_api` setting

**Files:**
- Modify: `src/actions/cek_nik_npwp.py` (`build_entry`, `to_export_frame`)
- Modify: `src/core/config.py` (validation defaults)
- Modify: `config/settings.yaml.example` (validation block)
- Test: `tests/test_nik_entries.py`

**Interfaces:**
- Produces:
  - `build_entry(...)` returns a dict that also holds `"status_wp": ""`.
  - `to_export_frame(rows)` has the columns `["nik", "npwp", "nama", "status_wp", "status"]`.
  - `config.get("validation.use_api")` is `True` by default.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_nik_entries.py`)

```python
def test_entry_has_empty_status_wp():
    assert CekNikNpwpAction.build_entry(NIK, "")["status_wp"] == ""

def test_export_has_status_wp_column():
    df = CekNikNpwpAction.to_export_frame([{"nik": NIK, "status": "Valid", "status_wp": "ACTIVE"}])
    assert list(df.columns) == ["nik", "npwp", "nama", "status_wp", "status"]
    assert df.iloc[0]["status_wp"] == "ACTIVE" and df.iloc[0]["npwp"] == ""

def test_use_api_defaults_true():
    # same pattern as test_keep_session_alive_defaults_to_true
    from src.core.config import Config
    c = Config()
    c._load_defaults()
    assert c.get("validation.use_api") is True
```

Also update `test_export_empty_rows_has_columns` (and any test asserting the old four columns) to expect the five columns.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_nik_entries.py -v`
Expected: the 3 new tests FAIL (KeyError `status_wp`, column mismatch, KeyError `use_api`).

- [ ] **Step 3: Implement**
- In `build_entry`, add `"status_wp": ""` to the returned dict.
- In `to_export_frame`, reindex to the five columns.
- Add `"use_api": True` to the `validation` defaults. In `settings.yaml.example`, add `use_api: true` under `validation:` with the comment `# Cek NIK/NPWP lewat API CoreTax (100 nomor sekaligus); false = cara lama (ketik di form e-Bupot)`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_nik_entries.py tests/test_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/actions/cek_nik_npwp.py src/core/config.py config/settings.yaml.example tests/test_nik_entries.py
git commit -m "feat(nik): status_wp field and validation.use_api setting"
```

### Task 2: `TaxpayerApi`, the in-page lookup

**Files:**
- Create: `src/actions/taxpayer_api.py`
- Test: `tests/test_taxpayer_api.py`

**Interfaces:**
- Produces:
  - Constants `BATCH_SIZE = 100`, `BATCH_DELAY = 1.0`, `AUTH_TIMEOUT = 15.0`, `AUTH_POLL = 0.5`, `SCRIPT_TIMEOUT = 60`, `CAPTURE_SCRIPT: str`, `LOOKUP_SCRIPT: str`.
  - `class TaxpayerApi(driver)` with these methods:
    - `install_capture() -> bool`: `driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": CAPTURE_SCRIPT})`. Returns False on any exception.
    - `has_auth() -> bool`: `bool(driver.execute_script("return !!window.__coretaxRegAuth;"))`.
    - `wait_for_auth(timeout: float = AUTH_TIMEOUT) -> bool`: polls `has_auth()` every `AUTH_POLL` until the timeout, using `time.monotonic` and `time.sleep`.
    - `lookup(ids: list[str]) -> dict`: sets the script timeout to `SCRIPT_TIMEOUT`, then calls `execute_async_script(LOOKUP_SCRIPT, ids)`. Returns `{"status": int, "found": [{"id", "name", "status_wp"}], "error": str|None}`. A `None` answer becomes `{"status": 0, "found": [], "error": "Tidak ada jawaban"}`.
    - `@staticmethod failed(result: dict) -> bool`: True when `status != 200` or `error` is set.
- JS contract:
  - `CAPTURE_SCRIPT` guards itself with `window.__coretaxRegCapture` and hooks `XMLHttpRequest.prototype.open/setRequestHeader/send`. On `send`, when the URL contains `/registrationportal/api/`, the headers include `Authorization`, and `this.__coretaxRegReplay` is not set, it stores `window.__coretaxRegAuth = headers`.
  - `LOOKUP_SCRIPT`:
    - With no `window.__coretaxRegAuth`, it calls `finish({status: 0, found: [], error: 'Header belum tertangkap'})`.
    - Otherwise it POSTs `location.origin + '/registrationportal/api/search/getTaxpayerDetail'` with `x.__coretaxRegReplay = true`, the captured headers and body `JSON.stringify({NIKTIN: ids})`.
    - Non-200 → `{status, found: [], error: 'HTTP ' + status}` (`'Network error'` when status is 0).
    - JSON unreadable, `IsSuccessful !== true`, or `Payload.Payload` not an array → `{status: 200, found: [], error: <message>}`.
    - Otherwise it maps each item to `{id: String(it.UniqueIdentificationNumber || ''), name: String(it.Name || '').trim(), status_wp: String(it.TaxpayerStatus || '')}` and drops items with an empty `id`. The script must call `finish` on every path, wrapped in try/catch like `pdf_api.DOWNLOAD_SCRIPT`.

- [ ] **Step 1: Write the failing tests**

Python side, with a MagicMock driver:

```python
def test_install_capture_registers_script_for_new_documents():
    d = MagicMock(); assert TaxpayerApi(d).install_capture() is True
    d.execute_cdp_cmd.assert_called_once_with("Page.addScriptToEvaluateOnNewDocument", {"source": CAPTURE_SCRIPT})

def test_install_capture_false_without_cdp():
    d = MagicMock(); d.execute_cdp_cmd.side_effect = RuntimeError("no cdp")
    assert TaxpayerApi(d).install_capture() is False

def test_wait_for_auth_times_out(monkeypatch):   # patch time.monotonic/sleep in the module; has_auth always False → False
def test_wait_for_auth_true_once_captured(monkeypatch):  # execute_script returns False, False, True → True
def test_lookup_none_answer_is_failure():
    d = MagicMock(); d.execute_async_script.return_value = None
    r = TaxpayerApi(d).lookup(["3201234567890123"])
    assert TaxpayerApi.failed(r) and r["found"] == []
def test_lookup_passes_ids_and_returns_answer():  # execute_async_script called with (LOOKUP_SCRIPT, ids)
```

JS side, run in Node with a fake `XMLHttpRequest` (skip when `shutil.which("node")` is None, as in `test_session_keepalive.py`). The fake XHR records `open` (method, url), `setRequestHeader` and `send` (body), then calls `onloadend` with a configured `status`/`responseText`. Each test sets `window.__coretaxRegAuth = {Authorization: 'Bearer SECRET', 'X-DGT-CODE': 'x'}` and `location.origin = 'https://coretaxdjp.pajak.go.id'`. Tests:

```python
def test_lookup_script_returns_only_id_name_status():
    # response item has UniqueIdentificationNumber, Name, TaxpayerStatus, PrimaryEmailAddress, Address, IsValid:false
    # assert result == {"status": 200, "found": [{"id": "3201234567890123", "name": "BUDI", "status_wp": "INACTIVE"}], "error": None}
    # assert "SECRET" not in json.dumps(result) and "Address" not in json.dumps(result)
    # assert sent url ends with "/registrationportal/api/search/getTaxpayerDetail" and body == {"NIKTIN": [...ids]}
    # assert the Authorization header was set on the request
def test_lookup_script_trims_and_defaults_name():   # Name "  BUDI  " → "BUDI"; missing Name → ""; missing UniqueIdentificationNumber → item dropped
def test_lookup_script_empty_list_is_success():     # Payload.Payload == [] → status 200, found [], error null
def test_lookup_script_http_error_is_failure():     # status 401 → found [], error "HTTP 401"
def test_lookup_script_unsuccessful_is_failure():   # IsSuccessful false → error set
def test_lookup_script_without_headers_sends_nothing():  # no __coretaxRegAuth → error "Header belum tertangkap", no open() call
def test_capture_script_keeps_registration_auth_only():
    # run CAPTURE_SCRIPT, then send three fake requests:
    # einvoiceportal + Authorization → not stored
    # registrationportal without Authorization → not stored
    # registrationportal + Authorization → stored
    # a replay (x.__coretaxRegReplay = true) does not overwrite the stored headers
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_taxpayer_api.py -v`
Expected: FAIL with `ModuleNotFoundError: src.actions.taxpayer_api`

- [ ] **Step 3: Implement `src/actions/taxpayer_api.py`** per the Interfaces block. Its module docstring points to the spec.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_taxpayer_api.py -v`
Expected: PASS (JS tests run, not skipped: Node is installed here)

- [ ] **Step 5: Commit**

```bash
git add src/actions/taxpayer_api.py tests/test_taxpayer_api.py
git commit -m "feat(nik): getTaxpayerDetail batch lookup inside the CoreTax page"
```

### Task 3: API path in `CekNikNpwpAction`, with the form fallback

**Files:**
- Modify: `src/actions/cek_nik_npwp.py` (`__init__`, `execute`, new helpers)
- Modify: `tests/test_nik_validation.py` (`action_for` passes `use_api=False`)
- Test: `tests/test_nik_api_flow.py`

**Interfaces:**
- Consumes: `TaxpayerApi`, `BATCH_SIZE`, `BATCH_DELAY` (Task 2); `status_wp` (Task 1).
- Produces:
  - `CekNikNpwpAction(tax_type, driver, nik_npwp_data, use_api: Optional[bool] = None)`. `None` means `bool(config.get("validation.use_api", True))`. The value is stored as `self.use_api`.
  - `_validate_via_api(api: TaxpayerApi, pending: list[tuple[dict, str]]) -> tuple[str, list[tuple[dict, str]]]`. Returns `("done", [])`, `("stopped", [])`, or `("fallback", leftover)`, where `leftover` is the pending pairs the API did not decide.
  - `_validate_via_form(pending)`: the existing website loop over `(item, id_number)` pairs.

**How `execute()` changes:**
1. It keeps the empty-data check.
2. It splits rows before any navigation, keeping today's per-row rules and counts:
   - already Valid → `validation_result` "Skipped - Already Valid", counted valid;
   - malformed → Invalid;
   - no ID → "Skipped - No ID".
   The rest become `pending` pairs, with the ID chosen by today's rule: the NIK if its format is valid, else the NPWP.
3. When `self.use_api`, it creates `TaxpayerApi(self.driver)` and calls `install_capture()` **before** `driver.get(url)`.
4. It navigates as today.
5. When `use_api` is on and the capture was installed, it runs `_validate_via_api`.
   - `"stopped"` → progress `Proses dihentikan oleh user`, return False.
   - `"fallback"` → `log.warning` plus progress `API CoreTax tidak tersedia, lanjut cara lama (form e-Bupot)`, then run the form loop on `leftover`.
   - Capture not installed → form loop on all of `pending`.
6. The form loop keeps today's behavior unchanged: Stop handling, the 5-consecutive-errors abort with its message, and the inter-validation delay.
7. The final `Selesai: …` message counts rows from both paths.

**How `_validate_via_api` works:**
1. If `not api.wait_for_auth()`, it returns `("fallback", pending)`.
2. It takes the unique IDs in first-seen order and splits them into chunks of `BATCH_SIZE`.
3. Per chunk:
   - Check Stop. If stopped, return `"stopped"` and leave rows untouched.
   - Call `r = api.lookup(chunk)`. If `TaxpayerApi.failed(r)`, call `self.driver.refresh()`; when `api.wait_for_auth()` succeeds, look up once more.
   - If it still fails, return `("fallback", <pairs whose id is in this or a later chunk>)`.
   - Otherwise build `found = {f["id"]: f for f in r["found"]}` and set every pending row with an ID in the chunk: Valid/nama/status_wp, or Invalid/""/"". Also set `validation_result`.
   - Progress: `Validasi API {done}/{total} nomor`. Log the counts only.
4. Between chunks it calls `self._sleep_unless_stopped(BATCH_DELAY)`. A True return means stopped.

- [ ] **Step 1: Write the failing tests** in `tests/test_nik_api_flow.py`.

Patch `src.actions.cek_nik_npwp.TaxpayerApi` with a fake class that:
- records `lookup` calls;
- answers from a dict `{id: (name, status_wp)}` or a scripted list of results;
- has `install_capture`/`wait_for_auth` returning configurable bools;
- has `failed = staticmethod(TaxpayerApi.failed)`.

Patch `time.sleep` to a no-op. Rows use synthetic IDs, e.g. `"32012345678901%02d" % i`.

```python
def test_api_marks_found_valid_and_missing_invalid():
    # rows A (found "BUDI","INACTIVE") and B (not found) → A Valid/BUDI/INACTIVE, B Invalid/""/""; execute() True
    # last progress == "Selesai: 1 valid, 1 invalid, 0 error dari 2 data"
def test_api_sends_100_per_request():                 # 250 pending → lookup sizes [100, 100, 50]
def test_api_duplicate_id_fills_both_rows():          # same NIK twice → one id sent, both rows Valid
def test_api_sends_nik_when_both_present():           # row nik+npwp valid → lookup gets the NIK
def test_api_skips_valid_rows_and_keeps_status_wp():  # row status Valid, nama "LAMA", status_wp "ACTIVE" → not sent, unchanged
def test_api_malformed_row_invalid_without_request(): # nik "123" → Invalid, lookup never called with it
def test_capture_installed_before_navigation():       # order: install_capture before driver.get
def test_api_retry_after_refresh_succeeds():          # lookup fails once then succeeds → driver.refresh called once, rows decided by API, form path not used
def test_api_failure_after_retry_falls_back_for_rest():
    # 150 pending, chunk 1 ok, chunk 2 fails twice
    # → rows of chunk 1 decided by API
    # → the 50 rows of chunk 2 go to _validate_via_form (monkeypatched recorder), none marked Invalid by API
def test_no_auth_falls_back_to_form_for_all():        # wait_for_auth False → form gets all pending, lookup never called
def test_capture_install_failure_uses_form():          # install_capture False → form gets all pending
def test_stop_between_batches_leaves_rest_untouched(): # stop flag set after first lookup → execute() False, chunk-2 rows still "Pending", last progress "Proses dihentikan oleh user"
def test_use_api_false_never_creates_api():            # use_api=False → TaxpayerApi not constructed, form path used
def test_use_api_none_follows_config(monkeypatch):     # config validation.use_api False → self.use_api False
def test_api_logs_no_names(caplog_or_loguru_sink):     # "BUDI" never appears in captured log output
```

Change `action_for` in `tests/test_nik_validation.py` to construct with `use_api=False`. Leave every other existing test unchanged.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_nik_api_flow.py -v`
Expected: FAIL (`TypeError: unexpected keyword argument 'use_api'` / `TaxpayerApi` not imported in the module)

- [ ] **Step 3: Implement** the `execute()` and `_validate_via_api` changes listed above in `src/actions/cek_nik_npwp.py`. Move today's per-row website loop into `_validate_via_form` without changing its behavior.

- [ ] **Step 4: Run the tests to verify they pass, plus every NIK test**

Run: `venv\Scripts\python -m pytest tests/test_nik_api_flow.py tests/test_nik_validation.py tests/test_nik_entries.py tests/test_nik_cleaning.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/actions/cek_nik_npwp.py tests/test_nik_api_flow.py tests/test_nik_validation.py
git commit -m "feat(nik): validate NIK/NPWP in batches through the CoreTax API, form as fallback"
```

### Task 4: Status WP in the table, the export and the import

**Files:**
- Modify: `src/gui/app.py`:
  - NIK tree columns (around line 569);
  - `refresh_nik_npwp_table`;
  - `export_to_xlsx`;
  - the `import_excel` row loop.
- Test: `tests/test_nik_gui_status_wp.py` (uses the `gui_app` fixture from `tests/conftest.py`)

**Interfaces:**
- Consumes: `status_wp` in the row dicts and in `to_export_frame` (Task 1).
- Produces:
  - Tree columns `("No", "NIK", "NPWP", "Nama", "Status WP", "Status")`. "Status WP" is 100 px wide and centered.
  - Export header order `NIK, NIK Valid, NPWP, NPWP (Formatted), NPWP Valid, Nama, Status WP, Status`.
  - On import, a row whose STATUS is VALID keeps `nama` and also `status_wp`, read from a column whose upper-cased header is `STATUS WP` (missing or NaN → "").

- [ ] **Step 1: Write the failing tests**

```python
def test_nik_table_has_status_wp_column(gui_app):
    assert gui_app.tree["columns"] == ("No", "NIK", "NPWP", "Nama", "Status WP", "Status")

def test_refresh_shows_status_wp(gui_app):
    # set gui_app.nik_npwp_data = [{"nik": "3201234567890123", "npwp": "", "nama": "BUDI", "status_wp": "INACTIVE", "status": "Valid"}]
    # refresh → values of the single row: (1, "3201234567890123", "", "BUDI", "INACTIVE", "Valid") (compare as strings)

def test_export_writes_status_wp(gui_app, tmp_path, monkeypatch):
    # monkeypatch src.gui.app.filedialog.asksaveasfilename → str(tmp_path / "out.xlsx"); call gui_app.export_to_xlsx()
    # pd.read_excel → columns list equals the export header order above; "Status WP" cell == "INACTIVE"

def test_import_keeps_status_wp_of_valid_rows(gui_app, tmp_path, monkeypatch):
    # write a synthetic xlsx with columns NIK, NPWP, Nama, Status WP, Status:
    #   valid row ("3201234567890123", "", "BUDI", "ACTIVE", "Valid") and pending row ("3201234567890124", "", "", "INACTIVE", "")
    # monkeypatch filedialog.askopenfilename to that path and src.gui.app.threading.Thread to run target synchronously
    # call gui_app.import_excel() → nik_npwp_data[0]["status_wp"] == "ACTIVE", nik_npwp_data[1]["status_wp"] == ""
```

Restore `gui_app.nik_npwp_data` after each test, as the other `gui_app` tests do, because the window is shared.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_nik_gui_status_wp.py -v`
Expected: FAIL (column tuple mismatch, missing "Status WP")

- [ ] **Step 3: Implement** the four GUI changes in `src/gui/app.py` per the Interfaces block. `refresh_nik_npwp_table` reads `data.get("status_wp", "")`.

- [ ] **Step 4: Run the full suite**

Run: `venv\Scripts\python -m pytest`
Expected: all pass (423 before this plan, plus the new tests).

- [ ] **Step 5: Commit**

```bash
git add src/gui/app.py tests/test_nik_gui_status_wp.py
git commit -m "feat(nik): Status WP column in the table, Excel export and import"
```

### Task 5: Live check in CoreTax (no commit)

- [ ] **Step 1:** Use the probe harness in the scratchpad to launch `BrowserController` with the selected account. Run the real `CekNikNpwpAction(None, driver, rows).execute()` on these synthetic rows:
  - UNICHELL NPWP `0935152777619000`;
  - invalid `9999999999999999`;
  - a 15-digit NPWP `935152777619000`;
  - the test NIK the user gave in the conversation (never written to the repo).

Expected:
- the NPWP is Valid with `status_wp` ACTIVE;
- the invalid number and the 15-digit NPWP are Invalid;
- the test NIK is Valid with `status_wp` INACTIVE;
- no fallback message, and the run takes well under 10 s after the page loads;
- `logs/` contains no `Bearer` and no names from the API path.
- [ ] **Step 2:** With `use_api=False`, run the same rows. Expected: the same Valid/Invalid verdicts through the form path.
- [ ] **Step 3:** Close the probe (`cmd/STOP`). Report the results.
