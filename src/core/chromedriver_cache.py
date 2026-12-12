"""Keep one patched ChromeDriver per Chrome major version and reuse it.

Left alone, undetected_chromedriver deletes its driver and downloads a fresh
one on every launch. Given a driver_executable_path that is already patched,
it uses that file as is, so the download only happens when Chrome's major
version changes.
"""
import os
import sys
from pathlib import Path
from typing import Callable, Optional

from undetected_chromedriver.patcher import Patcher

from src.utils.logger import log

_EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""


def driver_filename(major: int) -> str:
    return f"chromedriver_{major}{_EXE_SUFFIX}"


def default_cache_dir() -> Path:
    """undetected_chromedriver's own data folder (%APPDATA%\\undetected_chromedriver on Windows)."""
    return Path(Patcher.data_path)


def _download_with_uc(major: int, dest: Path) -> None:
    """Download the newest ChromeDriver for `major` from Chrome for Testing into `dest`."""
    patcher = Patcher(executable_path=str(dest), version_main=major)
    patcher.version_full = patcher.fetch_release_number()
    patcher.unzip_package(patcher.fetch_package())


def _is_patched(path: Path) -> bool:
    return Patcher(executable_path=str(path)).is_binary_patched(str(path))


def _patch(path: Path) -> None:
    Patcher(executable_path=str(path)).patch_exe()


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _prune(cache_dir: Path, keep: Path) -> None:
    """Delete drivers for other Chrome versions; skip any still in use."""
    for old in cache_dir.glob("chromedriver_*"):
        if old == keep:
            continue
        try:
            old.unlink()
            log.info(f"Removed old ChromeDriver {old.name}")
        except OSError:
            pass


def ensure_driver(
    major: Optional[int],
    cache_dir: Optional[Path] = None,
    download: Optional[Callable[[int, Path], None]] = None,
) -> Optional[Path]:
    """Path to a patched ChromeDriver for Chrome `major`, downloading it only if missing.

    Returns None when the version is unknown or the driver cannot be prepared;
    the caller then lets undetected_chromedriver download one itself.
    """
    if not major:
        return None
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    download = download or _download_with_uc
    target = cache_dir / driver_filename(major)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            log.info(f"Using cached ChromeDriver {major}: {target}")
        else:
            # Download under another name so an interrupted download is never reused.
            partial = cache_dir / f"chromedriver_{major}.partial{_EXE_SUFFIX}"
            _remove(partial)
            log.info(f"Downloading ChromeDriver {major}...")
            try:
                download(major, partial)
                os.replace(partial, target)
            finally:
                _remove(partial)
        if not _is_patched(target):
            _patch(target)
        _prune(cache_dir, keep=target)
        return target
    except Exception as e:
        log.warning(f"Could not prepare cached ChromeDriver {major}: {e}")
        return None
