"""Excel reading helpers that never let pandas guess types.

Identifiers such as NPWP, Nomor Faktur and Referensi must stay exactly as
typed in the sheet (leading zeros, 16/17 digit numbers), so everything is
read as text.
"""

import re
from datetime import date, datetime

import pandas as pd

_MIDNIGHT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) 00:00:00(?:\.0+)?$")


def read_excel_text(path, **kwargs) -> pd.DataFrame:
    """Read an Excel file with every cell as text and blanks as ''."""
    return pd.read_excel(path, dtype=str, keep_default_na=False, **kwargs)


def cell_to_text(value) -> str:
    """Convert a cell value to a clean text representation."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date, pd.Timestamp)):
        if pd.isna(value):
            return ""
        return value.strftime("%Y-%m-%d")
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    match = _MIDNIGHT_RE.match(text)
    if match:
        return match.group(1)
    return text
