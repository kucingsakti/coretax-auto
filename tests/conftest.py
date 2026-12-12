"""
Pytest configuration and fixtures for CoreTax Auto test suite.
"""
import faulthandler
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# Add repo root to sys.path for imports
REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT))

# Hard per-test limit: a test that hangs gets its traceback printed and the run
# is killed, instead of spinning (and growing memory) until the machine dies.
TEST_TIMEOUT_SECONDS = float(os.environ.get("CORETAX_TEST_TIMEOUT", "60"))


@pytest.fixture(autouse=True)
def _hard_test_timeout():
    faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


@pytest.fixture(autouse=True)
def _no_chromedriver_download(monkeypatch):
    """Keep launch tests off the network: no ChromeDriver is cached or downloaded.

    Tests of the cache itself call src.core.chromedriver_cache directly.
    """
    import src.core.browser_controller as bc_module

    monkeypatch.setattr(bc_module, "ensure_driver", lambda major: None)


@pytest.fixture(scope="session")
def gui_app():
    """The main window at its minimum size (900x600), using the example config.

    One window for the whole run: Tk on Windows intermittently fails to create a
    second interpreter in the same process ("Can't find a usable tk.tcl").
    Skipped when there is no display. The real settings.yaml is reloaded afterwards.
    """
    import tkinter as tk

    from src.core.config import config
    from src.gui.app import CoreTaxAutoGUI

    config.load_config(str(REPO_ROOT / "config" / "settings.yaml.example"))
    original_check_update = CoreTaxAutoGUI.check_update
    CoreTaxAutoGUI.check_update = lambda self, silent=False: None
    try:
        app = CoreTaxAutoGUI()
    except tk.TclError as e:
        CoreTaxAutoGUI.check_update = original_check_update
        config.load_config()
        pytest.skip(f"no display: {e}")
    app.geometry("900x600")
    app.update()
    yield app
    app.destroy()
    CoreTaxAutoGUI.check_update = original_check_update
    config.load_config()


@pytest.fixture
def fully_visible():
    """Assert that a widget is mapped and lies entirely inside the app window."""

    def check(app, widget):
        app.update()
        assert widget.winfo_ismapped(), f"{widget} is not shown"
        ax, ay = app.winfo_rootx(), app.winfo_rooty()
        aw, ah = app.winfo_width(), app.winfo_height()
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        w, h = widget.winfo_width(), widget.winfo_height()
        assert ax <= x and ay <= y and x + w <= ax + aw and y + h <= ay + ah, (
            f"{widget} at ({x},{y},{w}x{h}) is outside the window ({ax},{ay},{aw}x{ah})"
        )

    return check


@pytest.fixture
def fake_driver():
    """
    Provides a mocked Selenium WebDriver for testing.

    Returns:
        MagicMock: A mock WebDriver instance
    """
    return MagicMock()
