"""CoreTax tab: checkboxes turn the Masa Pajak and Tanggal Faktur filters on and off;
"Gunakan proxy" starts unchecked."""
from contextlib import contextmanager
from datetime import date

from src.actions.invoice_filters import InvoiceFilters


@contextmanager
def filters_set(app, masa, tanggal, bulan="Januari", tahun="2026", dari="", sampai=""):
    """Click the checkboxes to the wanted state and fill the inputs; restore the defaults after."""
    def click_to(check, var, value):
        if var.get() != value:
            check.toggle()

    click_to(app.masa_filter_check, app.masa_filter_var, True)
    click_to(app.tanggal_filter_check, app.tanggal_filter_var, True)
    app.bulan_var.set(bulan)
    app.tahun_var.set(tahun)
    for entry, text in ((app.tanggal_dari_entry, dari), (app.tanggal_sampai_entry, sampai)):
        entry.delete(0, "end")
        if text:
            entry.insert(0, text)
    click_to(app.masa_filter_check, app.masa_filter_var, masa)
    click_to(app.tanggal_filter_check, app.tanggal_filter_var, tanggal)
    try:
        yield
    finally:
        click_to(app.masa_filter_check, app.masa_filter_var, True)
        click_to(app.tanggal_filter_check, app.tanggal_filter_var, True)
        app.tanggal_dari_entry.delete(0, "end")
        app.tanggal_sampai_entry.delete(0, "end")
        app.bulan_var.set("Januari")
        click_to(app.masa_filter_check, app.masa_filter_var, False)


def test_gunakan_proxy_unchecked_by_default(gui_app):
    assert gui_app.use_proxy_var.get() is False
    assert gui_app.use_proxy_var_nik.get() is False
    assert gui_app.use_proxy_import_var.get() is False


def test_filter_checkbox_defaults(gui_app):
    assert gui_app.masa_filter_var.get() is False
    assert gui_app.tanggal_filter_var.get() is True
    assert gui_app.masa_filter_check.cget("text") == "Masa Pajak"
    assert gui_app.tanggal_filter_check.cget("text") == "Tanggal Faktur Pajak"
    assert gui_app.bulan_dropdown.cget("state") == "disabled"
    assert gui_app.tahun_dropdown.cget("state") == "disabled"
    assert gui_app.tanggal_dari_entry.cget("state") == "normal"
    assert gui_app.tanggal_sampai_entry.cget("state") == "normal"


def test_checkboxes_enable_and_disable_inputs(gui_app):
    with filters_set(gui_app, masa=True, tanggal=False):
        assert gui_app.bulan_dropdown.cget("state") == "normal"
        assert gui_app.tahun_dropdown.cget("state") == "normal"
        assert gui_app.tanggal_dari_entry.cget("state") == "disabled"
        assert gui_app.tanggal_sampai_entry.cget("state") == "disabled"


def test_unchecked_masa_reads_as_semua(gui_app):
    with filters_set(gui_app, masa=False, tanggal=True, dari="10-12-2026"):
        assert gui_app._read_invoice_filters() == InvoiceFilters(
            None, None, date(2026, 12, 10), date(2026, 12, 10)
        )


def test_unchecked_tanggal_reads_as_semua(gui_app):
    with filters_set(gui_app, masa=True, tanggal=False, bulan="Desember", dari="10-12-2026"):
        assert gui_app._read_invoice_filters() == InvoiceFilters("Desember", "2026", None, None)


def test_both_unchecked_reads_as_no_filter(gui_app):
    with filters_set(gui_app, masa=False, tanggal=False, dari="10-12-2026"):
        assert gui_app._read_invoice_filters() == InvoiceFilters()


def test_checked_tanggal_without_dates_is_an_error(gui_app):
    with filters_set(gui_app, masa=False, tanggal=True):
        assert gui_app._read_invoice_filters() is None
        assert "Isi Tanggal Faktur Dari/Sampai, atau matikan filternya" in (
            gui_app.log_panel.preview_label.cget("text")
        )
