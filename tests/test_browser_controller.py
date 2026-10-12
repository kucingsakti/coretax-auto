from pathlib import Path
from unittest.mock import MagicMock

import undetected_chromedriver as uc

from src.core.browser_controller import BrowserController


def test_build_options_is_uc_compatible():
    opts = BrowserController()._build_options(headless=True)
    assert isinstance(opts, uc.ChromeOptions)
    assert "excludeSwitches" not in opts.experimental_options and "useAutomationExtension" not in opts.experimental_options
    assert any(a.startswith("--headless") for a in opts.arguments)
    assert opts.experimental_options["prefs"]["download.default_directory"].endswith(str(Path("data/pdf")))


def test_each_attempt_gets_fresh_options():
    bc = BrowserController()
    assert bc._build_options(False) is not bc._build_options(False)


def test_set_download_dir_calls_cdp(tmp_path):
    bc = BrowserController()
    bc.driver = MagicMock()
    assert bc.set_download_dir(tmp_path / "xlsx") is True
    bc.driver.execute_cdp_cmd.assert_called_once_with(
        "Page.setDownloadBehavior",
        {"behavior": "allow", "downloadPath": str((tmp_path / "xlsx").resolve())},
    )


def test_set_download_dir_without_driver_returns_false(tmp_path):
    assert BrowserController().set_download_dir(tmp_path / "x") is False


def test_set_download_dir_cdp_error_returns_false(tmp_path):
    bc = BrowserController()
    bc.driver = MagicMock()
    bc.driver.execute_cdp_cmd.side_effect = RuntimeError("boom")
    assert bc.set_download_dir(tmp_path / "x") is False


def test_close_clears_driver():
    bc = BrowserController()
    bc.driver = MagicMock()
    bc.is_running = True
    bc.close()
    assert bc.driver is None and bc.is_running is False
