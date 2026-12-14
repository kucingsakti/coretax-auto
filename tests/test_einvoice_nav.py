"""Opening the e-Faktur dashboard from the CoreTax home portal and from inside e-Faktur.

Since 2026-12 the home portal's sidebar shows e-Faktur as a button with no
link, so the old `li a[href*=".../e-invoice-dashboard"]` selector finds
nothing there. The e-Faktur portal's own sidebar still has that link.
"""
from unittest.mock import MagicMock

import pytest

from src.actions.einvoice_nav import (
    DASHBOARD_LINK,
    EINVOICE_DASHBOARD_URL,
    open_einvoice_dashboard,
)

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


def test_inside_einvoice_clicks_the_sidebar_link():
    item = MagicMock()
    link = MagicMock()
    link.find_element.return_value = item
    driver = MagicMock(current_url=OUTPUT_TAX)
    driver.find_element.return_value = link
    bc = MagicMock()
    clicked = []

    open_einvoice_dashboard(driver, bc, click=clicked.append)

    driver.find_element.assert_called_once()
    assert driver.find_element.call_args.args[1] == DASHBOARD_LINK
    assert clicked == [item]
    bc.navigate.assert_not_called()


def test_inside_einvoice_default_click():
    item = MagicMock()
    link = MagicMock()
    link.find_element.return_value = item
    driver = MagicMock(current_url=OUTPUT_TAX)
    driver.find_element.return_value = link

    open_einvoice_dashboard(driver, MagicMock())

    item.click.assert_called_once_with()
