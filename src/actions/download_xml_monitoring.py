"""Download XML Monitoring action handler"""

import time
import random
from datetime import datetime
from pathlib import Path
from typing import List

from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from src.actions.base_action import BaseAction
from src.models.enums import TaxType
from src.utils.data_handler import DataHandler
from src.utils.download_watch import list_completed_files, wait_for_new_file
from src.utils.logger import log
from src.utils.paths import get_app_dir


class DownloadXMLMonitoringAction(BaseAction):
    """
    Handles XML Monitoring download automation with status filtering and pagination.
    
    Flow:
    1. Navigate & Filter (reuse from existing actions)
    2. Click XML Monitoring button
    3. Apply status filter "VALIDATING FAILED"
    4. For each page:
       - Click View button
       - Wait for modal
       - Click Excel export
       - Wait for download
       - Next page
    """

    def __init__(
        self,
        tax_type,
        driver,
        browser_controller=None,
        masa_pajak_bulan=None,
        masa_pajak_tahun=None,
        mode="auto",
    ):
        """Initialize XML Monitoring action"""
        super().__init__(tax_type, driver, browser_controller)
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun
        self.mode = mode
        self.data_handler = DataHandler()
        self.downloaded_files: List[str] = []
        self.xlsx_dir = get_app_dir() / "data" / "xlsx"

    def execute(self) -> bool:
        """
        Execute XML Monitoring download action

        Returns:
            bool: True if successful
        """
        try:
            self.xlsx_dir.mkdir(parents=True, exist_ok=True)
            if self.browser_controller:
                self.browser_controller.set_download_dir(self.xlsx_dir)
            else:
                log.warning("browser_controller tidak tersedia, folder download tidak diatur")

            self.update_progress("Memulai XML Monitoring...", 5)

            # Navigate and Apply Filters (reuse existing logic)
            if not self._navigate_and_filter():
                return False

            # Click XML Monitoring button
            if not self._click_xml_monitoring_button():
                return False

            # Apply status filter
            if not self._apply_status_filter():
                return False

            # Process pages
            if not self._process_xml_monitoring_pages():
                return False

            self.update_progress(
                f"Selesai! Total {len(self.downloaded_files)} file Excel diunduh", 100
            )
            return True

        except Exception as e:
            log.error(f"Error executing Download XML Monitoring: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def _navigate_and_filter(self):
        """Helper to handle common navigation and filtering (reuse from DownloadXLSXAction)"""
        try:
            # 1. Navigation Step 1: Dashboard
            try:
                dashboard_link = self.driver.find_element(
                    By.CSS_SELECTOR,
                    'li a[href*="/e-invoice-portal/id-ID/e-invoice-dashboard"]',
                )
                dashboard_li = dashboard_link.find_element(By.XPATH, "./..")
                dashboard_li.click()
                self.update_progress("Menunggu loading Dashboard...", 10)
                time.sleep(5)
            except Exception as e:
                log.error(f"Failed navigation to Dashboard: {e}")
                self.update_progress("ERROR: Gagal membuka halaman Dashboard", 0)
                return False

            # 2. Navigation Step 2: Target Page
            try:
                if self.tax_type == TaxType.PAJAK_KELUARAN:
                    target_href = "output-tax"
                elif self.tax_type == TaxType.PAJAK_MASUKAN:
                    target_href = "input-tax"
                elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                    target_href = "output-return"
                elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                    target_href = "input-return"
                else:
                    target_href = "output-tax"

                target_link = self.driver.find_element(
                    By.CSS_SELECTOR,
                    f'li a[href*="/e-invoice-portal/id-ID/{target_href}"]',
                )
                target_li = target_link.find_element(By.XPATH, "./..")
                target_li.click()

                self.update_progress(f"Menunggu loading halaman...", 15)
                time.sleep(5)
            except Exception as e:
                log.error(f"Failed navigation to Target Page: {e}")
                self.update_progress("ERROR: Gagal membuka halaman target", 0)
                return False

            time.sleep(3)

            # 3. Apply Filters if provided
            if self.masa_pajak_tahun or self.masa_pajak_bulan:
                self.update_progress("Menerapkan filter...", 20)
                try:
                    # Year Filter
                    if self.masa_pajak_tahun:
                        year_input = self.driver.find_element(
                            By.CSS_SELECTOR, "#filterTaxInvoiceYear input"
                        )
                        year_input.click()
                        year_input.clear()
                        year_input.send_keys(self.masa_pajak_tahun)
                        log.info(f"Applied year filter: {self.masa_pajak_tahun}")

                    # Month Filter
                    if self.masa_pajak_bulan:
                        # Clear existing
                        try:
                            clear_icon = self.driver.find_element(
                                By.CSS_SELECTOR,
                                "#filterTaxInvoicePeriod .p-dropdown-clear-icon.pi.pi-times",
                            )
                            clear_icon.click()
                        except NoSuchElementException:
                            pass

                        period_dropdown = self.driver.find_element(
                            By.ID, "filterTaxInvoicePeriod"
                        )
                        period_dropdown.click()

                        period_input = self.driver.switch_to.active_element
                        period_input.send_keys(self.masa_pajak_bulan)
                        time.sleep(1)
                        period_input.send_keys(Keys.ARROW_DOWN)
                        period_input.send_keys(Keys.ENTER)

                except Exception as e:
                    log.error(f"Failed to apply filters: {e}")
                    self.update_progress(
                        "ERROR: Gagal menerapkan filter masa pajak, proses dihentikan", 0
                    )
                    return False

            # 4. Always Refresh to load data
            self.update_progress("Merefresh data...", 25)
            try:
                refresh_btn = self.driver.find_element(
                    By.CSS_SELECTOR, 'button[icon="pi pi-refresh"]'
                )
                refresh_btn.click()
            except Exception as e:
                log.warning(f"Failed to click refresh: {e}")

            self.update_progress("Menunggu data table...", 28)
            time.sleep(3)

            # Wait for table
            if not self.wait_for_element("table tbody", timeout=10000):
                log.warning("Table not found after refresh")

            return True
        except Exception as e:
            log.error(f"Navigation/Filter failed: {e}")
            return False

    def _click_xml_monitoring_button(self):
        """Find and click XML Monitoring button"""
        try:
            self.update_progress("Mencari tombol XML Monitoring...", 15)
            
            # Look for button with id="XmlMonitoringButton"
            xml_monitoring_btn = self.driver.find_element(By.ID, "XmlMonitoringButton")
            xml_monitoring_btn.click()
            
            # Random delay 1-3 seconds
            delay = random.uniform(1, 3)
            time.sleep(delay)
            
            self.update_progress("Tombol XML Monitoring berhasil diklik", 20)
            return True
            
        except NoSuchElementException:
            log.error("XML Monitoring button not found")
            self.update_progress("ERROR: Tombol XML Monitoring tidak ditemukan", 0)
            return False
        except Exception as e:
            log.error(f"Error clicking XML Monitoring button: {e}")
            return False

    def _apply_status_filter(self):
        """Apply status filter to VALIDATING FAILED"""
        try:
            self.update_progress("Menerapkan filter status...", 25)
            
            # Find filterStatus component
            filter_component = self.driver.find_element(By.ID, "filterStatus")
            
            # Find nested input (3 levels deep as specified)
            input_field = self._find_nested_input(filter_component)
            if input_field:
                input_field.clear()
                input_field.send_keys("VALIDATING FAILED")
                input_field.send_keys(Keys.ENTER)
                
                # Random delay 1-3 seconds
                delay = random.uniform(1, 3)
                time.sleep(delay)
                
                self.update_progress("Filter status berhasil diterapkan", 30)
                return True
            else:
                log.error("Could not find nested input in filterStatus")
                return False
                
        except NoSuchElementException:
            log.error("filterStatus component not found")
            return False
        except Exception as e:
            log.error(f"Error applying status filter: {e}")
            return False

    def _find_nested_input(self, parent_element, max_depth=3):
        """Find input element nested up to 3 levels deep"""
        try:
            # Strategy 1: Try multiple CSS selectors first
            selectors = [
                "input",  # Direct child
                "div input",  # 1 level deep
                "div div input",  # 2 levels deep  
                "div div div input",  # 3 levels deep
                "input[type='text']",
                "input[type='search']",
                "textarea",  # Sometimes it's a textarea
                ".p-inputtext",  # PrimeNG input
                "p-inputtext input",  # PrimeNG wrapper
            ]
            
            for selector in selectors:
                try:
                    input_elem = parent_element.find_element(By.CSS_SELECTOR, selector)
                    if input_elem.is_displayed() and input_elem.is_enabled():
                        return input_elem
                except NoSuchElementException:
                    continue
            
            # Strategy 2: Use JavaScript to find nested input
            script = """
                var parent = arguments[0];
                var inputs = parent.querySelectorAll('input, textarea');
                for (var i = 0; i < inputs.length; i++) {
                    if (inputs[i].offsetParent !== null) { // is visible
                        return inputs[i];
                    }
                }
                return null;
            """
            try:
                nested_input = self.driver.execute_script(script, parent_element)
                if nested_input:
                    return nested_input
            except Exception:
                pass
            
            # Strategy 3: Try to find by traversing DOM manually
            def traverse_find(element, depth=0):
                if depth > max_depth:
                    return None
                
                try:
                    # Check if current element is input
                    if element.tag_name.lower() in ['input', 'textarea']:
                        return element
                    
                    # Traverse children
                    children = element.find_elements(By.CSS_SELECTOR, "*")
                    for child in children:
                        result = traverse_find(child, depth + 1)
                        if result:
                            return result
                except:
                    pass
                
                return None
            
            return traverse_find(parent_element)
            
        except Exception as e:
            log.error(f"Error finding nested input: {e}")
            return None

    def _process_xml_monitoring_pages(self):
        """Process multiple pages for XML monitoring.

        Returns True only when all pages were processed (normal end when there
        is no next page). Any failure or Stop returns False. Downloaded files
        are merged in `finally`, including on failure or Stop.
        """
        success = False
        try:
            page_number = 1

            while True:
                if self.is_stop_requested():
                    log.info("Stop requested, terminating process...")
                    return False

                self.update_progress(
                    f"Memproses halaman {page_number}...",
                    min(40 + (page_number * 5), 85),
                )

                if self._is_xml_monitoring_panel_open():
                    self.update_progress(
                        "Panel XML Monitoring terbuka, menunggu user klik View...", 45
                    )
                    if not self._wait_for_view_button_click():
                        self.update_progress("ERROR: Klik View tidak terdeteksi", 0)
                        return False
                else:
                    # Wait for table to load
                    if not self.wait_for_element("table tbody", timeout=10000):
                        log.error("Tabel tidak ditemukan")
                        if self._is_xml_monitoring_panel_open():
                            self.update_progress(
                                "Panel XML Monitoring terbuka, menunggu user klik View...",
                                45,
                            )
                            if not self._wait_for_view_button_click():
                                self.update_progress(
                                    "ERROR: Klik View tidak terdeteksi", 0
                                )
                                return False
                        else:
                            self.update_progress("ERROR: Tabel tidak ditemukan", 0)
                            return False
                    else:
                        # Wait for user to click View button and modal to appear
                        self.update_progress("Menunggu user klik View...", 45)
                        if not self._wait_for_view_button_click():
                            self.update_progress("ERROR: Klik View tidak terdeteksi", 0)
                            return False

                modal_ready = self._wait_for_modal()
                if not modal_ready:
                    if self._is_any_panel_open():
                        log.warning(
                            "Modal p-panel terdeteksi, lanjut ke proses download Excel"
                        )
                    else:
                        self.update_progress("ERROR: Modal Message Detail tidak muncul", 0)
                        return False

                # User will click "Start Process" manually
                # Wait a moment for user to complete the action
                self.update_progress("Menunggu user action (Start Process)...", 50)
                time.sleep(3)

                # Download Excel from modal
                if not self._download_excel_from_modal():
                    if not self.is_stop_requested():
                        self.update_progress("ERROR: Gagal mengunduh file Excel", 0)
                    return False

                # Close modal if still open
                self._close_modal()

                # Check for next page
                has_next = self.navigate_next_page()
                if not has_next:
                    log.info("No more pages to process")
                    success = True
                    return True

                page_number += 1
                time.sleep(2)

        except Exception as e:
            log.error(f"Error processing pages: {e}")
            return False
        finally:
            if self.downloaded_files:
                count = len(self.downloaded_files)
                try:
                    self.update_progress("Menggabungkan file Excel...", 90)
                    self._merge_files()
                except Exception as e:
                    log.error(f"Error merging files: {e}")
                if not success:
                    # Keep the failure/stop status visible after the merge message
                    if self.is_stop_requested():
                        self.update_progress(
                            f"Proses dihentikan, {count} file yang sudah diunduh digabungkan",
                            0,
                        )
                    else:
                        self.update_progress(
                            f"ERROR: Proses gagal, {count} file yang sudah diunduh digabungkan",
                            0,
                        )

    def _wait_for_modal(self, timeout=120):
        """Wait for modal with header='Message Detail' to appear"""
        try:
            if self._is_message_detail_panel_open():
                self.update_progress("Modal Message Detail ditemukan", 60)
                return True

            # Wait for modal with specific header - multiple strategies
            modal_selectors = [
                # Strategy 1: Direct header attribute
                'p-panel[header*="Message Detail"]',
                'div.p-panel[header*="Message Detail"]',
                
                # Strategy 2: Panel header
                '.p-panel-header',
                
                # Strategy 3: Generic modal/dialog
                '.p-dialog',
                '.p-modal',
                '.p-panel',
                
                # Strategy 4: By data attributes
                '[data-header*="Message Detail"]',
                '[aria-label*="Message Detail"]',
            ]
            
            start_time = time.time()
            while time.time() - start_time < timeout:
                if self.is_stop_requested():
                    return False

                if self._is_message_detail_panel_open():
                    self.update_progress("Modal Message Detail ditemukan", 60)
                    return True

                for selector in modal_selectors:
                    try:
                        elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                        for elem in elements:
                            if elem.is_displayed():
                                # Check if this is the right modal by looking for text content
                                try:
                                    if "message detail" in elem.text.lower():
                                        self.update_progress("Modal Message Detail ditemukan", 60)
                                        return True
                                except Exception:
                                    # If we can't get text, assume it's the right modal
                                    if any(
                                        class_name in (elem.get_attribute("class") or "")
                                        for class_name in ["p-panel", "p-dialog", "p-modal"]
                                    ):
                                        self.update_progress("Modal ditemukan", 60)
                                        return True
                            else:
                                # Element exists but not visible, check others
                                continue
                    except NoSuchElementException:
                        continue

                # Strategy 5: Use JavaScript to find modal by content
                script = """
                    var panels = document.querySelectorAll('p-panel, .p-panel, .p-dialog, .p-modal');
                    for (var i = 0; i < panels.length; i++) {
                        var panel = panels[i];
                        if (panel.offsetParent !== null) {
                            var header = panel.querySelector('.p-panel-header, [header], .header');
                            if (header && header.textContent.toLowerCase().indexOf('message detail') !== -1) {
                                return panel;
                            }
                        }
                    }
                    return null;
                """

                try:
                    modal = self.driver.execute_script(script)
                    if modal:
                        self.update_progress("Modal ditemukan via JavaScript", 60)
                        return True
                except Exception:
                    pass

                time.sleep(1)

            log.error("Timeout menunggu modal Message Detail")
            return False
            
        except Exception as e:
            log.error(f"Error waiting for modal: {e}")
            return False

    def _wait_for_view_button_click(self, timeout=120):
        """Wait for user to click button with id='ViewButton'"""
        try:
            start_time = time.time()
            while time.time() - start_time < timeout:
                if self.is_stop_requested():
                    return False

                if self._is_message_detail_panel_open():
                    return True

                try:
                    view_btn = self.driver.find_element(By.ID, "ViewButton")
                    if not view_btn.is_displayed():
                        time.sleep(1)
                        continue

                    aria_disabled = view_btn.get_attribute("aria-disabled")
                    class_name = view_btn.get_attribute("class") or ""

                    if aria_disabled == "true" or "p-disabled" in class_name:
                        self.update_progress("Klik View terdeteksi", 55)
                        return True
                except NoSuchElementException:
                    if self._is_message_detail_panel_open():
                        return True

                time.sleep(1)

            log.error("Timeout menunggu klik View")
            return False

        except Exception as e:
            log.error(f"Error waiting for View button click: {e}")
            return False

    def _download_excel_from_modal(self):
        """Download Excel file from modal"""
        try:
            self.update_progress("Mencari tombol export Excel...", 65)

            modal_panel = self._find_visible_panel(
                header_contains=["message detail", "xml monitoring"]
            )
            if not modal_panel:
                log.error("Modal p-panel tidak ditemukan")
                return False
            
            # Look for Excel export button with icon="pi pi-file-excel"
            excel_btn_selectors = [
                'button[icon="pi pi-file-excel"]',
                'span.pi.pi-file-excel',
                'button:has(span.pi.pi-file-excel)',
            ]
            
            excel_btn = None
            for selector in excel_btn_selectors:
                try:
                    elements = modal_panel.find_elements(By.CSS_SELECTOR, selector)
                    for elem in elements:
                        if elem.is_displayed() and elem.is_enabled():
                            # If we found the icon, get the parent button
                            if elem.tag_name == "span":
                                excel_btn = elem.find_element(By.XPATH, "./..")
                            else:
                                excel_btn = elem
                            break
                    if excel_btn:
                        break
                except NoSuchElementException:
                    continue
            
            if excel_btn:
                # Snapshot existing files before the click
                before = list_completed_files(self.xlsx_dir, ".xlsx")

                excel_btn.click()

                # Wait for download
                new_file = wait_for_new_file(
                    self.xlsx_dir,
                    ".xlsx",
                    before,
                    60,
                    self.is_stop_requested,
                )
                if new_file:
                    renamed_path = self._rename_downloaded_file(new_file)
                    if renamed_path:
                        self.downloaded_files.append(str(renamed_path))
                        self.update_progress(f"File terunduh: {renamed_path.name}", 75)
                    return True
                else:
                    if self.is_stop_requested():
                        log.info("Download dibatalkan oleh user")
                    else:
                        log.error("Timeout waiting for Excel download")
                    return False
            else:
                log.error("Excel export button not found in modal")
                return False
                
        except Exception as e:
            log.error(f"Error downloading Excel from modal: {e}")
            return False

    def _find_visible_panel(self, header_contains=None):
        """Find a visible p-panel or dialog, optionally by header text."""
        try:
            selectors = [
                "p-panel",
                "div.p-panel",
                ".p-dialog",
                ".p-modal",
            ]

            header_keywords = []
            if header_contains:
                if isinstance(header_contains, str):
                    header_keywords = [header_contains.lower()]
                else:
                    header_keywords = [value.lower() for value in header_contains]

            panels = []
            for selector in selectors:
                try:
                    panels.extend(self.driver.find_elements(By.CSS_SELECTOR, selector))
                except Exception:
                    continue

            for panel in panels:
                try:
                    if not panel.is_displayed():
                        continue

                    if not header_keywords:
                        return panel

                    header_attr = (panel.get_attribute("header") or "").lower()
                    header_text = ""
                    try:
                        header_el = panel.find_element(By.CSS_SELECTOR, ".p-panel-header")
                        header_text = (header_el.text or "").lower()
                    except Exception:
                        header_text = ""

                    if any(
                        keyword in header_attr or keyword in header_text
                        for keyword in header_keywords
                    ):
                        return panel
                except StaleElementReferenceException:
                    continue

            return None

        except Exception as e:
            log.error(f"Error finding visible panel: {e}")
            return None

    def _is_any_panel_open(self) -> bool:
        """Check if any modal panel/dialog is visible."""
        return self._find_visible_panel() is not None

    def _is_message_detail_panel_open(self) -> bool:
        """Check if Message Detail panel is visible."""
        return self._find_visible_panel(header_contains="message detail") is not None

    def _is_xml_monitoring_panel_open(self) -> bool:
        """Check if XML Monitoring panel is visible."""
        return self._find_visible_panel(header_contains="xml monitoring") is not None

    def _close_modal(self):
        """Close modal if still open"""
        try:
            # Try to find close button in modal
            close_selectors = [
                'button[icon="pi pi-times"]',
                '.p-dialog-header-close',
                'button.p-dialog-header-close',
            ]
            
            for selector in close_selectors:
                try:
                    close_btn = self.driver.find_element(By.CSS_SELECTOR, selector)
                    close_btn.click()
                    time.sleep(0.5)
                    return True
                except NoSuchElementException:
                    continue
                    
            return False
        except Exception as e:
            log.error(f"Error closing modal: {e}")
            return False

    def _rename_downloaded_file(self, original_path: Path) -> Path:
        """Rename downloaded file with standard convention"""
        try:
            today_str = datetime.now().strftime("%Y-%m-%d")
            
            # Determine prefix based on TaxType
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                prefix = "pk_xml_monitoring"
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                prefix = "pm_xml_monitoring"
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                prefix = "rpk_xml_monitoring"
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                prefix = "rpm_xml_monitoring"
            else:
                prefix = "xml_monitoring"

            new_name = f"{prefix}_{today_str}.xlsx"
            new_path = self.xlsx_dir / new_name

            # Handle collision
            counter = 1
            while new_path.exists():
                new_name = f"{prefix}_{today_str}_{counter}.xlsx"
                new_path = self.xlsx_dir / new_name
                counter += 1

            original_path.rename(new_path)
            return new_path

        except Exception as e:
            log.error(f"Error renaming {original_path}: {e}")
            return original_path

    def _merge_files(self):
        """Merge all downloaded files into one"""
        try:
            if not self.downloaded_files:
                return
                
            today_str = datetime.now().strftime("%Y-%m-%d")
            
            # Determine prefix based on TaxType
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                prefix = "pk_xml_monitoring"
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                prefix = "pm_xml_monitoring"
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                prefix = "rpk_xml_monitoring"
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                prefix = "rpm_xml_monitoring"
            else:
                prefix = "xml_monitoring"

            merged_stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            output_filename = f"{prefix}_{merged_stamp}_merged.xlsx"
            
            self.data_handler.merge_xlsx_files(self.downloaded_files, output_filename)
            self.update_progress(f"File berhasil digabungkan: {output_filename}", 100)
            
        except Exception as e:
            log.error(f"Error merging files: {e}")
            self.update_progress(f"Gagal menggabungkan file: {e}", 100)
