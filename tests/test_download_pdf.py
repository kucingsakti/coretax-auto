"""Tests for snapshot-based download detection and fatal filter errors (DL-5, DL-7)."""
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.actions import download_pdf as pdf_mod
import src.actions.invoice_list as list_mod
from src.actions import download_xlsx as xlsx_mod
from src.actions.download_pdf import DownloadPDFAction
from src.actions.download_xlsx import DownloadXLSXAction
from src.models.enums import TaxType

REPO_ROOT = Path(__file__).parent.parent

ITEM = {
    "referensi": "REF",
    "tanggal": "01-01-2026",
    "nama_lawan_transaksi": "N",
    "nomor_faktur_pajak": "F",
}

_real_sleep = time.sleep


class SleepBudgetExceeded(BaseException):
    """BaseException so the actions' `except Exception` blocks cannot swallow it."""


class _BoundedTime:
    """Stand-in for an action module's `time`: short, capped sleeps; the rest is real.

    Do not patch `module.time.sleep`: `module.time` is the global time module, so
    that turns every sleep in the process into a no-op (including the helper
    threads below). Any action loop that never exits then spins without pause,
    and each MagicMock call it records adds memory until the machine runs out.
    Here each sleep lasts at most 10 ms, and after MAX_SLEEPS calls the test fails.
    """

    MAX_SLEEPS = 300

    def __init__(self):
        self.calls = 0

    def sleep(self, seconds=0):
        self.calls += 1
        if self.calls > self.MAX_SLEEPS:
            raise SleepBudgetExceeded(
                f"more than {self.MAX_SLEEPS} sleep() calls: "
                "the code under test is probably stuck in a loop"
            )
        _real_sleep(min(max(seconds, 0), 0.01))

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def pdf_action(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_mod, "time", _BoundedTime())
    monkeypatch.setattr(list_mod, "time", _BoundedTime())
    a = DownloadPDFAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())
    a.pdf_dir = tmp_path
    a.data_handler = MagicMock()
    return a


def _wire_row(action, on_click):
    """Make the mocked driver return one row whose button click calls on_click."""
    button = MagicMock()
    button.click.side_effect = on_click
    action.driver.find_elements.return_value = [MagicMock()]
    action.find_download_button_in_row = lambda row: button
    return button


def test_late_file_not_attributed_to_next_row(pdf_action, tmp_path):
    # Row 5 times out; its file completes later. Row 6 must get its own file,
    # not the orphan from row 5.
    pdf_action.row_download_timeout = 0.6
    renamed = []
    pdf_action._rename_file = lambda f, ref, *a, **k: renamed.append((f.name, ref)) or f

    def write_after(name, delay):
        def run():
            time.sleep(delay)
            (tmp_path / name).write_bytes(b"%PDF")

        threading.Thread(target=run).start()

    _wire_row(pdf_action, lambda: write_after("row5.pdf", 1.0))
    ok, found = pdf_action._process_single_row(0, 10, 1, 0, dict(ITEM, referensi="R5"))
    assert (ok, found) == (False, True)
    time.sleep(1.2)
    assert (tmp_path / "row5.pdf").exists()

    _wire_row(pdf_action, lambda: write_after("row6.pdf", 0.3))
    ok, found = pdf_action._process_single_row(0, 10, 1, 0, dict(ITEM, referensi="R6"))
    assert ok is True
    assert renamed == [("row6.pdf", "R6")]


def test_orphan_file_logged_once(pdf_action, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(pdf_mod.log, "warning", lambda m, *a, **k: warnings.append(m))
    pdf_action._rename_file = lambda f, *a, **k: f
    pdf_action._seen_files = set()
    (tmp_path / "late.pdf").write_bytes(b"%PDF")

    _wire_row(pdf_action, lambda: (tmp_path / "new.pdf").write_bytes(b"%PDF"))
    pdf_action._process_single_row(0, 1, 1, 0, dict(ITEM))
    _wire_row(pdf_action, lambda: (tmp_path / "new2.pdf").write_bytes(b"%PDF"))
    pdf_action._process_single_row(0, 1, 1, 0, dict(ITEM))

    orphans = [m for m in warnings if "File yatim" in m]
    assert orphans == ["File yatim (download terlambat): late.pdf"]


def test_stop_during_wait_reports_stopped_not_timeout(pdf_action):
    messages = []
    pdf_action.set_progress_callback(lambda m, p: messages.append(m))
    pdf_action.set_stop_flag(False)
    _wire_row(pdf_action, lambda: pdf_action.set_stop_flag(True))
    t = time.monotonic()
    ok, found = pdf_action._process_single_row(0, 1, 1, 0, dict(ITEM))
    assert (ok, found) == (False, True)
    assert time.monotonic() - t < 2
    assert any("dihentikan" in m for m in messages)


def test_no_invalid_css_selectors_in_actions():
    src = "".join(
        p.read_text(encoding="utf-8") for p in (REPO_ROOT / "src" / "actions").glob("*.py")
    )
    assert 'a[href*".pdf"]' not in src and ":contains(" not in src




def test_navigation_failure_aborts_pdf(pdf_action):
    pdf_action.driver.find_element.side_effect = RuntimeError("no menu")
    assert pdf_action._navigate_and_filter() is False


def test_manual_click_queue_drained_and_attributed(pdf_action, tmp_path):
    queue = [
        {"referensi": "A", "tanggal": "t", "nama_lawan_transaksi": "n", "nomor_faktur_pajak": "f"},
        {"referensi": "B", "tanggal": "t", "nama_lawan_transaksi": "n", "nomor_faktur_pajak": "f"},
    ]
    scripts = []

    def execute_script(script, *a):
        scripts.append(script)
        if "_clickQueue.splice" in script:
            out = list(queue)
            queue.clear()
            if out:
                (tmp_path / "a.pdf").write_bytes(b"%PDF")
                (tmp_path / "b.pdf").write_bytes(b"%PDF")
                os.utime(tmp_path / "a.pdf", (1, 1))
                os.utime(tmp_path / "b.pdf", (2, 2))
            return out
        return None

    pdf_action.driver.execute_script.side_effect = execute_script
    pdf_action._navigate_and_filter = lambda: True
    renamed = []

    def rename(f, ref, *a, **k):
        renamed.append((f.name, ref))
        if len(renamed) == 2:
            pdf_action.set_stop_flag(True)
        return f

    pdf_action._rename_file = rename
    pdf_action._execute_manual()
    assert renamed == [("a.pdf", "A"), ("b.pdf", "B")]
    assert not any("_lastMethodClickData" in s for s in scripts)


def _xlsx_action(tmp_path, monkeypatch):
    monkeypatch.setattr(xlsx_mod, "time", _BoundedTime())
    a = DownloadXLSXAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())
    a.xlsx_dir = tmp_path
    a.data_handler = MagicMock()
    return a




def test_xlsx_auto_uses_snapshot_not_count(tmp_path, monkeypatch):
    a = _xlsx_action(tmp_path, monkeypatch)
    (tmp_path / "old.xlsx").write_bytes(b"x")
    a._navigate_and_filter = lambda: True
    a.wait_for_element = lambda *_a, **_k: True
    a.navigate_next_page = lambda: False
    btn = MagicMock()
    btn.click.side_effect = lambda: (tmp_path / "dl.xlsx").write_bytes(b"x")
    a._find_export_button = lambda: btn
    renamed = []
    a._rename_downloaded_file = lambda f: renamed.append(f.name) or f
    assert a._execute_auto() is True
    assert renamed == ["dl.xlsx"]


def test_xlsx_auto_stop_reports_stopped(tmp_path, monkeypatch):
    a = _xlsx_action(tmp_path, monkeypatch)
    messages = []
    a.set_progress_callback(lambda m, p: messages.append(m))
    a._navigate_and_filter = lambda: True
    a.wait_for_element = lambda *_a, **_k: True
    btn = MagicMock()
    btn.click.side_effect = lambda: a.set_stop_flag(True)
    a._find_export_button = lambda: btn
    t = time.monotonic()
    assert a._execute_auto() is False
    assert time.monotonic() - t < 2
    assert any("dihentikan" in m for m in messages)


def test_rename_file_moves_into_type_and_date_folder(pdf_action, tmp_path):
    src = tmp_path / "x.pdf"
    src.write_bytes(b"%PDF")
    out = pdf_action._rename_file(src, "REF", "11-12-2026", "N", "F")
    assert out == tmp_path / "pajak_keluaran" / "2026-12-11" / "pk-REF-11-12-2026-N-F.pdf"
    assert out.exists() and not src.exists()


def test_rename_file_takes_the_new_slash_date(pdf_action, tmp_path):
    """Since 2026-12-18 the table shows Tanggal Faktur as dd/mm/yyyy."""
    src = tmp_path / "x.pdf"
    src.write_bytes(b"%PDF")
    out = pdf_action._rename_file(src, "REF", "11/12/2026", "N", "F")
    assert out == tmp_path / "pajak_keluaran" / "2026-12-11" / "pk-REF-11-12-2026-N-F.pdf"


def test_rename_file_unreadable_date_goes_to_tanpa_tanggal(pdf_action, tmp_path):
    src = tmp_path / "x.pdf"
    src.write_bytes(b"%PDF")
    assert pdf_action._rename_file(src, "REF", "unknown", "N", "F").parent.name == "tanpa-tanggal"


def test_rename_file_numbers_duplicates(pdf_action, tmp_path):
    for name in ("a.pdf", "b.pdf"):
        (tmp_path / name).write_bytes(b"%PDF")
    pdf_action._rename_file(tmp_path / "a.pdf", "REF", "11-12-2026", "N", "F")
    out = pdf_action._rename_file(tmp_path / "b.pdf", "REF", "11-12-2026", "N", "F")
    assert out.name == "pk-REF-11-12-2026-N-F_1.pdf"


def test_navigation_click_intercepted_falls_back_to_js(pdf_action, monkeypatch):
    """A scrolled page puts the sidebar under the fixed top bar (seen live 2026-12-13)."""
    from selenium.common.exceptions import ElementClickInterceptedException

    monkeypatch.setattr(list_mod, "apply_invoice_filters", lambda driver, filters: None)
    link = MagicMock()
    link.click.side_effect = ElementClickInterceptedException("covered by .tw-bar-top")
    pdf_action.driver.find_element.return_value = link
    pdf_action.pdf_api = MagicMock()

    assert pdf_action._navigate_and_filter() is True
    pdf_action.driver.execute_script.assert_any_call("arguments[0].click();", link)


def test_rename_file_caps_long_reference_and_name(pdf_action, tmp_path):
    src = tmp_path / "x.pdf"
    src.write_bytes(b"%PDF")
    out = pdf_action._rename_file(src, "R" * 200, "11-12-2026", "N" * 200, "F")
    assert out.name == f"pk-{'R' * 50}-11-12-2026-{'N' * 50}-F.pdf"
