"""The download actions apply Masa Pajak, Tahun and Tanggal Faktur through invoice_filters."""
from datetime import date
from unittest.mock import MagicMock

import pytest

import src.actions.download_pdf as pdf_mod
import src.actions.download_xlsx as xlsx_mod
import src.actions.download_xml_monitoring as xml_mod
import src.actions.invoice_list as list_mod
from src.actions.invoice_filters import InvoiceFilterError, InvoiceFilters
from src.models.enums import TaxType

ACTIONS = [
    (list_mod, pdf_mod.DownloadPDFAction),
    (xlsx_mod, xlsx_mod.DownloadXLSXAction),
    (xml_mod, xml_mod.DownloadXMLMonitoringAction),
]


@pytest.fixture(params=ACTIONS, ids=lambda p: p[1].__name__)
def action_setup(request, monkeypatch):
    module, action_cls = request.param
    monkeypatch.setattr(module.time, "sleep", lambda *_a, **_k: None)
    apply = MagicMock()
    monkeypatch.setattr(module, "apply_invoice_filters", apply)
    return action_cls, apply


def make(action_cls, **filters):
    return action_cls(TaxType.PAJAK_MASUKAN, MagicMock(), MagicMock(), **filters)


def test_navigate_applies_filters(action_setup):
    action_cls, apply = action_setup
    a = make(
        action_cls,
        masa_pajak_bulan=None,
        masa_pajak_tahun="2026",
        tanggal_faktur_dari=date(2026, 12, 10),
        tanggal_faktur_sampai=date(2026, 12, 11),
    )

    assert a._navigate_and_filter() is True

    apply.assert_called_once_with(
        a.driver, InvoiceFilters(None, "2026", date(2026, 12, 10), date(2026, 12, 11))
    )


def test_navigate_applies_filters_when_all_semua(action_setup):
    action_cls, apply = action_setup
    a = make(action_cls)

    assert a._navigate_and_filter() is True

    apply.assert_called_once_with(a.driver, InvoiceFilters())


def test_filter_error_aborts_action(action_setup):
    action_cls, apply = action_setup
    apply.side_effect = InvoiceFilterError("Filter tidak sesuai di CoreTax: x")
    a = make(action_cls, masa_pajak_bulan="Desember", masa_pajak_tahun="2026")
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))

    assert a._navigate_and_filter() is False

    assert messages[-1] == "ERROR: Gagal menerapkan filter: Filter tidak sesuai di CoreTax: x"


def test_pdf_navigate_installs_capture_before_filters(monkeypatch):
    monkeypatch.setattr(pdf_mod.time, "sleep", lambda *_a, **_k: None)
    order = []
    monkeypatch.setattr(list_mod, "apply_invoice_filters", lambda driver, f: order.append("filters"))
    a = pdf_mod.DownloadPDFAction(TaxType.PAJAK_MASUKAN, MagicMock(), MagicMock())
    a.pdf_api = MagicMock()
    a.pdf_api.install_capture.side_effect = lambda: order.append("capture")

    assert a._navigate_and_filter() is True
    assert order == ["capture", "filters"]


HOME = "https://coretaxdjp.pajak.go.id/home-portal/id-ID/"
EINVOICE_DASHBOARD = "https://coretaxdjp.pajak.go.id/e-invoice-portal/id-ID/e-invoice-dashboard"


def test_navigate_from_home_opens_dashboard_by_url(action_setup):
    """The home portal's new sidebar has no e-Faktur dashboard link (seen live 2026-12-14)."""
    action_cls, _apply = action_setup
    a = make(action_cls)
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = True

    assert a._navigate_and_filter() is True

    a.browser_controller.navigate.assert_called_once_with(EINVOICE_DASHBOARD)
    selectors = [c.args[1] for c in a.driver.find_element.call_args_list]
    assert not any("e-invoice-dashboard" in s for s in selectors)


def test_navigate_reports_failed_dashboard_load(action_setup):
    action_cls, _apply = action_setup
    a = make(action_cls)
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = False
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))

    assert a._navigate_and_filter() is False
    assert "ERROR: Gagal membuka halaman Dashboard" in messages


def test_cek_import_from_home_opens_dashboard_by_url(monkeypatch):
    import src.actions.cek_import_coretax as imp_mod

    monkeypatch.setattr(imp_mod.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(imp_mod, "apply_invoice_filters", MagicMock(), raising=False)
    a = imp_mod.CekImportCoreTaxAction(TaxType.PAJAK_KELUARAN, MagicMock(), "x.xlsx", MagicMock())
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = True

    a._navigate_and_filter()

    a.browser_controller.navigate.assert_called_once_with(EINVOICE_DASHBOARD)


@pytest.mark.parametrize("tax_type, page", [
    (TaxType.PAJAK_KELUARAN, "output-tax"),
    (TaxType.RETUR_PAJAK_MASUKAN, "input-return"),
])
def test_navigate_clicks_the_sidebar_link_of_the_tax_type(action_setup, tax_type, page):
    """Since 2026-12-18 the sidebar links are not inside an li: the link itself is clicked."""
    action_cls, _apply = action_setup
    a = action_cls(tax_type, MagicMock(), MagicMock())
    a.pdf_api = MagicMock()
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = True
    link = a.driver.find_element.return_value

    assert a._navigate_and_filter() is True

    selectors = [c.args[1] for c in a.driver.find_element.call_args_list]
    assert f'a.tw-sidebar-link[href$="/e-invoice-portal/id-ID/{page}"]' in selectors
    link.click.assert_called_once_with()
    link.find_element.assert_not_called()


def test_cek_import_clicks_the_sidebar_link_and_applies_filters(monkeypatch):
    import src.actions.cek_import_coretax as imp_mod

    monkeypatch.setattr(imp_mod.time, "sleep", lambda *_a, **_k: None)
    apply = MagicMock()
    monkeypatch.setattr(imp_mod, "apply_invoice_filters", apply)
    a = imp_mod.CekImportCoreTaxAction(
        TaxType.PAJAK_MASUKAN, MagicMock(), "x.xlsx", MagicMock(),
        masa_pajak_bulan="November", masa_pajak_tahun="2026",
    )
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = True
    link = a.driver.find_element.return_value

    assert a._navigate_and_filter() is True

    selectors = [c.args[1] for c in a.driver.find_element.call_args_list]
    assert 'a.tw-sidebar-link[href$="/e-invoice-portal/id-ID/input-tax"]' in selectors
    link.click.assert_called_once_with()
    apply.assert_called_once_with(a.driver, InvoiceFilters("November", "2026"))


def test_cek_import_filter_error_aborts(monkeypatch):
    import src.actions.cek_import_coretax as imp_mod

    monkeypatch.setattr(imp_mod.time, "sleep", lambda *_a, **_k: None)
    monkeypatch.setattr(imp_mod, "apply_invoice_filters", MagicMock(side_effect=InvoiceFilterError("x")))
    a = imp_mod.CekImportCoreTaxAction(
        TaxType.PAJAK_MASUKAN, MagicMock(), "x.xlsx", MagicMock(),
        masa_pajak_bulan="November", masa_pajak_tahun="2026",
    )
    a.driver.current_url = HOME
    a.browser_controller.navigate.return_value = True
    messages = []
    a.set_progress_callback(lambda m, p=0: messages.append(m))

    assert a._navigate_and_filter() is False
    assert messages[-1] == "ERROR: Gagal menerapkan filter: x"


def test_xlsx_export_button_is_the_new_excel_button():
    """Since 2026-12-18 the list's Excel export is button[title="Ekspor ke Excel"]."""
    a = xlsx_mod.DownloadXLSXAction(TaxType.PAJAK_KELUARAN, MagicMock(), MagicMock())
    button = MagicMock(tag_name="button")
    button.is_displayed.return_value = True
    button.is_enabled.return_value = True
    button.get_attribute.return_value = "ng-btn ng-btn--icon ng-btn--excel"
    a.driver.find_elements.side_effect = lambda by, sel: [button] if sel == 'button[title="Ekspor ke Excel"]' else []

    assert a._find_export_button() is button
