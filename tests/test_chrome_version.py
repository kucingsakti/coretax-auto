"""Chrome major-version detection, used to pick the matching ChromeDriver.

undetected_chromedriver with version_main=None downloads the newest Stable
ChromeDriver, which refuses to start when the installed Chrome is one release
behind ("This version of ChromeDriver only supports Chrome version N").
"""
import sys

import pytest

import src.core.browser_controller as bc_module
from src.core import chrome_version
from src.core.browser_controller import BrowserController


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Google Chrome 158.0.8127.109", 158),
        ("Chromium 147.0.7727.55 snap", 147),
        ("158.0.8127.109", 158),
        ("", None),
        ("Google Chrome", None),
    ],
)
def test_parse_major(text, expected):
    assert chrome_version.parse_major(text) == expected


@pytest.mark.skipif(sys.platform != "win32", reason="reads the Windows PE version resource")
def test_windows_file_version_major_reads_exe_resource():
    # python.exe carries a version resource whose major part is Python's major version
    assert chrome_version.windows_file_version_major(sys.executable) == sys.version_info.major


def test_detect_returns_none_for_missing_executable(tmp_path):
    assert chrome_version.detect_chrome_major(str(tmp_path / "missing" / "chrome.exe")) is None


class FakeConfig:
    def __init__(self, version_main):
        self.version_main = version_main

    def get(self, key, default=None):
        return self.version_main if key == "browser.version_main" else default


def test_auto_version_uses_installed_chrome(monkeypatch):
    monkeypatch.setattr(bc_module, "config", FakeConfig(None))
    monkeypatch.setattr(bc_module, "detect_chrome_major", lambda: 158)
    assert BrowserController()._resolve_version_main() == 158


def test_pinned_version_wins_over_detection(monkeypatch):
    monkeypatch.setattr(bc_module, "config", FakeConfig(150))

    def fail():
        raise AssertionError("detection must not run when version is pinned")

    monkeypatch.setattr(bc_module, "detect_chrome_major", fail)
    assert BrowserController()._resolve_version_main() == 150


def test_undetectable_chrome_falls_back_to_uc_auto(monkeypatch):
    monkeypatch.setattr(bc_module, "config", FakeConfig(None))
    monkeypatch.setattr(bc_module, "detect_chrome_major", lambda: None)
    assert BrowserController()._resolve_version_main() is None


@pytest.mark.parametrize("launcher", ["_try_launch_undetected", "_try_launch_minimal"])
def test_uc_launch_gets_installed_chrome_version(monkeypatch, launcher):
    monkeypatch.setattr(bc_module, "config", FakeConfig(None))
    monkeypatch.setattr(bc_module, "detect_chrome_major", lambda: 158)
    calls = []
    monkeypatch.setattr(bc_module.uc, "Chrome", lambda **kw: calls.append(kw) or object())

    bc = BrowserController()
    if launcher == "_try_launch_undetected":
        ok = bc._try_launch_undetected(bc._build_options())
    else:
        ok = bc._try_launch_minimal()

    assert ok is True
    assert calls[0]["version_main"] == 158
