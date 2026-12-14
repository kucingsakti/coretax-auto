"""Status WP in the Cek NIK/NPWP table, Excel export and Excel import (synthetic data)."""
import threading
import types

import pandas as pd
import pytest

import src.gui.app as app_mod

EXPORT_COLUMNS = ["NIK", "NIK Valid", "NPWP", "NPWP (Formatted)", "NPWP Valid", "Nama", "Status WP", "Status"]


@pytest.fixture
def nik_data(gui_app):
    """Restore the shared window's NIK rows and table after the test."""
    saved = gui_app.nik_npwp_data
    gui_app.nik_npwp_data = []
    yield gui_app
    gui_app.nik_npwp_data = saved
    gui_app.refresh_nik_npwp_table()


def test_nik_table_has_status_wp_column(gui_app):
    assert tuple(gui_app.tree["columns"]) == ("No", "NIK", "NPWP", "Nama", "Status WP", "Status")


def test_refresh_shows_status_wp(nik_data):
    app = nik_data
    app.nik_npwp_data = [{"nik": "3201234567890123", "npwp": "", "nama": "BUDI",
                          "status_wp": "INACTIVE", "status": "Valid"}]
    app.refresh_nik_npwp_table()
    (item,) = app.tree.get_children()
    assert [str(v) for v in app.tree.item(item, "values")] == [
        "1", "3201234567890123", "", "BUDI", "INACTIVE", "Valid"
    ]


def test_export_writes_status_wp(nik_data, tmp_path, monkeypatch):
    app = nik_data
    target = tmp_path / "out.xlsx"
    monkeypatch.setattr(app_mod.filedialog, "asksaveasfilename", lambda **_: str(target))
    app.nik_npwp_data = [{"nik": "3201234567890123", "npwp": "", "nama": "BUDI",
                          "status_wp": "INACTIVE", "status": "Valid"}]
    app.export_to_xlsx()
    df = pd.read_excel(target, dtype=str).fillna("")
    assert list(df.columns) == EXPORT_COLUMNS
    assert df.loc[0, "Status WP"] == "INACTIVE" and df.loc[0, "Nama"] == "BUDI"


def test_import_keeps_status_wp_of_valid_rows(nik_data, tmp_path, monkeypatch):
    app = nik_data
    source = tmp_path / "in.xlsx"
    pd.DataFrame(
        [["3201234567890123", "", "BUDI", "ACTIVE", "Valid"],
         ["3201234567890124", "", "", "INACTIVE", ""]],
        columns=["NIK", "NPWP", "Nama", "Status WP", "Status"],
    ).to_excel(source, index=False)

    class SyncThread:
        def __init__(self, target=None, daemon=None, **_):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(app_mod.filedialog, "askopenfilename", lambda **_: str(source))
    monkeypatch.setattr(app_mod, "threading", types.SimpleNamespace(
        Thread=SyncThread, current_thread=threading.current_thread, main_thread=threading.main_thread))
    app.import_excel()
    assert [r["status_wp"] for r in app.nik_npwp_data] == ["ACTIVE", ""]
    assert app.nik_npwp_data[0]["status"] == "Valid" and app.nik_npwp_data[0]["nama"] == "BUDI"
