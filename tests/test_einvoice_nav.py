"""Opening e-Faktur pages from the CoreTax home portal and from inside e-Faktur.

Since 2026-12 the home portal's sidebar shows e-Faktur as a button with no
link, so the dashboard is opened by URL from there. Since 2026-12-18 the
e-Faktur sidebar links are `a.tw-sidebar-link` inside a div, not inside an
`li`: the link itself is clicked.
"""
from unittest.mock import MagicMock

import pytest

from src.actions.einvoice_nav import (
    DASHBOARD_LINK,
    EINVOICE_DASHBOARD_URL,
    open_einvoice_dashboard,
    open_einvoice_page,
    page_for,
    sidebar_link_selector,
)
from src.models.enums import TaxType

HOME = "https://coretaxdjp.pajak.go.id/home-portal/id-ID/"
OUTPUT_TAX = "https://coretaxdjp.pajak.go.id/e-invoice-portal/id-ID/output-tax"


def test_dashboard_url():
    assert EINVOICE_DASHBOARD_URL == "https://coretaxdjp.pajak.go.id/e-invoice-portal/id-ID/e-invoice-dashboard"


def test_from_home_portal_opens_the_dashboard_url():
    driver = MagicMock(current_url=HOME)
    bc = MagicMock()
    bc.navigate.return_value = True

    open_einvoice_dashboard(driver, bc)

    bc.navigate.assert_called_once_with(EINVOICE_DASHBOARD_URL)
    driver.find_element.assert_not_called()


def test_without_browser_controller_uses_the_driver():
    driver = MagicMock(current_url=HOME)

    open_einvoice_dashboard(driver, None)

    driver.get.assert_called_once_with(EINVOICE_DASHBOARD_URL)


def test_failed_navigation_raises():
    driver = MagicMock(current_url=HOME)
    bc = MagicMock()
    bc.navigate.return_value = False

    with pytest.raises(RuntimeError):
        open_einvoice_dashboard(driver, bc)


def test_sidebar_link_selector_matches_the_href_end():
    # Only sidebar links: a hidden "Akses langsung" dropdown link with the same
    # dashboard href comes earlier in the page (seen live 2026-12-18).
    assert sidebar_link_selector("output-tax") == 'a.tw-sidebar-link[href$="/e-invoice-portal/id-ID/output-tax"]'
    assert DASHBOARD_LINK == sidebar_link_selector("e-invoice-dashboard")


def test_inside_einvoice_clicks_the_sidebar_link_itself():
    link = MagicMock()
    driver = MagicMock(current_url=OUTPUT_TAX)
    driver.find_element.return_value = link
    bc = MagicMock()
    clicked = []

    open_einvoice_dashboard(driver, bc, click=clicked.append)

    driver.find_element.assert_called_once()
    assert driver.find_element.call_args.args[1] == DASHBOARD_LINK
    assert clicked == [link]
    link.find_element.assert_not_called()
    bc.navigate.assert_not_called()


def test_inside_einvoice_default_click():
    link = MagicMock()
    driver = MagicMock(current_url=OUTPUT_TAX)
    driver.find_element.return_value = link

    open_einvoice_dashboard(driver, MagicMock())

    link.click.assert_called_once_with()


@pytest.mark.parametrize("tax_type, page", [
    (TaxType.PAJAK_KELUARAN, "output-tax"),
    (TaxType.PAJAK_MASUKAN, "input-tax"),
    (TaxType.RETUR_PAJAK_KELUARAN, "output-return"),
    (TaxType.RETUR_PAJAK_MASUKAN, "input-return"),
])
def test_page_for_tax_type(tax_type, page):
    assert page_for(tax_type) == page


def test_page_for_unknown_uses_the_default():
    assert page_for(None) == "output-tax"
    assert page_for(None, default="input-tax") == "input-tax"


def test_open_page_clicks_its_sidebar_link():
    link = MagicMock()
    driver = MagicMock()
    driver.find_element.return_value = link
    clicked = []

    open_einvoice_page(driver, "input-return", click=clicked.append)

    assert driver.find_element.call_args.args[1] == 'a.tw-sidebar-link[href$="/e-invoice-portal/id-ID/input-return"]'
    assert clicked == [link]


def test_open_page_default_click():
    link = MagicMock()
    driver = MagicMock()
    driver.find_element.return_value = link

    open_einvoice_page(driver, "output-tax")

    link.click.assert_called_once_with()
