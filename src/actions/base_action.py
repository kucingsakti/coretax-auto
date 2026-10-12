"""Base action class for all automation actions"""

import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from typing import Any, Callable, Optional

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from src.models.enums import TaxType
from src.utils.logger import log


class BaseAction(ABC):
    """Abstract base class for all actions"""

    def __init__(self, tax_type: TaxType, driver, browser_controller=None):
        """
        Initialize action

        Args:
            tax_type: Type of tax (Pajak Keluaran or Pajak Masukan)
            driver: Selenium WebDriver instance
            browser_controller: Optional BrowserController instance
        """
        self.tax_type = tax_type
        self.driver = driver
        self.page = driver  # Alias for compatibility
        self.browser_controller = browser_controller
        self.progress_callback: Optional[Callable] = None
        self.stop_requested = False

    def set_progress_callback(self, callback: Callable):
        """
        Set callback for progress updates

        Args:
            callback: Function to call with progress updates
        """
        self.progress_callback = callback

    def set_stop_flag(self, stop_requested: bool):
        """
        Set stop flag to terminate the action

        Args:
            stop_requested: Whether stop has been requested
        """
        self.stop_requested = stop_requested

    def is_stop_requested(self) -> bool:
        """
        Check if stop has been requested

        Returns:
            bool: True if stop has been requested
        """
        return self.stop_requested

    @contextmanager
    def no_implicit_wait(self):
        """
        Temporarily disable the driver's implicit wait.

        The browser is launched with implicitly_wait(10), which makes every
        failed element lookup block for 10 seconds and so overrides short
        explicit waits. Use this around explicit waits/probes that must honour
        their own (shorter) timeout. Restores the launch value of 10 seconds.
        """
        self.driver.implicitly_wait(0)
        try:
            yield
        finally:
            self.driver.implicitly_wait(10)

    def update_progress(self, message: str, percentage: int = 0):
        """
        Update progress

        Args:
            message: Progress message
            percentage: Progress percentage (0-100)
        """
        percentage = max(0, min(100, percentage))
        log.info(f"Progress: {message} ({percentage}%)")
        if self.progress_callback:
            self.progress_callback(message, percentage)

    @abstractmethod
    def execute(self) -> bool:
        """
        Execute the action

        Returns:
            bool: True if action completed successfully
        """
        pass

    def wait_for_element(
        self, selector: str, timeout: int = 30000, by: By = By.CSS_SELECTOR
    ) -> bool:
        """
        Wait for element to appear

        Args:
            selector: Selector string
            timeout: Timeout in milliseconds
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            bool: True if element appeared
        """
        if self.browser_controller:
            return self.browser_controller.wait_for_element(
                selector, by, timeout / 1000
            )

        try:
            timeout_seconds = timeout / 1000  # Convert to seconds
            WebDriverWait(self.driver, timeout_seconds).until(
                EC.presence_of_element_located((by, selector))
            )
            return True
        except TimeoutException:
            log.error(f"Timeout waiting for {selector}")
            return False
        except Exception as e:
            log.error(f"Error waiting for {selector}: {e}")
            return False

    def click_element(self, selector: str, by: By = By.CSS_SELECTOR) -> bool:
        """
        Click element

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            bool: True if click successful
        """
        if self.browser_controller:
            return self.browser_controller.click(selector, by)

        try:
            element = self.driver.find_element(by, selector)
            element.click()
            return True
        except NoSuchElementException:
            log.error(f"Element not found: {selector}")
            return False
        except Exception as e:
            log.error(f"Error clicking {selector}: {e}")
            return False

    def get_text(self, selector: str, by: By = By.CSS_SELECTOR) -> Optional[str]:
        """
        Get text content of element

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            Optional[str]: Text content or None
        """
        try:
            element = self.driver.find_element(by, selector)
            return element.text
        except NoSuchElementException:
            log.error(f"Element not found: {selector}")
            return None
        except Exception as e:
            log.error(f"Error getting text from {selector}: {e}")
            return None

    def get_all_text(self, selector: str, by: By = By.CSS_SELECTOR) -> list:
        """
        Get text from all matching elements

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            list: List of text contents
        """
        try:
            elements = self.driver.find_elements(by, selector)
            return [el.text for el in elements if el.text]
        except Exception as e:
            log.error(f"Error getting all text from {selector}: {e}")
            return []

    def query_selector(self, selector: str, by: By = By.CSS_SELECTOR):
        """
        Find element (compatibility method)

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            WebElement or None
        """
        try:
            return self.driver.find_element(by, selector)
        except NoSuchElementException:
            return None

    def query_selector_all(self, selector: str, by: By = By.CSS_SELECTOR):
        """
        Find all elements (compatibility method)

        Args:
            selector: Selector string
            by: Selenium By method (default CSS_SELECTOR)

        Returns:
            List of WebElements
        """
        try:
            return self.driver.find_elements(by, selector)
        except Exception:
            return []

    def navigate_next_page(self) -> bool:
        """
        Click next page button in pagination

        Returns:
            bool: True if next button was found and clicked, False otherwise
        """
        try:
            # Find next button with specific classes
            next_button_selectors = [
                "button.p-paginator-next.p-paginator-element.p-link",
                "button.p-paginator-next",
                ".p-paginator-next",
                'button[aria-label*="Next"]',
                "button.p-ripple.p-element.p-paginator-next.p-paginator-element.p-link",
            ]

            for selector in next_button_selectors:
                try:
                    next_button = self.driver.find_element(By.CSS_SELECTOR, selector)

                    # Check if button is disabled
                    is_disabled = (
                        next_button.get_attribute("disabled") == "true"
                        or "p-disabled" in (next_button.get_attribute("class") or "")
                        or next_button.get_attribute("aria-disabled") == "true"
                    )

                    if is_disabled:
                        log.info("Next button is disabled, reached last page")
                        return False

                    # Scroll to button
                    self.driver.execute_script(
                        "arguments[0].scrollIntoView({block: 'center'});", next_button
                    )
                    time.sleep(0.3)

                    # Click next button
                    try:
                        next_button.click()
                    except ElementClickInterceptedException:
                        # Try JavaScript click
                        self.driver.execute_script("arguments[0].click();", next_button)

                    log.info("Clicked next page button")
                    return True

                except NoSuchElementException:
                    continue

            log.info("Next button not found, assuming last page")
            return False

        except Exception as e:
            log.error(f"Error clicking next page: {e}")
            return False
