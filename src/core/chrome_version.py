"""Detect the installed Chrome major version.

undetected_chromedriver with version_main=None downloads the newest Stable
ChromeDriver instead of the one matching the installed Chrome, so the session
fails whenever the local Chrome is behind Stable. Passing the installed major
version makes it download the matching driver.
"""
import os
import re
import subprocess
import sys
from typing import Optional

import undetected_chromedriver as uc

from src.utils.logger import log

_VERSION_RE = re.compile(r"(\d+)\.\d+\.\d+\.\d+")


def parse_major(text: str) -> Optional[int]:
    """Major version from output like 'Google Chrome 158.0.8127.109'."""
    match = _VERSION_RE.search(text or "")
    return int(match.group(1)) if match else None


def windows_file_version_major(path: str) -> Optional[int]:
    """Major part of the FileVersion in an .exe's version resource (Windows only)."""
    import ctypes
    from ctypes import wintypes

    version_dll = ctypes.WinDLL("version")
    version_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, wintypes.LPDWORD]
    version_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version_dll.GetFileVersionInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    ]
    version_dll.GetFileVersionInfoW.restype = wintypes.BOOL
    version_dll.VerQueryValueW.argtypes = [
        wintypes.LPCVOID, wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT),
    ]
    version_dll.VerQueryValueW.restype = wintypes.BOOL

    size = version_dll.GetFileVersionInfoSizeW(path, None)
    if not size:
        return None
    buffer = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(path, 0, size, buffer):
        return None
    fixed_info = wintypes.LPVOID()
    length = wintypes.UINT()
    if not version_dll.VerQueryValueW(buffer, "\\", ctypes.byref(fixed_info), ctypes.byref(length)):
        return None
    if length.value < 16:
        return None
    # VS_FIXEDFILEINFO starts with dwSignature, dwStrucVersion, dwFileVersionMS, dwFileVersionLS
    fields = ctypes.cast(fixed_info, ctypes.POINTER(wintypes.DWORD * 4)).contents
    return (fields[2] >> 16) or None


def _version_from_cli(path: str) -> Optional[int]:
    result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15)
    return parse_major(result.stdout)


def detect_chrome_major(chrome_path: Optional[str] = None) -> Optional[int]:
    """Installed Chrome major version, or None when it cannot be determined.

    Uses the same chrome executable that undetected_chromedriver launches.
    """
    try:
        path = chrome_path or uc.find_chrome_executable()
        if not path or not os.path.isfile(path):
            log.warning("Chrome executable not found; ChromeDriver version will not be pinned")
            return None
        if sys.platform == "win32":
            major = windows_file_version_major(path)
        else:
            major = _version_from_cli(path)
        if major:
            log.info(f"Detected installed Chrome {major} at {path}")
        else:
            log.warning(f"Could not read Chrome version from {path}")
        return major
    except Exception as e:
        log.warning(f"Chrome version detection failed: {e}")
        return None
