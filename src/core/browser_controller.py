"""Browser automation controller using Selenium Wire + Undetected ChromeDriver"""

import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Callable, Optional

import requests
import undetected_chromedriver as uc
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from seleniumwire import webdriver

from src.core.chrome_version import detect_chrome_major
from src.core.chromedriver_cache import ensure_driver
from src.core.config import config, normalize_version_main
from src.core.proxy_manager import ProxyManager
from src.core.session_keepalive import install_keepalive
from src.utils.logger import log
from src.utils.paths import get_app_dir


def _is_frozen():
    """Check if running as PyInstaller frozen executable"""
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')


class BrowserController:
    """Controls browser automation using Selenium Wire + Undetected ChromeDriver"""

    # Class-level flag to prevent recursive launches
    _chromedriver_check_in_progress = False

    IMPLICIT_WAIT_SECONDS = 10

    # CoreTax login page (identityproviderportal/Account/Login), checked 2026-12:
    # input#userid[name=Username], input#password[name=Password], button#loginButton,
    # plus an ALTCHA proof-of-work widget ("Saya bukan robot"). The widget only starts
    # solving after its checkbox is clicked; it then writes its token into
    # input[name=altcha]. The server rejects the form without that token.
    # Older pages used id="Username", which is kept as a fallback.
    LOGIN_USERNAME_SELECTORS = (
        "#userid",
        "input[name='Username']",
        "#Username",
        "input[autocomplete='username']",
    )
    LOGIN_PASSWORD_SELECTORS = (
        "#password",
        "input[name='Password']",
        "#loginForm input[type='password']",
    )
    LOGIN_SUBMIT_SELECTORS = (
        "#loginButton",
        "#loginForm button[type='submit']",
    )
    ALTCHA_CHECKBOX_SELECTORS = ("altcha-widget input[type='checkbox']",)
    # Returns 'absent' (no captcha on the page), 'verified' (token present) or 'pending'.
    ALTCHA_STATE_SCRIPT = """
        var widget = document.querySelector('altcha-widget');
        var token = document.querySelector("input[name='altcha']");
        if (!widget && !token) { return 'absent'; }
        return (token && token.value) ? 'verified' : 'pending';
    """
    LOGIN_FIELD_TIMEOUT = 10.0
    ALTCHA_TIMEOUT = 60.0
    LOGIN_POLL_INTERVAL = 0.5
    # The page ships an <altcha-widget> tag whose script draws the "Saya bukan robot"
    # checkbox. Returns 'absent' (page has no ALTCHA), 'ready' (checkbox drawn or
    # token already present) or 'missing' (tag present, checkbox not drawn).
    ALTCHA_RENDER_SCRIPT = """
        var widget = document.querySelector('altcha-widget');
        if (!widget) { return 'absent'; }
        var token = document.querySelector("input[name='altcha']");
        if (widget.querySelector("input[type='checkbox']") || (token && token.value)) {
            return 'ready';
        }
        return 'missing';
    """
    # Seconds to wait for the checkbox before reloading the login page
    ALTCHA_RENDER_TIMEOUT = 10.0
    LOGIN_RELOAD_ATTEMPTS = 3

    # CoreTax home page (home-portal/id-ID/), checked 2026-12: the profile button in
    # the top-right corner shows the active account's .tw-profile-npwp and
    # .tw-profile-name. It opens .tw-profile-menu, whose button.tw-pm-imp-item list
    # holds the login account first ("Akun Utama"), then the companies it represents
    # ("Akun Perwakilan"). Clicking an item reloads the portal as that account. The
    # list keeps this order while impersonating.
    PROFILE_BUTTON_SELECTOR = ".tw-profile-wrap button.tw-profilebtn-wide"
    IMPERSONATE_ITEM_SELECTOR = ".tw-profile-menu .tw-pm-imp-item"
    # Returns null until the home page shows the profile button, then
    # {npwp, name, items: [{name, npwp}, ...]} for the active account and the list.
    IMPERSONATE_STATE_SCRIPT = """
        var button = document.querySelector('.tw-profile-wrap button.tw-profilebtn-wide');
        if (!button) { return null; }
        var text = function (el) { return el ? el.textContent.replace(/\\s+/g, ' ').trim() : ''; };
        var items = Array.prototype.map.call(
            document.querySelectorAll('.tw-profile-menu .tw-pm-imp-item'),
            function (item) {
                return {
                    name: text(item.querySelector('.tw-pm-imp-name')),
                    npwp: text(item.querySelector('.tw-pm-imp-sub'))
                };
            }
        );
        return {
            npwp: text(button.querySelector('.tw-profile-npwp')),
            name: text(button.querySelector('.tw-profile-name')),
            items: items
        };
    """
    CLICK_SCRIPT = "arguments[0].click();"
    # The representative account is the second entry of the impersonate list
    IMPERSONATE_TARGET_INDEX = 1
    # Long enough for the user to finish a manual login
    MAIN_PAGE_TIMEOUT = 180.0
    IMPERSONATE_LIST_TIMEOUT = 10.0
    IMPERSONATE_SWITCH_TIMEOUT = 60.0

    def __init__(self):
        """Initialize browser controller"""
        self.driver: Optional[webdriver.Chrome] = None
        self.proxy_manager = ProxyManager()
        self.is_running = False
        self.network_responses = {}  # Store network responses by URL

    def launch(
        self,
        use_proxy: bool = True,
        headless: bool = False,
        on_ready: Optional[Callable] = None,
    ) -> bool:
        """
        Launch browser with optional proxy

        Args:
            use_proxy: Whether to use proxy
            headless: Run browser in headless mode
            on_ready: Callback function when browser is ready

        Returns:
            bool: True if browser launched successfully
        """
        try:
            log.info("Launching browser with Undetected ChromeDriver...")

            seleniumwire_options = self._configure_proxy(use_proxy)

            # Launch Chrome with auto-download and fallback mechanism
            log.info("Initializing Chrome browser...")

            browser_launched = False

            # Approach 1: Try undetected_chromedriver first
            if not browser_launched:
                browser_launched = self._try_launch_undetected(
                    self._build_options(headless)
                )

            # Approach 2: Try Selenium Wire (if not in executable environment)
            if not browser_launched and not getattr(sys, "frozen", False):
                browser_launched = self._try_launch_selenium_wire(
                    self._build_options(headless), seleniumwire_options
                )

            # Approach 3: Final attempt with basic options
            if not browser_launched:
                browser_launched = self._try_launch_minimal()

            if not browser_launched:
                raise Exception("Browser launch failed - no successful method found")

            # Set timeouts
            timeout = config.get("browser.timeout", 30000) / 1000  # Convert to seconds
            self.driver.set_page_load_timeout(timeout)
            self.driver.implicitly_wait(self.IMPLICIT_WAIT_SECONDS)

            # Maximize window
            self.driver.maximize_window()

            # Enable network tracking (only if Selenium Wire is available)
            self._enable_network_tracking()

            # CoreTax signs out after ~15 minutes without page activity; the
            # API-based actions make none, so keep the session alive
            if config.get("coretax.keep_session_alive", True):
                install_keepalive(self.driver)

            self.is_running = True
            log.info("Browser launched successfully")

            # Auto-navigate and login
            self.auto_login()

            if on_ready:
                on_ready()

            return True

        except Exception as e:
            log.error(f"Error launching browser: {e}")
            self.close()
            return False

    def _build_options(self, headless: bool = False) -> uc.ChromeOptions:
        """Build a NEW undetected-chromedriver compatible options object.

        Must not use excludeSwitches / useAutomationExtension: uc sets those
        itself and rejects them. Call once per launch attempt, because drivers
        mutate the options object they receive.
        """
        options = uc.ChromeOptions()

        if headless or config.get("browser.headless", False):
            options.add_argument("--headless=new")

        if config.get("browser.incognito", True):
            options.add_argument("--incognito")

        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-gpu")
        # Keep rendering when another window covers Chrome: a hidden page stalls
        # PrimeNG overlay animations, so CoreTax filters never open or close.
        options.add_argument("--disable-backgrounding-occluded-windows")
        options.add_argument("--disable-features=CalculateNativeWinOcclusion")
        options.add_argument(
            f"user-agent={config.get('browser.user_agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')}"
        )

        pdf_path = get_app_dir() / "data" / "pdf"
        pdf_path.mkdir(parents=True, exist_ok=True)

        prefs = {
            "download.default_directory": str(pdf_path),
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
            "safebrowsing.enabled": True,
        }
        options.add_experimental_option("prefs", prefs)
        return options

    def set_download_dir(self, path: Path) -> bool:
        """Point Chrome downloads to `path` via CDP (works in incognito too)."""
        if not self.driver:
            return False
        try:
            path = Path(path)
            path.mkdir(parents=True, exist_ok=True)
            self.driver.execute_cdp_cmd(
                "Page.setDownloadBehavior",
                {"behavior": "allow", "downloadPath": str(path.resolve())},
            )
            log.info(f"Download directory set to: {path.resolve()}")
            return True
        except Exception as e:
            log.warning(f"Failed to set download directory: {e}")
            return False

    def _configure_proxy(self, use_proxy: bool) -> dict:
        """Configure proxy settings"""
        seleniumwire_options = {}
        if use_proxy:
            log.info("Finding working proxy...")
            proxy = self.proxy_manager.get_working_proxy()
            if proxy:
                # Format proxy for selenium-wire
                proxy_dict = self.proxy_manager.format_proxy_for_selenium_wire(proxy)
                if proxy_dict:
                    seleniumwire_options["proxy"] = proxy_dict
                    log.info(f"Using validated proxy: {proxy}")
            else:
                log.warning("No working proxy found, continuing without proxy")
        return seleniumwire_options

    def _resolve_version_main(self) -> Optional[int]:
        """Chrome major version for ChromeDriver: the pinned setting, else the installed Chrome.

        Left as None, undetected_chromedriver downloads the newest Stable driver,
        which refuses to start when the installed Chrome is an older release.
        """
        version_main = normalize_version_main(config.get("browser.version_main"))
        if version_main:
            log.info(f"Using pinned Chrome version: {version_main}")
            return version_main
        return detect_chrome_major()

    @staticmethod
    def _cached_driver_path(version_main: Optional[int]) -> Optional[str]:
        """Reuse a patched ChromeDriver for this Chrome version instead of re-downloading.

        None makes undetected_chromedriver download a driver itself.
        """
        path = ensure_driver(version_main)
        return str(path) if path else None

    def _try_launch_undetected(self, options) -> bool:
        """Attempt to launch using undetected-chromedriver"""
        try:
            log.info("Attempting undetected_chromedriver...")

            # CRITICAL: For PyInstaller frozen executables, we must use use_subprocess=False
            # and avoid any operations that could spawn new processes
            is_frozen = _is_frozen()
            if is_frozen:
                log.info("Running as frozen executable - using subprocess=False mode")
            
            # Configure undetected_chromedriver to not spawn subprocess
            # This prevents the exe from opening new windows
            version_main = self._resolve_version_main()

            self.driver = uc.Chrome(
                options=options,
                version_main=version_main,
                driver_executable_path=self._cached_driver_path(version_main),
                use_subprocess=False,  # CRITICAL: Prevents new window spawn in PyInstaller
                suppress_welcome=True,  # Suppress welcome page
            )
            log.info("✓ Browser launched with undetected_chromedriver")
            return True
        except Exception as e:
            log.warning(f"Undetected chromedriver failed: {e}")
            return False

    def _try_launch_selenium_wire(self, options, seleniumwire_options) -> bool:
        """Attempt to launch using Selenium Wire"""
        try:
            log.info("Attempting Selenium Wire...")

            # Use Selenium Wire's Chrome driver directly
            self.driver = webdriver.Chrome(
                options=options,
                seleniumwire_options=seleniumwire_options
                if seleniumwire_options
                else {},
            )
            log.info("✓ Browser launched with Selenium Wire")
            return True
        except Exception as e:
            log.warning(f"Selenium Wire failed: {e}")
            return False

    def _try_launch_minimal(self) -> bool:
        """Attempt to launch with minimal options"""
        try:
            log.info("Final attempt with minimal options...")

            # Try with minimal options
            basic_options = uc.ChromeOptions()
            basic_options.add_argument("--no-sandbox")
            basic_options.add_argument("--disable-dev-shm-usage")
            
            # Set incognito mode
            if config.get("browser.incognito", True):
                basic_options.add_argument("--incognito")

            # CRITICAL: use_subprocess=False prevents new window spawn in PyInstaller
            version_main = self._resolve_version_main()

            self.driver = uc.Chrome(
                options=basic_options,
                version_main=version_main,
                driver_executable_path=self._cached_driver_path(version_main),
                use_subprocess=False,
                suppress_welcome=True,
            )
            log.info("✓ Browser launched with minimal options")
            return True
        except Exception as e:
            log.error(f"Minimal launch failed: {e}")
            return False

    def navigate(self, url: str) -> bool:
        """
        Navigate to URL

        Args:
            url: URL to navigate to

        Returns:
            bool: True if navigation successful
        """
        try:
            if not self.driver:
                log.error("Browser not launched")
                return False

            log.info(f"Navigating to {url}")
            try:
                self.driver.get(url)
            except TimeoutException as e:
                return self._continue_after_load_timeout(url, e)
            return True

        except Exception as e:
            log.error(f"Error navigating to {url}: {e}")
            return False

    def _continue_after_load_timeout(self, url: str, error: Exception) -> bool:
        """Accept a page whose DOM is ready even though its load event never fired.

        The CoreTax login page delivers its DOM in seconds, but a slow resource can
        keep the `load` event from firing until the page-load timeout. Callers wait
        for the elements they need, so a parsed DOM is enough to carry on.
        """
        try:
            self.driver.execute_script("window.stop();")
            ready_state = self.driver.execute_script("return document.readyState")
        except Exception as e:
            log.error(f"Error navigating to {url}: {error} (and could not stop loading: {e})")
            return False
        if ready_state in ("interactive", "complete"):
            log.warning(
                f"Halaman {url} belum selesai dimuat setelah batas waktu; "
                f"pemuatan dihentikan dan proses dilanjutkan (readyState={ready_state})"
            )
            return True
        log.error(f"Error navigating to {url}: {error} (readyState={ready_state})")
        return False

    def auto_login(self) -> bool:
        """
        Auto-navigate to CoreTax, fill login credentials and, once the home page
        opens, impersonate the representative account (coretax.auto_impersonate).

        Returns:
            bool: True if auto-login process successful. A failed impersonation is
            only logged and does not make this False.
        """
        logged_in = self._open_login_page()
        if logged_in and config.get("coretax.auto_impersonate", True):
            self._impersonate_company()
        return logged_in

    def _open_login_page(self) -> bool:
        """Navigate to the CoreTax login page and fill (and optionally submit) it.

        Returns False only when the page cannot be opened or the form cannot be filled.
        """
        try:
            # Get URLs and credentials from config
            coretax_url = config.get("urls.CORETAX_URL")
            coretax_login_url = config.get("urls.CORETAX_URL_LOGIN")
            
            # Get credentials based on selected account
            username = ""
            password = ""
            
            selected_account_name = config.get("coretax.selected_account")
            accounts = config.get("coretax.accounts", [])
            
            if selected_account_name and accounts:
                for account in accounts:
                    if account.get("name") == selected_account_name:
                        username = account.get("username", "")
                        password = account.get("password", "")
                        log.info(f"Using credentials for account: {selected_account_name}")
                        break
                else:
                    log.warning(f"Selected account '{selected_account_name}' not found in configuration")
            else:
                 log.warning("No account selected or no accounts configured")

            if not coretax_url:
                log.warning("CORETAX_URL not configured in settings")
                return False

            # Navigate to CoreTax main page
            log.info(f"Navigating to CoreTax: {coretax_login_url}")
            if not self.navigate(coretax_login_url):
                return False

            # Wait a bit for any redirects
            time.sleep(2)

            # Check if we're on login page
            current_url = self.driver.current_url
            log.info(f"Current URL: {current_url}")

            # If we're on login page and credentials are provided, auto-fill
            if not (coretax_login_url and coretax_login_url in current_url):
                log.info("Not on login page, manual login may be required")
                return True

            self._ensure_verification_shown(current_url)

            if not (username and password):
                log.info("Login page detected but credentials not configured")
                return True

            log.info("Login page detected, auto-filling credentials...")
            return self._fill_login_form(
                username,
                password,
                auto_submit=bool(config.get("coretax.auto_submit_login", False)),
            )

        except Exception as e:
            log.error(f"Error in auto_login: {e}")
            return False

    def _ensure_verification_shown(self, login_url: str) -> bool:
        """Reload the login page until the "Saya bukan robot" checkbox is drawn.

        Returns True when the checkbox is shown or the page has no ALTCHA, False
        after LOGIN_RELOAD_ATTEMPTS reloads without it (the form is still filled).
        """
        for attempt in range(1, self.LOGIN_RELOAD_ATTEMPTS + 2):
            if self._wait_for_altcha_render(self.ALTCHA_RENDER_TIMEOUT) != "missing":
                return True
            if attempt > self.LOGIN_RELOAD_ATTEMPTS:
                break
            log.warning(
                "Verifikasi 'Saya bukan robot' tidak muncul, memuat ulang halaman login "
                f"({attempt}/{self.LOGIN_RELOAD_ATTEMPTS})..."
            )
            # navigate() rather than driver.refresh(): refresh has no fallback for the
            # page-load timeout this page hits.
            if not self.navigate(login_url):
                return False
        log.warning(
            f"Verifikasi 'Saya bukan robot' tetap tidak muncul setelah {self.LOGIN_RELOAD_ATTEMPTS} "
            "kali muat ulang; muat ulang halaman login secara manual"
        )
        return False

    def _wait_for_altcha_render(self, timeout: float) -> str:
        """Poll ALTCHA_RENDER_SCRIPT until it is not 'missing' or the timeout passes."""
        deadline = time.monotonic() + timeout
        while True:
            state = self.driver.execute_script(self.ALTCHA_RENDER_SCRIPT)
            if state != "missing" or time.monotonic() >= deadline:
                return state
            time.sleep(self.LOGIN_POLL_INTERVAL)

    def _fill_login_form(self, username: str, password: str, auto_submit: bool) -> bool:
        """Fill the CoreTax login form and optionally submit it once ALTCHA is verified.

        Returns False only when the form fields cannot be found or filled.
        """
        username_el = self._find_first(self.LOGIN_USERNAME_SELECTORS, self.LOGIN_FIELD_TIMEOUT)
        if username_el is None:
            log.error("Kolom ID Pengguna tidak ditemukan di halaman login CoreTax")
            return False
        password_el = self._find_first(self.LOGIN_PASSWORD_SELECTORS, self.LOGIN_FIELD_TIMEOUT)
        if password_el is None:
            log.error("Kolom Kata Sandi tidak ditemukan di halaman login CoreTax")
            return False

        log.info("Filling username...")
        self._type_into(username_el, username)
        log.info("Filling password...")
        self._type_into(password_el, password)
        log.info("Credentials filled successfully.")

        if not auto_submit:
            log.info("Silakan klik 'Masuk' untuk melanjutkan login")
            return True

        self._tick_altcha_checkbox()

        if not self._wait_for_altcha(self.ALTCHA_TIMEOUT):
            log.warning(
                "Verifikasi ALTCHA belum selesai; centang 'Saya bukan robot' lalu klik 'Masuk' secara manual"
            )
            return True

        submit_el = self._find_first(self.LOGIN_SUBMIT_SELECTORS, self.LOGIN_FIELD_TIMEOUT)
        if submit_el is None:
            log.warning("Tombol 'Masuk' tidak ditemukan; klik 'Masuk' secara manual")
            return True

        log.info("Submitting login form...")
        submit_el.click()
        return True

    def _find_first(self, selectors, timeout: float):
        """Return the first element matching any CSS selector, polling until timeout.

        The implicit wait is switched off while polling so that each missing
        selector does not block for IMPLICIT_WAIT_SECONDS.
        """
        self.driver.implicitly_wait(0)
        try:
            deadline = time.monotonic() + timeout
            while True:
                for selector in selectors:
                    elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                    if elements:
                        return elements[0]
                if time.monotonic() >= deadline:
                    return None
                time.sleep(self.LOGIN_POLL_INTERVAL)
        finally:
            self.driver.implicitly_wait(self.IMPLICIT_WAIT_SECONDS)

    @staticmethod
    def _type_into(element, value: str) -> None:
        element.clear()
        element.send_keys(value)

    def _tick_altcha_checkbox(self) -> None:
        """Click the 'Saya bukan robot' checkbox so ALTCHA starts verifying.

        Does nothing when the page has no ALTCHA or it is already verified.
        """
        if self.driver.execute_script(self.ALTCHA_STATE_SCRIPT) != "pending":
            return
        checkbox = self._find_first(self.ALTCHA_CHECKBOX_SELECTORS, self.LOGIN_FIELD_TIMEOUT)
        if checkbox is None:
            log.warning("Checkbox 'Saya bukan robot' tidak ditemukan")
            return
        if not checkbox.is_selected():
            log.info("Mencentang 'Saya bukan robot'...")
            checkbox.click()

    def _wait_for_altcha(self, timeout: float) -> bool:
        """Wait for the page's ALTCHA widget to finish verifying.

        Returns True when the token is present or the page has no ALTCHA widget.
        """
        deadline = time.monotonic() + timeout
        while True:
            state = self.driver.execute_script(self.ALTCHA_STATE_SCRIPT)
            if state in ("verified", "absent"):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(self.LOGIN_POLL_INTERVAL)

    def _impersonate_company(self) -> bool:
        """Impersonate the second account of the profile menu's impersonate list.

        Waits for the home page first, so a manual login has time to finish.
        Returns True when the portal runs as that account (including when it already
        did), False when the page, the account or the switch is missing.
        """
        log.info("Menunggu halaman utama CoreTax untuk impersonate...")
        state = self._wait_for_portal_state(
            lambda s: s is not None, self.MAIN_PAGE_TIMEOUT
        )
        if state is None:
            log.warning("Halaman utama CoreTax belum terbuka; impersonate dilewati")
            return False

        state = self._wait_for_portal_state(
            lambda s: s is not None and len(s["items"]) > self.IMPERSONATE_TARGET_INDEX,
            self.IMPERSONATE_LIST_TIMEOUT,
        ) or state
        if len(state["items"]) <= self.IMPERSONATE_TARGET_INDEX:
            log.warning(
                f"Akun {state['name']} ({state['npwp']}) tidak punya akun perwakilan "
                "untuk di-impersonate"
            )
            return False

        target = state["items"][self.IMPERSONATE_TARGET_INDEX]
        label = f"{target['name']} ({target['npwp']})"
        if state["npwp"] == target["npwp"]:
            log.info(f"Sudah impersonate sebagai {label}")
            return True

        log.info(f"Impersonate ke {label}...")
        try:
            self.driver.find_element(By.CSS_SELECTOR, self.PROFILE_BUTTON_SELECTOR).click()
            items = self.driver.find_elements(By.CSS_SELECTOR, self.IMPERSONATE_ITEM_SELECTOR)
            # A script click works whether or not the menu has finished opening
            self.driver.execute_script(self.CLICK_SCRIPT, items[self.IMPERSONATE_TARGET_INDEX])
        except Exception as e:
            log.warning(f"Gagal membuka menu impersonate: {e}")
            return False

        switched = self._wait_for_portal_state(
            lambda s: s is not None and s["npwp"] == target["npwp"],
            self.IMPERSONATE_SWITCH_TIMEOUT,
        )
        if switched is None:
            log.warning(f"Impersonate ke {label} belum berhasil; pilih akun secara manual")
            return False
        log.info(f"Berhasil impersonate sebagai {label}")
        return True

    def _wait_for_portal_state(self, accept, timeout: float) -> Optional[dict]:
        """Poll IMPERSONATE_STATE_SCRIPT until accept(state) holds.

        Returns the accepted state, or None on timeout or when the browser closes.
        Script errors (the portal reloads while switching accounts) count as no state.
        """
        deadline = time.monotonic() + timeout
        while self.is_running and self.driver is not None:
            try:
                state = self.driver.execute_script(self.IMPERSONATE_STATE_SCRIPT)
            except Exception:
                state = None
            if accept(state):
                return state
            if time.monotonic() >= deadline:
                return None
            time.sleep(self.LOGIN_POLL_INTERVAL)
        return None

    def wait_for_element(
        self, selector: str, by: By = By.CSS_SELECTOR, timeout: int = 30
    ) -> bool:
        """
        Wait for element to appear

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)
            timeout: Timeout in seconds

        Returns:
            bool: True if element appeared
        """
        try:
            if not self.driver:
                return False

            WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((by, selector))
            )
            return True

        except TimeoutException:
            log.error(f"Timeout waiting for element: {selector}")
            return False
        except Exception as e:
            log.error(f"Error waiting for element {selector}: {e}")
            return False

    def click(self, selector: str, by: By = By.CSS_SELECTOR) -> bool:
        """
        Click element

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            bool: True if click successful
        """
        try:
            if not self.driver:
                return False

            element = self.driver.find_element(by, selector)
            element.click()
            return True

        except NoSuchElementException:
            log.error(f"Element not found: {selector}")
            return False
        except Exception as e:
            log.error(f"Error clicking {selector}: {e}")
            return False

    def fill(self, selector: str, value: str, by: By = By.CSS_SELECTOR) -> bool:
        """
        Fill input field

        Args:
            selector: Selector string
            value: Value to fill
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            bool: True if fill successful
        """
        try:
            if not self.driver:
                return False

            element = self.driver.find_element(by, selector)
            element.clear()
            element.send_keys(value)
            return True

        except NoSuchElementException:
            log.error(f"Element not found: {selector}")
            return False
        except Exception as e:
            log.error(f"Error filling {selector}: {e}")
            return False

    def get_page(self):
        """
        Get current driver instance (for compatibility with existing actions)

        Returns:
            Selenium WebDriver instance
        """
        return self.driver



    # Manual download methods commented out to prevent recursion issues
    # Let undetected_chromedriver handle all downloads automatically

    def _manual_chromedriver_download(self, chrome_version=None):
        """Disabled - let undetected_chromedriver handle downloads"""
        log.info("Manual chromedriver download disabled - using automatic download")
        pass

    def _download_and_extract_driver(self, download_url, drivers_dir):
        """Disabled - let undetected_chromedriver handle downloads"""
        log.info("Manual driver extraction disabled - using automatic download")
        pass

    def _force_download_chromedriver(self):
        """Disabled - let undetected_chromedriver handle downloads"""
        log.info("Force download disabled - using automatic download")
        pass

    def _enable_network_tracking(self):
        """Enable network request/response tracking using Selenium Wire"""
        try:
            # Check if Selenium Wire is available
            if not hasattr(self.driver, "requests"):
                log.info("Selenium Wire not available - network tracking disabled")
                log.info("Using undetected_chromedriver without network capture")
                return

            log.info("Enabling network tracking...")

            # Selenium Wire automatically captures all requests/responses
            # We just need to set up the response interceptor
            def response_interceptor(request, response):
                # Store responses for API endpoints we're interested in
                if response:
                    url = request.url
                    # Log all requests for debugging
                    log.debug(f"Request intercepted: {url}")

                    # Store the response data for invoice list endpoints
                    if "invoice" in url and "/list" in url:
                        try:
                            body = None
                            if hasattr(response, "body"):
                                body = response.body
                                log.debug(
                                    f"Body captured: {len(body) if body else 0} bytes"
                                )
                            else:
                                log.warning("Response has no body attribute")

                            headers = {}
                            if hasattr(response, "headers"):
                                headers = dict(response.headers)
                                log.debug(f"Headers captured: {len(headers)} items")

                            self.network_responses[url] = {
                                "url": url,
                                "status": response.status_code,
                                "body": body,
                                "headers": headers,
                                "timestamp": time.time(),
                            }
                            log.info(
                                f"✓ Captured response from: {url} (status: {response.status_code}, body: {len(body) if body else 0} bytes)"
                            )
                        except Exception as e:
                            log.error(f"Error storing response: {e}", exc_info=True)

            # Set the response interceptor
            self.driver.response_interceptor = response_interceptor
            log.info("Network tracking enabled successfully")

        except Exception as e:
            log.warning(f"Network tracking setup failed: {e}")
            log.info("Continuing without network tracking")

    def get_latest_response(self, url_pattern: str) -> Optional[dict]:
        """
        Get the latest network response matching URL pattern

        Args:
            url_pattern: URL pattern to match (e.g., 'outputinvoice/list')

        Returns:
            dict: Response data or None if not found
        """
        try:
            # First try from intercepted responses
            matching_responses = [
                resp
                for url, resp in self.network_responses.items()
                if url_pattern in url
            ]

            if matching_responses:
                # Sort by timestamp and get the latest
                latest = max(matching_responses, key=lambda x: x["timestamp"])
                log.debug(f"Found response in intercepted cache: {latest['url']}")
                log.debug(
                    f"Body size: {len(latest['body']) if latest['body'] else 0} bytes"
                )
                return latest

            # Fallback: Try to get from Selenium Wire request history
            log.debug("Trying to get response from Selenium Wire request history...")
            if hasattr(self.driver, "requests"):
                for request in reversed(self.driver.requests):
                    if url_pattern in request.url and request.response:
                        log.info(f"Found response in request history: {request.url}")
                        body = (
                            request.response.body
                            if hasattr(request.response, "body")
                            else None
                        )
                        log.debug(
                            f"Body size from history: {len(body) if body else 0} bytes"
                        )
                        return {
                            "url": request.url,
                            "status": request.response.status_code,
                            "body": body,
                            "headers": dict(request.response.headers)
                            if hasattr(request.response, "headers")
                            else {},
                            "timestamp": time.time(),
                        }

            log.debug(f"No response found for pattern: {url_pattern}")
            return None

        except Exception as e:
            log.error(f"Error getting latest response: {e}", exc_info=True)
            return None

    def clear_network_responses(self):
        """Clear stored network responses"""
        count = len(self.network_responses)
        self.network_responses.clear()
        log.debug(f"Network responses cleared ({count} items removed)")
        self.clear_request_history()

    def clear_request_history(self):
        """Clear Selenium Wire request history"""
        try:
            if hasattr(self.driver, "requests"):
                del self.driver.requests
                log.info("Request history cleared")
            else:
                log.warning("Driver does not have request history")
        except Exception as e:
            log.error(f"Error clearing request history: {e}")

    def get_all_requests(self, url_pattern: str = None) -> list:
        """
        Get all requests from Selenium Wire history

        Args:
            url_pattern: Optional pattern to filter URLs

        Returns:
            list: List of request URLs
        """
        try:
            if not hasattr(self.driver, "requests"):
                return []

            if url_pattern:
                return [
                    req.url for req in self.driver.requests if url_pattern in req.url
                ]
            else:
                return [req.url for req in self.driver.requests]

        except Exception as e:
            log.error(f"Error getting requests: {e}")
            return []

    def is_network_tracking_available(self) -> bool:
        """
        Check if network tracking is available

        Returns:
            bool: True if Selenium Wire is working
        """
        return hasattr(self.driver, "requests") if self.driver else False

    def wait_for_network_response(
        self, url_pattern: str, timeout: int = 30
    ) -> Optional[dict]:
        """
        Wait for a network response matching URL pattern

        Args:
            url_pattern: URL pattern to match
            timeout: Timeout in seconds

        Returns:
            dict: Response data or None if timeout
        """
        try:
            start_time = time.time()
            last_check_time = start_time

            log.info(f"Waiting for response matching: {url_pattern}")

            while time.time() - start_time < timeout:
                response = self.get_latest_response(url_pattern)
                if response:
                    log.info(f"Response found after {time.time() - start_time:.2f}s")
                    return response

                # Log progress every 5 seconds
                current_time = time.time()
                if current_time - last_check_time >= 5:
                    elapsed = current_time - start_time
                    log.debug(f"Still waiting... ({elapsed:.0f}s / {timeout}s)")

                    # Debug: Check request history
                    if hasattr(self.driver, "requests"):
                        recent_urls = [
                            req.url for req in list(self.driver.requests)[-5:]
                        ]
                        log.debug(f"Recent requests: {recent_urls}")

                    last_check_time = current_time

                time.sleep(0.5)

            log.warning(f"Timeout waiting for response matching: {url_pattern}")

            # Final debug info
            if hasattr(self.driver, "requests"):
                all_urls = [
                    req.url for req in self.driver.requests if url_pattern in req.url
                ]
                if all_urls:
                    log.warning(
                        f"Found {len(all_urls)} matching requests but no valid response"
                    )
                else:
                    log.warning(f"No requests found matching pattern: {url_pattern}")

            return None

        except Exception as e:
            log.error(f"Error waiting for network response: {e}")
            return None

    def close(self):
        """Close browser and cleanup"""
        try:
            log.info("Closing browser...")

            if self.driver:
                self.driver.quit()

            self.driver = None
            self.is_running = False
            self.network_responses.clear()
            log.info("Browser closed")

        except Exception as e:
            log.error(f"Error closing browser: {e}")

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()
