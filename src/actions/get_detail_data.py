"""Get detail data action handler"""

import time
from typing import Dict, List

from selenium.webdriver.common.keys import Keys

from src.actions.base_action import BaseAction
from src.utils.data_handler import DataHandler
from src.utils.logger import log


class GetDetailDataAction(BaseAction):
    """Handles detailed data extraction with row-by-row processing"""

    def __init__(
        self, tax_type, driver, output_format: str = "json", browser_controller=None
    ):
        """
        Initialize get detail data action

        Args:
            tax_type: Tax type
            driver: Selenium WebDriver
            output_format: Output format (json or xlsx)
            browser_controller: BrowserController instance
        """
        super().__init__(tax_type, driver, browser_controller)
        self.output_format = output_format.lower()
        self.data_handler = DataHandler()

    def execute(self) -> bool:
        """
        Execute detailed data extraction

        Returns:
            bool: True if successful
        """
        try:
            self.update_progress("Mencari tabel data...", 5)

            # Wait for table
            if not self.wait_for_element("table", timeout=10000):
                log.error("Tabel tidak ditemukan")
                self.update_progress("ERROR: Tabel tidak ditemukan", 0)
                return False

            # Get all row buttons/links for detail
            detail_selectors = [
                'button[icon="pi-eye"]',
                'button[title*="Detail"]',
                'a:has-text("Detail")',
                ".detail-button",
                "button.p-button-info",
            ]

            detail_buttons = []
            for selector in detail_selectors:
                try:
                    buttons = self.query_selector_all(selector)
                    if buttons:
                        detail_buttons = buttons
                        log.info(
                            f"Found {len(buttons)} detail buttons with selector: {selector}"
                        )
                        break
                except:
                    continue

            if not detail_buttons:
                log.error("Tombol detail tidak ditemukan")
                self.update_progress("ERROR: Tombol detail tidak ditemukan", 0)
                return False

            total_rows = len(detail_buttons)
            all_data = []

            self.update_progress(f"Mengekstrak detail dari {total_rows} baris...", 10)

            # Process each row
            for idx, button in enumerate(detail_buttons):
                try:
                    progress = 10 + int((idx / total_rows) * 80)
                    self.update_progress(
                        f"Memproses baris {idx + 1}/{total_rows}...", progress
                    )

                    # Click detail button
                    button.click()
                    time.sleep(0.5)  # Wait for detail to load

                    # Extract detail data
                    detail_data = self.extract_detail_data()

                    if detail_data:
                        detail_data["row_index"] = idx + 1
                        all_data.append(detail_data)

                    # Close detail modal/dialog
                    self.close_detail_modal()
                    time.sleep(0.3)

                except Exception as e:
                    log.error(f"Error processing row {idx + 1}: {e}")
                    continue

            if not all_data:
                log.warning("Tidak ada data detail yang diekstrak")
                self.update_progress("WARNING: Tidak ada data detail", 0)
                return False

            self.update_progress(f"Menyimpan {len(all_data)} data detail...", 95)

            # Save data
            if self.output_format == "json":
                filepath = self.data_handler.save_json(all_data)
            else:  # xlsx
                filepath = self.data_handler.save_xlsx(all_data)

            self.update_progress(f"Data detail tersimpan: {filepath}", 100)
            log.info(f"Detail data extracted: {len(all_data)} records")

            return True

        except Exception as e:
            log.error(f"Error extracting detail data: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def extract_detail_data(self) -> Dict:
        """
        Extract data from detail view

        Returns:
            Dict: Extracted detail data
        """
        try:
            # Common detail view selectors
            detail_container_selectors = [
                ".p-dialog",
                ".modal",
                ".detail-view",
                '[role="dialog"]',
            ]

            container = None
            for selector in detail_container_selectors:
                container = self.query_selector(selector)
                if container:
                    break

            if not container:
                log.warning("Detail container not found")
                return {}

            # Extract label-value pairs using JavaScript
            extract_script = """
                var container = arguments[0];
                var labels = container.querySelectorAll('label, .label, dt, .field-label');
                var values = container.querySelectorAll('.value, dd, .field-value, input, textarea');
                var result = {};

                for (var i = 0; i < labels.length; i++) {
                    try {
                        var labelText = labels[i].textContent.trim();
                        var valueText = '';

                        if (i < values.length) {
                            valueText = values[i].textContent.trim();
                            if (!valueText) {
                                var input = values[i].querySelector('input, textarea');
                                if (input) {
                                    valueText = input.value || '';
                                }
                            }
                        }

                        result[labelText] = valueText;
                    } catch(e) {}
                }

                // If no data, get all text
                if (Object.keys(result).length === 0) {
                    result['content'] = container.textContent;
                }

                return result;
            """

            detail_data = self.driver.execute_script(extract_script, container)
            return detail_data

        except Exception as e:
            log.error(f"Error extracting detail: {e}")
            return {}

    def close_detail_modal(self):
        """Close detail modal/dialog"""
        try:
            close_selectors = [
                'button[icon="pi-times"]',
                ".p-dialog-header-close",
                'button:has-text("Close")',
                'button:has-text("Tutup")',
                '[aria-label="Close"]',
            ]

            for selector in close_selectors:
                try:
                    button = self.query_selector(selector)
                    if button:
                        button.click()
                        return
                except:
                    continue

            # If no close button, try ESC key
            from selenium.webdriver.common.action_chains import ActionChains

            actions = ActionChains(self.driver)
            actions.send_keys(Keys.ESCAPE)
            actions.perform()

        except Exception as e:
            log.debug(f"Error closing modal: {e}")
