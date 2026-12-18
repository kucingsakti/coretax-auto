"""Opening e-Faktur pages: the dashboard, then an invoice list from the sidebar.

Since 2026-12 the CoreTax home portal, where the browser lands after login,
shows e-Faktur as a button with no link (`li.tw-nav-item > button.tw-nav-link`),
so from anywhere outside e-Faktur the dashboard is opened by its URL.

Since 2026-12-18 the e-Faktur sidebar links are `a.tw-sidebar-link` inside
`div.tw-sidebar-section-items-inner`, no longer inside an `li` (checked live).
The links keep their hrefs, so they are found by the end of the href and the
link itself is clicked. The class is part of the selector: a hidden
"Akses langsung" dropdown link with the dashboard href comes earlier in the
page, and clicking it fails with "element not interactable" (seen live).
"""
from selenium.common.exceptions import ElementClickInterceptedException
from selenium.webdriver.common.by import By

from src.models.enums import TaxType

EINVOICE_BASE = "/e-invoice-portal/id-ID/"
EINVOICE_DASHBOARD_URL = "https://coretaxdjp.pajak.go.id/e-invoice-portal/id-ID/e-invoice-dashboard"

# Invoice list page (the end of its sidebar href) of each tax type
EINVOICE_PAGES = {
    TaxType.PAJAK_KELUARAN: "output-tax",
    TaxType.PAJAK_MASUKAN: "input-tax",
    TaxType.RETUR_PAJAK_KELUARAN: "output-return",
    TaxType.RETUR_PAJAK_MASUKAN: "input-return",
}


def sidebar_link_selector(page: str) -> str:
    """CSS selector of the e-Faktur sidebar link to `page` (e.g. "output-tax")."""
    return f'a.tw-sidebar-link[href$="{EINVOICE_BASE}{page}"]'


DASHBOARD_LINK = sidebar_link_selector("e-invoice-dashboard")


def page_for(tax_type, default: str = "output-tax") -> str:
    """The invoice list page of a tax type; `default` for any other type."""
    return EINVOICE_PAGES.get(tax_type, default)


def _click(driver, element, click=None) -> None:
    """click(element), or a plain click that falls back to a script click.

    A scrolled page puts the sidebar under the fixed top bar, which intercepts
    Selenium's click (seen live 2026-12-13).
    """
    if click is not None:
        click(element)
        return
    try:
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", element)


def open_einvoice_dashboard(driver, browser_controller=None, click=None) -> None:
    """Open the e-Faktur dashboard; raises when it cannot.

    Inside e-Faktur the sidebar link is clicked with click(element) (default: a
    click with a script-click fallback); elsewhere the dashboard URL is loaded.
    """
    if "/e-invoice-portal/" in str(driver.current_url or ""):
        _click(driver, driver.find_element(By.CSS_SELECTOR, DASHBOARD_LINK), click)
        return
    if browser_controller is not None:
        if not browser_controller.navigate(EINVOICE_DASHBOARD_URL):
            raise RuntimeError(f"Halaman {EINVOICE_DASHBOARD_URL} tidak terbuka")
    else:
        driver.get(EINVOICE_DASHBOARD_URL)


def open_einvoice_page(driver, page: str, click=None) -> None:
    """Click the e-Faktur sidebar link to `page`; raises NoSuchElementException without it."""
    _click(driver, driver.find_element(By.CSS_SELECTOR, sidebar_link_selector(page)), click)
