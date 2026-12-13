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


def test_build_options_keeps_covered_window_rendering():
    """A covered Chrome window turns the page hidden and stalls PrimeNG overlays."""
    args = BrowserController()._build_options(headless=False).arguments
    assert "--disable-backgrounding-occluded-windows" in args
    assert "--disable-features=CalculateNativeWinOcclusion" in args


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


# --- navigate(): a page whose load event never fires --------------------------
# The CoreTax login page delivers its DOM in seconds, but one resource keeps the
# `load` event from firing, so driver.get() hits the page-load timeout
# ("Timed out receiving message from renderer").


def _driver_with_ready_state(ready_state, get_error=None):
    from unittest.mock import MagicMock

    driver = MagicMock()
    if get_error is not None:
        driver.get.side_effect = get_error
    scripts = []

    def run_script(script, *args):
        scripts.append(script)
        return ready_state if "readyState" in script else None

    driver.execute_script.side_effect = run_script
    return driver, scripts


def test_navigate_ok():
    from src.core.browser_controller import BrowserController

    bc = BrowserController()
    bc.driver, _ = _driver_with_ready_state("complete")
    assert bc.navigate("https://example.test/") is True
    bc.driver.get.assert_called_once_with("https://example.test/")


def test_navigate_timeout_with_dom_ready_stops_loading_and_continues():
    from selenium.common.exceptions import TimeoutException

    from src.core.browser_controller import BrowserController

    bc = BrowserController()
    bc.driver, scripts = _driver_with_ready_state(
        "interactive", TimeoutException("Timed out receiving message from renderer: 28.837")
    )
    assert bc.navigate("https://example.test/login") is True
    assert any("window.stop()" in s for s in scripts)


def test_navigate_timeout_before_dom_ready_fails():
    from selenium.common.exceptions import TimeoutException

    from src.core.browser_controller import BrowserController

    bc = BrowserController()
    bc.driver, _ = _driver_with_ready_state("loading", TimeoutException("timeout"))
    assert bc.navigate("https://example.test/login") is False


def test_navigate_other_error_fails():
    from selenium.common.exceptions import WebDriverException

    from src.core.browser_controller import BrowserController

    bc = BrowserController()
    bc.driver, _ = _driver_with_ready_state("complete", WebDriverException("net::ERR_NAME_NOT_RESOLVED"))
    assert bc.navigate("https://example.test/") is False
