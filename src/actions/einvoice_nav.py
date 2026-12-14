"""Opening the e-Faktur dashboard, the first step of every e-Faktur action.

The e-Faktur portal's own sidebar links its dashboard with
`li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]`. Since 2026-12
the CoreTax home portal, where the browser lands after login, shows e-Faktur
as a button with no link (`li.tw-nav-item > button.tw-nav-link`), so that
selector finds nothing there (checked live 2026-12-14). From anywhere outside
e-Faktur the dashboard is opened by its URL, which does not depend on how the
home portal draws its menu.
"""
from selenium.webdriver.common.by import By

EINVOICE_DASHBOARD_URL = "https://coretaxdjp.pajak.go.id/e-invoice-portal/id-ID/e-invoice-dashboard"
DASHBOARD_LINK = 'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]'


def open_einvoice_dashboard(driver, browser_controller=None, click=None) -> None:
    """Open the e-Faktur dashboard; raises when it cannot.

    Inside e-Faktur the sidebar item is clicked with click(element) (default
    element.click()); elsewhere the dashboard URL is loaded.
    """
    if "/e-invoice-portal/" in str(driver.current_url or ""):
        item = driver.find_element(By.CSS_SELECTOR, DASHBOARD_LINK).find_element(By.XPATH, "./..")
        (click or (lambda element: element.click()))(item)
        return
    if browser_controller is not None:
        if not browser_controller.navigate(EINVOICE_DASHBOARD_URL):
            raise RuntimeError(f"Halaman {EINVOICE_DASHBOARD_URL} tidak terbuka")
    else:
        driver.get(EINVOICE_DASHBOARD_URL)
