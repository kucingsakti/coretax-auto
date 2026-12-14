"""Configuration management"""

import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from src.utils.logger import log


def normalize_version_main(value: Any) -> Optional[int]:
    """Normalize browser.version_main to an int, or None for auto-detect.

    None, "" and "auto" (any case) mean auto-detect. Numeric values (int,
    whole float, numeric string) become int. Anything else logs a warning
    and falls back to auto-detect (None).
    """
    if value is None or isinstance(value, bool):
        if value is not None:
            log.warning(f"Invalid browser.version_main {value!r}, using auto-detect")
        return None
    if isinstance(value, str):
        text = value.strip()
        if text == "" or text.lower() == "auto":
            return None
        if text.isascii() and text.isdigit() and int(text) > 0:
            return int(text)
    elif isinstance(value, int) and value > 0:
        return value
    elif isinstance(value, float) and value.is_integer() and value > 0:
        return int(value)
    log.warning(f"Invalid browser.version_main {value!r}, using auto-detect")
    return None


class ConfigSaveRefused(Exception):
    """settings.yaml must not be written (it could not be read, so saving would lose it)."""


class Config:
    """Configuration manager for the application"""

    _instance = None
    _config: Dict[str, Any] = {}
    # Error text when settings.yaml exists but could not be read; saving is refused then
    load_error: Optional[str] = None
    # Where save() writes: settings.yaml in the app folder, even when the example was loaded
    settings_path: Optional[Path] = None

    def __new__(cls):
        """Singleton pattern"""
        if cls._instance is None:
            cls._instance = super(Config, cls).__new__(cls)
        return cls._instance

    def __init__(self):
        """Initialize configuration"""
        if not self._config:
            self.load_config()

    def get_executable_dir(self):
        """Get directory where executable is located"""
        import sys

        if getattr(sys, "frozen", False):
            # Running as executable
            return Path(sys.executable).parent
        else:
            # Running as script
            return Path(__file__).parent.parent.parent

    def load_config(self, config_path: str = "config/settings.yaml"):
        """
        Load configuration from YAML file

        Args:
            config_path: Path to configuration file
        """
        # Always load defaults first
        self._load_defaults()
        self.load_error = None

        try:
            # Get base directory (executable dir or project root)
            base_dir = self.get_executable_dir()
            path = base_dir / config_path
            self.settings_path = path

            # If config doesn't exist, try example file
            if not path.exists():
                example_path = base_dir / f"{config_path}.example"
                if example_path.exists():
                    log.warning(f"Config file not found, using example: {example_path}")
                    path = example_path
                else:
                    log.error(f"No configuration file found at {path}")
                    return

            with open(path, "r", encoding="utf-8") as f:
                loaded_config = yaml.safe_load(f) or {}

            # Merge loaded config into existing defaults
            self._recursive_update(self._config, loaded_config)
            self._normalize_browser_version()

            log.info(f"Configuration loaded from {path}")
        except Exception as e:
            log.error(f"Error loading config: {e}")
            # Defaults are loaded so the app can run, but the file on disk still
            # holds the user's accounts: never overwrite it with these defaults.
            self.load_error = str(e)

    def _normalize_browser_version(self):
        """Coerce legacy browser.version_main values (e.g. '144', '') to int/None"""
        browser = self._config.get("browser")
        if isinstance(browser, dict):
            browser["version_main"] = normalize_version_main(
                browser.get("version_main")
            )

    def _recursive_update(self, d, u):
        """Recursive dictionary update"""
        for k, v in u.items():
            if isinstance(v, dict):
                d[k] = self._recursive_update(d.get(k, {}), v)
            else:
                d[k] = v
        return d

    def _load_defaults(self):
        """Load default configuration"""
        self._config = {
            "proxy": {
                "url": "https://raw.githubusercontent.com/TheSpeedX/SOCKS-List/master/http.txt",
                "timeout": 5,
                "max_retries": 3,
            },
            "browser": {
                "headless": False,
                "timeout": 30000,
                "download_path": "./data",
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "version_main": None,  # None = match the installed Chrome (see chrome_version.py)
            },
            "app": {"log_level": "INFO", "theme": "blue", "appearance": "dark"},
            "update": {
                "mode": "r2",
                "path": ""
            },
            "urls": {
                # CoreTax's <menu>/view APIs used by Ambil Detail Data
                "CORETAX_URL_PK_DETAIL_VIEW": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputinvoice/view",
                "CORETAX_URL_PM_DETAIL_VIEW": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/inputinvoice/view",
                "CORETAX_URL_RPK_DETAIL_VIEW": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/outputreturn/view",
                "CORETAX_URL_RPM_DETAIL_VIEW": "https://coretaxdjp.pajak.go.id/einvoiceportal/api/inputreturn/view",
            },
            "export": {
                "json_indent": 2,
                "xlsx_sheet_name": "CoreTax Data",
                "date_format": "%Y-%m-%d %H:%M:%S",
            },
            "validation": {
                "name_field_timeout_min": 5.0,
                "name_field_timeout_max": 10.0,
                "inter_validation_delay_min": 0.3,
                "inter_validation_delay_max": 1.0,
                "input_delay_min": 2.0,
                "input_delay_max": 3.0,
                "popup_check_timeout": 3.0,
                "popup_check_timeout": 3.0,
                "poll_frequency": 0.3,
                "use_api": True,
            },
            "coretax": {
                "accounts": [
                    {"name": "Default", "username": "", "password": ""}
                ],
                "selected_account": "Default",
                # Tick ALTCHA's 'Saya bukan robot' and click 'Masuk' once it verifies
                "auto_submit_login": False,
                # After login, switch to the second account of the profile menu's
                # impersonate list (the company the login account represents)
                "auto_impersonate": True,
                # Send CoreTax pages a mousemove every minute so the ~15 minute
                # idle sign-out never fires while the app's browser is open
                "keep_session_alive": True,
            }
        }
        log.info("Loaded default configuration")

    def get(self, key: str, default: Any = None) -> Any:
        """
        Get configuration value using dot notation

        Args:
            key: Configuration key (e.g., 'proxy.url')
            default: Default value if key not found

        Returns:
            Configuration value
        """
        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default

        return value

    def set(self, key: str, value: Any):
        """
        Set configuration value using dot notation

        Args:
            key: Configuration key (e.g., 'proxy.url')
            value: Value to set
        """
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    def save(self) -> Path:
        """Write the whole config to settings.yaml in the app folder.

        Raises ConfigSaveRefused when settings.yaml could not be read at load
        time: the in-memory config is then only defaults, and writing it would
        wipe the accounts and keys in the file.
        """
        if self.load_error is not None:
            raise ConfigSaveRefused(
                f"settings.yaml tidak bisa dibaca ({self.load_error}). "
                "Perbaiki file itu lalu buka ulang aplikasi sebelum menyimpan."
            )
        target = self.settings_path or (self.get_executable_dir() / "config" / "settings.yaml")
        if target.name.endswith(".example"):
            raise ConfigSaveRefused(f"Tidak menyimpan ke file contoh: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(self._config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        os.replace(tmp, target)
        log.info(f"Configuration saved to {target}")
        return target

    @property
    def all(self) -> Dict[str, Any]:
        """Get all configuration"""
        return self._config


# Singleton instance
config = Config()
