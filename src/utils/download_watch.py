"""Helpers for detecting completed browser downloads in a directory."""

import time
from pathlib import Path
from typing import Callable, Optional, Set


def list_completed_files(directory: Path, suffix: str) -> Set[Path]:
    """Return completed files with the given suffix.

    Ignores Office lock files (~$*), partial downloads (*.crdownload),
    temp files (*.tmp) and empty files.
    """
    result: Set[Path] = set()
    try:
        candidates = list(Path(directory).iterdir())
    except OSError:
        return result

    suffix = suffix.lower()
    for path in candidates:
        name = path.name.lower()
        if name.startswith("~$") or name.endswith((".crdownload", ".tmp")):
            continue
        if not name.endswith(suffix):
            continue
        try:
            if path.is_file() and path.stat().st_size > 0:
                result.add(path)
        except OSError:
            continue
    return result


def wait_for_new_file(
    directory: Path,
    suffix: str,
    before: Set[Path],
    timeout: float,
    should_stop: Callable[[], bool],
    poll: float = 0.5,
) -> Optional[Path]:
    """Wait for a file not in `before`; return the oldest new one.

    Returns None on timeout or when should_stop() becomes true.
    """
    deadline = time.monotonic() + timeout
    while True:
        if should_stop():
            return None

        new_files = list_completed_files(directory, suffix) - set(before)
        if new_files:

            def mtime(p: Path) -> float:
                try:
                    return p.stat().st_mtime
                except OSError:
                    return float("inf")

            return min(new_files, key=mtime)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(poll, remaining))


def wait_for_partials_to_settle(
    directory: Path,
    timeout: float,
    should_stop: Optional[Callable[[], bool]] = None,
) -> bool:
    """Wait until no *.crdownload files remain.

    Returns True when none remain, False on timeout or when should_stop()
    becomes true (checked every poll).
    """
    deadline = time.monotonic() + timeout
    while True:
        if should_stop is not None and should_stop():
            return False
        try:
            if not any(Path(directory).glob("*.crdownload")):
                return True
        except OSError:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.2, remaining))
