"""ChromeDriver cache: one patched driver per Chrome major version, reused across launches.

Without it, undetected_chromedriver deletes and re-downloads its driver on every
launch (152s on a slow connection).
"""
import pytest

import src.core.browser_controller as bc_module
from src.core import chromedriver_cache
from src.core.browser_controller import BrowserController

# Same shape as the block uc patches out of a real chromedriver binary.
UNPATCHED_DRIVER = b"MZ...{window.cdc_adoQpoasnfa76pfcZLmcfl_Array = window.Array;}...end"


def fake_download(calls):
    def download(major, dest):
        calls.append(major)
        dest.write_bytes(UNPATCHED_DRIVER)

    return download


def no_download(major, dest):
    raise AssertionError("must not download when the driver is cached")


def is_patched(path):
    return b"undetected chromedriver" in path.read_bytes()


def test_first_launch_downloads_and_patches(tmp_path):
    calls = []
    path = chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=fake_download(calls))

    assert calls == [158]
    assert path is not None and path.name == chromedriver_cache.driver_filename(158)
    assert path.exists() and is_patched(path)


def test_cached_driver_reused_without_download(tmp_path):
    first = chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=fake_download([]))
    second = chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=no_download)

    assert second == first


def test_cached_but_unpatched_driver_is_patched_not_redownloaded(tmp_path):
    (tmp_path / chromedriver_cache.driver_filename(158)).write_bytes(UNPATCHED_DRIVER)

    path = chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=no_download)

    assert is_patched(path)


def test_new_chrome_major_downloads_and_prunes_old_driver(tmp_path):
    old = chromedriver_cache.ensure_driver(157, cache_dir=tmp_path, download=fake_download([]))
    calls = []
    new = chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=fake_download(calls))

    assert calls == [158]
    assert new.exists() and not old.exists()


def test_unknown_version_leaves_download_to_uc(tmp_path):
    assert chromedriver_cache.ensure_driver(None, cache_dir=tmp_path, download=no_download) is None


def test_failed_download_returns_none_and_leaves_no_driver(tmp_path):
    def broken(major, dest):
        dest.write_bytes(b"partial")
        raise OSError("connection reset")

    assert chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=broken) is None
    assert not (tmp_path / chromedriver_cache.driver_filename(158)).exists()
    # the next launch must retry the download rather than use a partial file
    calls = []
    assert chromedriver_cache.ensure_driver(158, cache_dir=tmp_path, download=fake_download(calls))
    assert calls == [158]


class FakeConfig:
    def get(self, key, default=None):
        return None if key == "browser.version_main" else default


@pytest.mark.parametrize("launcher", ["_try_launch_undetected", "_try_launch_minimal"])
def test_uc_launch_uses_cached_driver(monkeypatch, tmp_path, launcher):
    cached = tmp_path / "chromedriver_158.exe"
    monkeypatch.setattr(bc_module, "config", FakeConfig())
    monkeypatch.setattr(bc_module, "detect_chrome_major", lambda: 158)
    monkeypatch.setattr(bc_module, "ensure_driver", lambda major: cached if major == 158 else None)
    calls = []
    monkeypatch.setattr(bc_module.uc, "Chrome", lambda **kw: calls.append(kw) or object())

    bc = BrowserController()
    if launcher == "_try_launch_undetected":
        assert bc._try_launch_undetected(bc._build_options()) is True
    else:
        assert bc._try_launch_minimal() is True

    assert calls[0]["driver_executable_path"] == str(cached)
    assert calls[0]["version_main"] == 158


def test_uc_downloads_itself_when_cache_unavailable(monkeypatch):
    monkeypatch.setattr(bc_module, "config", FakeConfig())
    monkeypatch.setattr(bc_module, "detect_chrome_major", lambda: 158)
    monkeypatch.setattr(bc_module, "ensure_driver", lambda major: None)
    calls = []
    monkeypatch.setattr(bc_module.uc, "Chrome", lambda **kw: calls.append(kw) or object())

    bc = BrowserController()
    assert bc._try_launch_undetected(bc._build_options()) is True
    assert calls[0]["driver_executable_path"] is None
