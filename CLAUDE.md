# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

CoreTax Auto is a Windows desktop app (CustomTkinter GUI) that drives a real Chrome browser with Selenium to automate the Indonesian tax portal CoreTax (`coretaxdjp.pajak.go.id`). It downloads invoice PDFs, XLSX exports and XML monitoring files, extracts invoice lists and details to JSON/XLSX, bulk-validates NIK/NPWP numbers and checks import results. User-facing strings and log messages are mostly in Indonesian.

## Commands

```bash
# Setup (Windows): creates venv, installs deps, makes data/ and logs/, copies config example
setup.bat

# Run the app
run.bat                      # activates venv and runs main.py
venv\Scripts\python main.py  # direct

# Tests (pytest is in requirements-dev.txt; no network or CoreTax login needed)
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest
venv\Scripts\python -m pytest tests/test_config.py -v   # single file

# Publish a release to Cloudflare R2 (zips a directory, uploads it, writes latest.json manifest)
python src/upload_to_r2.py <artifact-file-or-dir> --version 1.0.17 --notes "..." [--dry-run] [--generate-only] [--write-local-manifest]
```

Tests in `tests/` mock Selenium/Tk where practical. `conftest.py` stubs out the ChromeDriver download and kills any test that runs longer than 60 s (`CORETAX_TEST_TIMEOUT`). There is no lint config. Behavior against the real CoreTax site can only be checked by running the GUI with a live login. Running from source needs Google Chrome installed. On Linux, tkinter also needs `python3-tk`.

## Architecture

**Entry and threading.** `main.py` → `src/gui/app.py:run_app()` → `CoreTaxAutoGUI` (one ~2800-line class with tabs: CoreTax actions, Cek NIK/NPWP, XML parser, Cek Import, Settings). Long work runs in `threading.Thread(daemon=True)`. UI updates from worker threads must go through `self.after(0, ...)`. The `NotificationManager` (`src/gui/notifications/`) marshals its own calls onto the UI thread.

**Actions (`src/actions/`).** Each automation is a `BaseAction` subclass constructed with `(tax_type, driver, browser_controller=..., ...)` that implements `execute() -> bool`. Actions report progress via `update_progress(msg, pct)`, which calls the GUI's callback. They must poll `is_stop_requested()` in loops so the Stop button works. To add a main-tab action, you need to:
1. Write the subclass.
2. Add an `ActionType` enum value in `src/models/enums.py`. The extract tab's radio buttons store `ActionType.value`, and the GUI matches it back to the enum.
3. Add a branch to `CoreTaxAutoGUI.create_action()`.
4. Add it to `DOWNLOAD_ACTIONS`, `DATA_ACTIONS` or `UPLOAD_ACTIONS` and give it a label in `ACTION_LABELS` (`src/gui/widgets.py`). Download actions also get the auto/manual "Mode Download" choice.

NIK/NPWP, Cek Import and offline PDF rename have their own tabs and construct their actions directly.

**Browser (`src/core/browser_controller.py`).** `launch()` tries three strategies in order:
1. `undetected_chromedriver`
2. Selenium Wire (skipped when frozen)
3. Minimal `uc.Chrome`

All three use `use_subprocess=False`, which is required for PyInstaller builds. `browser.version_main` pins the Chrome major version. When it is `null`, `src/core/chrome_version.py` detects the installed Chrome's major version. `src/core/chromedriver_cache.py` keeps one patched ChromeDriver per major version, so the driver is only downloaded when Chrome's major version changes. After launch, it auto-logs in with the account chosen in `coretax.selected_account` / `coretax.accounts`.

Network capture (`get_latest_response`, `wait_for_network_response`) only works when the driver is Selenium Wire (`is_network_tracking_available()` checks `hasattr(driver, "requests")`). Because undetected_chromedriver normally wins the launch, actions must not assume network capture exists. To call CoreTax's API instead, `src/actions/pdf_api.py` and `detail_api.py` hook `XMLHttpRequest` in the page and replay requests with the headers of CoreTax's own last request, via async scripts that run several requests at once. The bearer token never leaves the page. Download PDF falls back to clicking rows when the API path fails. The other actions scrape the PrimeNG DOM (`p-datatable`, `p-paginator-next`). Since the 2026-12-18 UI, every table cell starts with a hidden `span.p-column-title`, so read cells with `cellText`/`headerTexts` from `src/actions/table_dom.py`.

Invoice-list actions share `InvoiceListMixin` (`src/actions/invoice_list.py`: navigation and paging) and `InvoiceFilters` (`src/actions/invoice_filters.py`: Masa Pajak, Tahun and the Tanggal Faktur range; an unchecked GUI filter means "Semua").
- Navigation (`src/actions/einvoice_nav.py`) opens the e-Faktur dashboard, then clicks the `a.tw-sidebar-link` of the list page.
- Filters are set in CoreTax's Filter panel (`nui-grid-filter-panel`). CoreTax adds default filters of its own, so "Semua" cannot be set in the panel: the page hook in `src/actions/list_capture.py` drops those properties from the list request, and the request actually sent is checked against what was asked.
- `docs/superpowers/specs/2026-12-18-coretax-ui-baru-design.md` records the current UI. After login, the browser controller impersonates the represented company (`coretax.auto_impersonate`).

**Config (`src/core/config.py`).** A module-level singleton `config`, loaded at import time. Built-in defaults are deep-merged with `config/settings.yaml`, which falls back to `settings.yaml.example` if the yaml is missing. Paths resolve relative to the executable directory when frozen, else the project root. Access values with dot keys: `config.get("browser.version_main")`.
- `settings.yaml` is gitignored and holds credentials and R2 keys.
- The Settings tab's `save_settings()` writes the **entire merged config**, defaults included, back to `settings.yaml`.
- Credentials actually live under `coretax.accounts`. The `credentials:` block in the example file is unused.
- CoreTax API/page URLs come from the `urls.*` keys.

**Updates and versioning.** The version lives only in `src/__init__.py` (`__version__`). `src/core/updater.py` reads `latest.json` from R2: first the `update.r2.public_custom_domain` URL, then authenticated boto3 using `update.r2.endpoint_url`, `access_key`, `secret_key` and `bucket_name`. It falls back to the `update.path` network share and compares versions with `packaging.version`. It installs by writing a batch script that replaces files and restarts the app. `config/latest.json` is a local copy of the published manifest.

**Utilities.** `src/utils/logger.py` exposes `log` (loguru, falling back to stdlib logging) and writes to `logs/`. `DataHandler` writes outputs under `data/{json,xlsx,pdf}`. `validation_timing.py` provides the randomized delays for NIK/NPWP validation (`validation.*` config). `xml_parser.py` parses CoreTax import-error XML for the XML parser tab.

## Stale documentation

`src/docs/CONTRIBUTING.md` and other files in `src/docs/` mention Playwright. The app now uses Selenium / undetected-chromedriver only, though `ProxyManager` still has a leftover `format_proxy_for_playwright`. Trust the code over these docs.
