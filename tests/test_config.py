import copy

import pytest

from src.core.config import Config, config as global_config, normalize_version_main


@pytest.fixture(autouse=True)
def _restore_config_state():
    # Config is a singleton: Config() in these tests is the app-wide instance
    saved = copy.deepcopy(global_config._config)
    saved_error, saved_path = global_config.load_error, global_config.settings_path
    yield
    global_config._config = saved
    global_config.load_error, global_config.settings_path = saved_error, saved_path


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


# --- saving: never overwrite a settings.yaml that could not be read ----------
BROKEN_YAML = "coretax:\n  accounts:\n  - name: 'CAP'\n    username: '1'\n    password: @secret\n"


def test_unreadable_settings_marks_load_error(tmp_path, monkeypatch):
    c = _load_from_yaml(tmp_path, monkeypatch, BROKEN_YAML)
    assert c.load_error is not None
    assert "@" in c.load_error or "token" in c.load_error


def test_save_refused_when_settings_unreadable(tmp_path, monkeypatch):
    from src.core.config import ConfigSaveRefused

    c = _load_from_yaml(tmp_path, monkeypatch, BROKEN_YAML)
    with pytest.raises(ConfigSaveRefused):
        c.save()
    # the user's file is left exactly as it was
    assert (tmp_path / "config" / "settings.yaml").read_text(encoding="utf-8") == BROKEN_YAML


def test_save_writes_settings_in_app_dir_and_round_trips(tmp_path, monkeypatch):
    import yaml

    c = _load_from_yaml(tmp_path, monkeypatch, "coretax:\n  selected_account: 'CAP'\n")
    assert c.load_error is None
    c.set("coretax.accounts", [{"name": "CAP", "username": "1", "password": "@secret"}])
    monkeypatch.chdir(tmp_path.parent)  # a different working directory must not matter
    c.save()
    saved = yaml.safe_load((tmp_path / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert saved["coretax"]["accounts"][0]["password"] == "@secret"
    assert saved["coretax"]["selected_account"] == "CAP"


def test_save_creates_settings_when_only_example_exists(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml.example").write_text("app:\n  theme: blue\n")
    monkeypatch.setattr(Config, "get_executable_dir", lambda self: tmp_path)
    c = Config()
    c.load_config()
    c.save()
    assert (tmp_path / "config" / "settings.yaml").exists()
    assert (tmp_path / "config" / "settings.yaml.example").read_text() == "app:\n  theme: blue\n"


def test_defaults_include_detail_view_urls():
    c = Config()
    c._load_defaults()
    base = "https://coretaxdjp.pajak.go.id/einvoiceportal/api/"
    assert c.get("urls.CORETAX_URL_PK_DETAIL_VIEW") == base + "outputinvoice/view"
    assert c.get("urls.CORETAX_URL_PM_DETAIL_VIEW") == base + "inputinvoice/view"
    assert c.get("urls.CORETAX_URL_RPK_DETAIL_VIEW") == base + "outputreturn/view"
    assert c.get("urls.CORETAX_URL_RPM_DETAIL_VIEW") == base + "inputreturn/view"
