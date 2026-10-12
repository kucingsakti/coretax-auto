import copy

import pytest

from src.core.config import Config, config as global_config, normalize_version_main


@pytest.fixture(autouse=True)
def _restore_config_state():
    saved = copy.deepcopy(global_config._config)
    yield
    global_config._config = saved


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, None),
        ("", None),
        ("auto", None),
        ("AUTO", None),
        (144, 144),
        ("144", 144),
        (" 144 ", 144),
        (144.0, 144),
        ("abc", None),
    ],
)
def test_normalize_version_main(raw, expected):
    assert normalize_version_main(raw) == expected


def _load_from_yaml(tmp_path, monkeypatch, text):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(Config, "get_executable_dir", lambda self: tmp_path)
    c = Config()
    c.load_config()
    return c


def test_legacy_string_version_main_is_loaded_as_int(tmp_path, monkeypatch):
    # Review Focus 1: old settings.yaml with version_main: '144'
    c = _load_from_yaml(tmp_path, monkeypatch, "browser:\n  version_main: '144'\n")
    assert c.get("browser.version_main") == 144


def test_legacy_empty_string_version_main_is_auto(tmp_path, monkeypatch):
    c = _load_from_yaml(tmp_path, monkeypatch, "browser:\n  version_main: ''\n")
    assert c.get("browser.version_main") is None


def test_default_version_main_is_auto(tmp_path, monkeypatch):
    c = _load_from_yaml(tmp_path, monkeypatch, "app:\n  theme: blue\n")
    assert c.get("browser.version_main") is None
