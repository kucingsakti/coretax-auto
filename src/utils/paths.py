"""Path helpers that do not depend on the current working directory."""

import sys
from pathlib import Path


def get_app_dir() -> Path:
    """Return the application folder: exe folder when frozen, repo root otherwise."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent.parent
