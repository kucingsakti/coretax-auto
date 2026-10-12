"""Get data action handler"""

import json
import time
from typing import Dict, List, Optional

from selenium.webdriver.common.by import By

from src.actions.base_action import BaseAction
from src.core.config import config
from src.models.enums import TaxType
from src.utils.data_handler import DataHandler
from src.utils.logger import log


class GetDataAction(BaseAction):
    """Handles data extraction from table"""

    def __init__(
        self,
        tax_type,
        driver,
        output_format: str = "json",
        browser_controller=None,
        masa_pajak_bulan: str = None,
        masa_pajak_tahun: str = None,
    ):
        """
        Initialize get data action

        Args:
            tax_type: Tax type
            driver: Selenium WebDriver
            output_format: Output format (json or xlsx)
            browser_controller: BrowserController instance for network tracking
            masa_pajak_bulan: Bulan masa pajak (e.g., "Januari", "Februari", etc.)
            masa_pajak_tahun: Tahun masa pajak (e.g., "2025")
        """
        super().__init__(tax_type, driver)
        self.output_format = output_format.lower()
        self.data_handler = DataHandler()
        self.browser_controller = browser_controller
        self.masa_pajak_bulan = masa_pajak_bulan
        self.masa_pajak_tahun = masa_pajak_tahun

    def execute(self) -> bool:
        """
        Execute data extraction

        This method will use network capture if browser_controller is available,
        otherwise falls back to HTML table extraction

        Returns:
            bool: True if successful
        """
        # Try network capture method first if available
        if self.browser_controller:
            log.info("Using network capture method for data extraction")
            return self.execute_with_network_capture()

        return self.execute_with_html_extraction()

    def execute_with_html_extraction(self) -> bool:
        """
        Execute data extraction by scraping the HTML table

        Returns:
            bool: True if successful
        """
        try:
            log.info("Using HTML table extraction method")

            self.update_progress("Mencari tabel data...", 10)

            # Apply period filters first, so the table matches the requested period
            if self.masa_pajak_tahun and not self._select_tahun_pajak():
                log.error("Gagal memilih tahun pajak")
                self.update_progress("ERROR: Gagal memilih tahun pajak", 0)
                return False

            if self.masa_pajak_bulan and not self._select_masa_pajak():
                log.error("Gagal memilih masa pajak")
                self.update_progress("ERROR: Gagal memilih masa pajak", 0)
                return False

            # Wait for table to load
            table_selectors = [
                "table.p-datatable-table",
                "table",
                ".p-datatable",
                '[role="table"]',
            ]

            table_selector = None
            for selector in table_selectors:
                if self.wait_for_element(selector, timeout=5000):
                    table_selector = selector
                    log.info(f"Found table with selector: {selector}")
                    break

            if not table_selector:
                log.error("Tabel tidak ditemukan")
                self.update_progress("ERROR: Tabel tidak ditemukan", 0)
                return False

            all_data = []
            page_number = 1
            max_pages = 999  # Safety limit

            while page_number <= max_pages:
                if self.is_stop_requested():
                    log.info("Stop requested, terminating extraction")
                    self.update_progress("Proses dihentikan", 0)
                    return False

                self.update_progress(
                    f"Mengekstrak halaman {page_number}...", 10 + (page_number * 2)
                )
                page_data = self.extract_table_data(table_selector)
                if page_data:
                    all_data.extend(page_data)
                log.info(f"Total rows so far: {len(all_data)}")

                if self.is_stop_requested():
                    log.info("Stop requested, terminating extraction")
                    self.update_progress("Proses dihentikan", 0)
                    return False

                if not self._click_next_page():
                    break

                # Wait for next page to load
                time.sleep(2.5)
                page_number += 1

            # Drop rows identical to an already-collected row (e.g. last page re-read)
            seen = set()
            data = []
            for row in all_data:
                key = tuple(row.items())
                if key in seen:
                    continue
                seen.add(key)
                data.append(row)

            if not data:
                log.warning("Tidak ada data yang diekstrak")
                self.update_progress("WARNING: Tidak ada data", 0)
                return False

            self.update_progress(f"Menyimpan {len(data)} baris data...", 90)

            filename = self._generate_filename()
            if self.output_format == "json":
                filepath = self.data_handler.save_json(data, filename)
            else:  # xlsx
                filepath = self.data_handler.save_xlsx(data, filename)

            self.update_progress(f"Data tersimpan: {filepath}", 100)
            log.info(f"Data extracted successfully: {len(data)} rows")

            return True

        except Exception as e:
            log.error(f"Error extracting data: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

    def execute_with_network_capture(self) -> bool:
        """
        Execute data extraction using network response capture with pagination

        Returns:
            bool: True if successful
        """
        try:
            if not self.browser_controller:
                log.error("Browser controller not provided, cannot use network capture")
                return self.execute_with_html_extraction()

            # Check if network tracking is available
            if not self.browser_controller.is_network_tracking_available():
                log.warning(
                    "Network tracking not available, falling back to HTML extraction"
                )
                log.warning("Browser was not launched with Selenium Wire")
                return self.execute_with_html_extraction()

            # Clear previous responses to start fresh
            self.browser_controller.clear_network_responses()
            log.info("Cleared previous network responses")

            self.update_progress("Memulai ekstraksi data dari network...", 5)

            # Determine API URL based on tax type
            if self.tax_type == TaxType.PAJAK_KELUARAN:
                api_url_pattern = "outputinvoice/list"
                api_url = config.get("urls.CORETAX_URL_LIST_PK")
            elif self.tax_type == TaxType.PAJAK_MASUKAN:
                api_url_pattern = "inputinvoice/list"
                api_url = config.get("urls.CORETAX_URL_LIST_PM")
            elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
                api_url_pattern = "outputinvoicereturn/list"
                api_url = config.get("urls.CORETAX_URL_LIST_PK_RETUR")
            elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
                api_url_pattern = "inputinvoicereturn/list"
                api_url = config.get("urls.CORETAX_URL_LIST_PM_RETUR")
            else:
                # Default fallback
                api_url_pattern = "outputinvoice/list"
                api_url = config.get("urls.CORETAX_URL_LIST_PK")

            log.info(f"Monitoring API: {api_url}")

            all_data = []
            page_number = 1
            max_pages = 999  # Safety limit

            while page_number <= max_pages:
                if self.is_stop_requested():
                    log.info("Stop requested, terminating extraction")
                    break

                self.update_progress(
                    f"Mengekstrak halaman {page_number}...", 10 + (page_number * 2)
                )

                # For first page, check if we already have data loaded
                if page_number == 1:
                    log.info("Checking for existing data on page 1...")
                    # Wait a bit for page to load
                    time.sleep(2)

                    # Try to get response from request history
                    has_filters = bool(self.masa_pajak_tahun or self.masa_pajak_bulan)
                    # An already-loaded response may not match the requested
                    # period, so with filters we always apply them and re-fetch.
                    response_data = (
                        None
                        if has_filters
                        else self.browser_controller.get_latest_response(
                            api_url_pattern
                        )
                    )

                    if not response_data:
                        log.info(
                            "No existing response found, waiting for new request..."
                        )
                        # Clear and wait for new response
                        self.browser_controller.clear_network_responses()

                        # Set filters: Tahun first, then Bulan
                        if self.masa_pajak_tahun and not self._select_tahun_pajak():
                            log.error("Gagal memilih tahun pajak")
                            self.update_progress("ERROR: Gagal memilih tahun pajak", 0)
                            return False

                        if self.masa_pajak_bulan and not self._select_masa_pajak():
                            log.error("Gagal memilih masa pajak")
                            self.update_progress("ERROR: Gagal memilih masa pajak", 0)
                            return False

                        # Try to trigger a refresh by clicking a button or reloading
                        try:
                            # Look for refresh/search button
                            refresh_selectors = [
                                'button[icon*="pi-refresh"]',
                                'button[aria-label*="search"]',
                                "button.pi-refresh",
                                'button[type="submit"]',
                            ]

                            for selector in refresh_selectors:
                                buttons = self.driver.find_elements(
                                    By.CSS_SELECTOR, selector
                                )
                                if buttons:
                                    log.info(
                                        f"Clicking button to trigger request: {selector}"
                                    )
                                    buttons[0].click()
                                    time.sleep(1)
                                    break
                        except Exception as e:
                            log.debug(f"Could not click refresh button: {e}")

                        response_data = (
                            self.browser_controller.wait_for_network_response(
                                api_url_pattern, timeout=30
                            )
                        )
                else:
                    # For subsequent pages, clear and wait for new response
                    self.browser_controller.clear_network_responses()

                    # Wait for network response
                    log.info(f"Waiting for response from page {page_number}...")
                    response_data = self.browser_controller.wait_for_network_response(
                        api_url_pattern, timeout=30
                    )

                if not response_data:
                    log.warning(f"No response received for page {page_number}")

                    # Retry once with longer timeout
                    if page_number == 1:
                        log.info("Retrying with longer timeout...")
                        time.sleep(2)
                        response_data = (
                            self.browser_controller.wait_for_network_response(
                                api_url_pattern, timeout=10
                            )
                        )

                        if not response_data:
                            log.error("Retry failed, no response received")
                            break
                    else:
                        break

                # Parse response body
                try:
                    body = response_data["body"]

                    # Check if body is None or empty
                    if body is None:
                        log.error("Response body is None")
                        break

                    if isinstance(body, bytes) and len(body) == 0:
                        log.error("Response body is empty (0 bytes)")
                        break

                    log.debug(
                        f"Body type: {type(body)}, size: {len(body) if body else 0}"
                    )

                    # Handle compressed response (gzip, deflate, br)
                    if isinstance(body, bytes):
                        # Log first few bytes for debugging
                        if len(body) >= 2:
                            log.info(f"First 2 bytes (hex): {body[:2].hex()}")

                        # Check if response is compressed by magic bytes FIRST
                        # This is more reliable than headers
                        decompressed = False

                        # Check for Zstandard compression (magic bytes: 28 b5 2f fd)
                        # Note: First 2 bytes are 28 b5, full magic is 28 b5 2f fd
                        is_zstd = (
                            len(body) >= 4 and body[:4] == b"\x28\xb5\x2f\xfd"
                        ) or (len(body) >= 2 and body[:2] == b"\x28\xb5")

                        if is_zstd:
                            log.info("Detected Zstandard compression")
                            try:
                                import io

                                import zstandard as zstd

                                dctx = zstd.ZstdDecompressor()

                                # Use streaming decompression (works for all zstd data)
                                stream_reader = dctx.stream_reader(io.BytesIO(body))
                                body = stream_reader.read()
                                stream_reader.close()
                                log.info(
                                    f"✓ Decompressed zstd (streaming): {len(body)} bytes"
                                )
                                decompressed = True

                            except ImportError:
                                log.error(
                                    "Zstandard not installed! Install with: pip install zstandard"
                                )
                            except Exception as e:
                                log.error(f"Failed to decompress zstd: {e}")

                        elif len(body) >= 2 and body[:2] == b"\x1f\x8b":
                            # Gzip compressed (magic bytes: 1f 8b)
                            import gzip

                            try:
                                body = gzip.decompress(body)
                                log.info(
                                    f"✓ Decompressed gzip response: {len(body)} bytes"
                                )
                                decompressed = True
                            except Exception as e:
                                log.error(f"Failed to decompress gzip: {e}")

                        elif len(body) >= 2 and body[:2] in [
                            b"\x78\x9c",
                            b"\x78\x01",
                            b"\x78\xda",
                        ]:
                            # Deflate compressed (magic bytes: 78 9c, 78 01, 78 da)
                            import zlib

                            try:
                                body = zlib.decompress(body)
                                log.info(
                                    f"✓ Decompressed deflate response: {len(body)} bytes"
                                )
                                decompressed = True
                            except Exception as e:
                                log.error(f"Failed to decompress deflate: {e}")

                        else:
                            # Check Content-Encoding header as fallback
                            headers = response_data.get("headers", {})
                            content_encoding = headers.get(
                                "Content-Encoding", headers.get("content-encoding", "")
                            ).lower()

                            if content_encoding:
                                log.info(f"Content-Encoding header: {content_encoding}")

                            if content_encoding == "zstd":
                                try:
                                    import io

                                    import zstandard as zstd

                                    dctx = zstd.ZstdDecompressor()

                                    # Use streaming decompression
                                    stream_reader = dctx.stream_reader(io.BytesIO(body))
                                    body = stream_reader.read()
                                    stream_reader.close()
                                    log.info(
                                        f"✓ Decompressed zstd (from header): {len(body)} bytes"
                                    )
                                    decompressed = True
                                except ImportError:
                                    log.error(
                                        "Zstandard not installed! Install with: pip install zstandard"
                                    )
                                except Exception as e:
                                    log.error(f"Failed to decompress zstd: {e}")

                            elif content_encoding == "gzip":
                                import gzip

                                try:
                                    body = gzip.decompress(body)
                                    log.info(
                                        f"✓ Decompressed gzip (from header): {len(body)} bytes"
                                    )
                                    decompressed = True
                                except Exception as e:
                                    log.error(f"Failed to decompress gzip: {e}")

                            elif content_encoding == "deflate":
                                import zlib

                                try:
                                    body = zlib.decompress(body)
                                    log.info(
                                        f"✓ Decompressed deflate (from header): {len(body)} bytes"
                                    )
                                    decompressed = True
                                except Exception as e:
                                    log.error(f"Failed to decompress deflate: {e}")

                            elif content_encoding == "br":
                                try:
                                    import brotli

                                    body = brotli.decompress(body)
                                    log.info(
                                        f"✓ Decompressed brotli: {len(body)} bytes"
                                    )
                                    decompressed = True
                                except ImportError:
                                    log.warning(
                                        "Brotli not installed, cannot decompress"
                                    )
                                except Exception as e:
                                    log.error(f"Failed to decompress brotli: {e}")

                        if not decompressed:
                            log.info("No compression detected, body is plain")

                        # Decode to string
                        try:
                            body = body.decode("utf-8")
                            log.info("✓ Decoded with utf-8")
                        except UnicodeDecodeError as e:
                            log.warning(f"UTF-8 decode failed: {e}")
                            # Try other encodings
                            for encoding in ["latin-1", "iso-8859-1", "cp1252"]:
                                try:
                                    body = body.decode(encoding)
                                    log.warning(f"Decoded with {encoding} (fallback)")
                                    break
                                except UnicodeDecodeError:
                                    continue
                            else:
                                log.error("Failed to decode response with any encoding")
                                raise

                    # Check if body is empty string
                    if not body or (isinstance(body, str) and body.strip() == ""):
                        log.error("Response body is empty after decoding")
                        log.debug(f"Body value: '{body}'")
                        break

                    log.debug(f"Body preview: {body[:200]}")

                    response_json = json.loads(body)
                    log.info(f"Response received: {response_data['status']}")
                    if isinstance(response_json, dict):
                        log.info(f"Response keys: {list(response_json.keys())}")

                    # Extract data from response (adjust based on actual API structure)
                    page_data = self._extract_data_from_response(response_json)

                    if not page_data:
                        log.info(f"No data found on page {page_number}")
                        break

                    all_data.extend(page_data)
                    log.info(f"Extracted {len(page_data)} rows from page {page_number}")
                    log.info(f"Total rows so far: {len(all_data)}")

                except json.JSONDecodeError as e:
                    log.error(f"Failed to parse JSON response: {e}")
                    log.debug(f"Response body preview: {str(body)[:200]}")
                    break
                except Exception as e:
                    log.error(f"Error processing response: {e}")
                    import traceback

                    log.debug(traceback.format_exc())
                    break

                # Look for next page button
                self.update_progress(
                    f"Mencari tombol halaman berikutnya...", 10 + (page_number * 2) + 1
                )

                if not self._click_next_page():
                    log.info("No more pages available")
                    break

                # Wait for next page to load
                time.sleep(2.5)
                page_number += 1

            if not all_data:
                log.warning("Tidak ada data yang diekstrak")
                self.update_progress("WARNING: Tidak ada data", 0)
                return False

            self.update_progress(f"Menyimpan {len(all_data)} baris data...", 90)

            # Generate filename with masa pajak
            filename = self._generate_filename()

            # Save data
            if self.output_format == "json":
                filepath = self.data_handler.save_json(all_data, filename=filename)
            else:  # xlsx
                filepath = self.data_handler.save_xlsx(all_data, filename=filename)

            self.update_progress(f"Data tersimpan: {filepath}", 100)
            log.info(
                f"Data extracted successfully: {len(all_data)} rows from {page_number - 1} pages"
            )

            return True

        except Exception as e:
            log.error(f"Error in network capture extraction: {e}")
            self.update_progress(f"ERROR: {str(e)}", 0)
            return False

        # finally:
        #     # Always clear network responses after process completes (success or failure)
        #     if self.browser_controller:
        #         self.browser_controller.clear_network_responses()
        #         log.info("Cleared network responses after process completion")

    def _extract_data_from_response(self, response_json: dict) -> List[Dict]:
        """
        Extract data from API response JSON

        Args:
            response_json: Parsed JSON response

        Returns:
            List[Dict]: Extracted data rows
        """
        try:
            # CoreTax API structure: response['Payload']['Data']
            if "Payload" in response_json and "Data" in response_json["Payload"]:
                data = response_json["Payload"]["Data"]
                log.info(f"Found data in Payload.Data structure")
            # Fallback patterns for other possible structures
            elif "data" in response_json:
                data = response_json["data"]
            elif "results" in response_json:
                data = response_json["results"]
            elif "items" in response_json:
                data = response_json["items"]
            elif "content" in response_json:
                data = response_json["content"]
            elif isinstance(response_json, list):
                data = response_json
            else:
                log.warning(
                    f"Unknown response structure. Keys: {list(response_json.keys())}"
                )
                # Try to log the structure for debugging
                if response_json:
                    log.debug(
                        f"Response structure: {json.dumps(response_json, indent=2)[:500]}"
                    )
                data = []

            if isinstance(data, list):
                log.info(f"Successfully extracted {len(data)} items from response")
                return data
            else:
                log.warning(f"Data is not a list: {type(data)}")
                return []

        except Exception as e:
            log.error(f"Error extracting data from response: {e}")
            return []

    def _generate_filename(self) -> str:
        """
        Generate filename with masa pajak information

        Returns:
            str: Generated filename
        """
        from datetime import datetime

        # Base name based on tax type
        if self.tax_type == TaxType.PAJAK_KELUARAN:
            base_name = "pajak_keluaran"
        elif self.tax_type == TaxType.PAJAK_MASUKAN:
            base_name = "pajak_masukan"
        elif self.tax_type == TaxType.RETUR_PAJAK_KELUARAN:
            base_name = "retur_pajak_keluaran"
        elif self.tax_type == TaxType.RETUR_PAJAK_MASUKAN:
            base_name = "retur_pajak_masukan"
        else:
            base_name = "pajak_keluaran"

        # Add masa pajak if available
        masa_pajak_str = ""
        if self.masa_pajak_bulan or self.masa_pajak_tahun:
            # Map Indonesian month names to numbers
            bulan_map = {
                "Januari": "01",
                "Februari": "02",
                "Maret": "03",
                "April": "04",
                "Mei": "05",
                "Juni": "06",
                "Juli": "07",
                "Agustus": "08",
                "September": "09",
                "Oktober": "10",
                "November": "11",
                "Desember": "12",
            }

            tahun = self.masa_pajak_tahun or datetime.now().strftime("%Y")
            bulan = (
                bulan_map.get(self.masa_pajak_bulan, "00")
                if self.masa_pajak_bulan
                else "00"
            )

            masa_pajak_str = f"_{tahun}{bulan}"

        # Add timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Generate filename with extension
        extension = "json" if self.output_format == "json" else "xlsx"
        filename = f"{base_name}{masa_pajak_str}_{timestamp}.{extension}"

        log.info(f"Generated filename: {filename}")
        return filename

    def _select_tahun_pajak(self) -> bool:
        """
        Select tahun pajak (tax year) from filter input

        Returns:
            bool: True if selection successful
        """
        try:
            from selenium.webdriver.common.keys import Keys

            if not self.masa_pajak_tahun:
                log.debug("No masa pajak tahun specified, skipping filter")
                return True

            log.info(f"Selecting tahun pajak: {self.masa_pajak_tahun}")

            # Find the filter container
            filter_container_selector = "#filterTaxInvoiceYear"

            try:
                # Wait for filter container to be present
                if not self.wait_for_element(filter_container_selector, timeout=5000):
                    log.warning("Tahun pajak filter not found")
                    return False

                # Find the filter container
                filter_container = self.driver.find_element(
                    By.CSS_SELECTOR, filter_container_selector
                )

                # Find input element inside the container (may be nested)
                input_element = None

                # Try different selectors to find the input
                input_selectors = [
                    "input",
                    'input[type="text"]',
                    ".p-inputtext",
                    "input.p-inputtext",
                    ".p-dropdown input",
                    ".p-autocomplete input",
                ]

                for selector in input_selectors:
                    try:
                        inputs = filter_container.find_elements(
                            By.CSS_SELECTOR, selector
                        )
                        if inputs:
                            input_element = inputs[0]
                            log.debug(f"Found input with selector: {selector}")
                            break
                    except Exception:
                        continue

                # If not found inside container, try finding by full path
                if not input_element:
                    full_selectors = [
                        "#filterTaxInvoiceYear input",
                        "#filterTaxInvoiceYear .p-inputtext",
                        "p-columnfilter#filterTaxInvoiceYear input",
                        '[id="filterTaxInvoiceYear"] input',
                    ]

                    for selector in full_selectors:
                        try:
                            inputs = self.driver.find_elements(
                                By.CSS_SELECTOR, selector
                            )
                            if inputs:
                                input_element = inputs[0]
                                log.debug(f"Found input with full selector: {selector}")
                                break
                        except Exception:
                            continue

                if not input_element:
                    log.warning("Could not find input element for tahun pajak filter")
                    return False

                # Click to focus
                log.info("Clicking tahun pajak input...")
                input_element.click()
                time.sleep(0.3)

                # Clear existing value
                input_element.send_keys(Keys.CONTROL + "a")
                time.sleep(0.1)

                # Type the year
                log.info(f"Typing: {self.masa_pajak_tahun}")
                input_element.send_keys(self.masa_pajak_tahun)
                time.sleep(0.5)

                # Press enter to confirm
                log.info("Pressing enter to confirm...")
                input_element.send_keys(Keys.ENTER)
                time.sleep(0.5)

                log.info(f"✓ Tahun pajak selected: {self.masa_pajak_tahun}")
                return True

            except Exception as e:
                log.error(f"Error selecting tahun pajak: {e}")
                return False

        except Exception as e:
            log.error(f"Error in _select_tahun_pajak: {e}")
            return False

    def _select_masa_pajak(self) -> bool:
        """
        Select masa pajak (tax period/month) from dropdown filter

        Returns:
            bool: True if selection successful
        """
        try:
            from selenium.webdriver.common.action_chains import ActionChains
            from selenium.webdriver.common.keys import Keys

            if not self.masa_pajak_bulan:
                log.debug("No masa pajak bulan specified, skipping filter")
                return True

            log.info(f"Selecting bulan pajak: {self.masa_pajak_bulan}")

            # Find the dropdown element
            dropdown_selector = "#filterTaxInvoicePeriod"

            try:
                # Wait for dropdown to be present
                if not self.wait_for_element(dropdown_selector, timeout=5000):
                    log.warning("Masa pajak dropdown not found")
                    return False

                # Find the dropdown
                dropdown = self.driver.find_element(By.CSS_SELECTOR, dropdown_selector)

                # Click to open dropdown
                log.info("Clicking bulan pajak dropdown...")
                dropdown.click()
                time.sleep(1)

                # Use ActionChains to send keys to browser (not to specific element)
                actions = ActionChains(self.driver)

                # Type the month name to filter
                log.info(f"Typing: {self.masa_pajak_bulan}")
                actions.send_keys(self.masa_pajak_bulan).perform()
                time.sleep(1)

                # Press arrow down to select first matching option
                log.info("Pressing arrow down...")
                actions.send_keys(Keys.ARROW_DOWN).perform()
                time.sleep(0.5)

                # Press enter to confirm selection
                log.info("Pressing enter to confirm...")
                actions.send_keys(Keys.ENTER).perform()
                time.sleep(1)

                log.info(f"✓ Bulan pajak selected: {self.masa_pajak_bulan}")
                return True

            except Exception as e:
                log.error(f"Error selecting bulan pajak: {e}")
                return False

        except Exception as e:
            log.error(f"Error in _select_masa_pajak: {e}")
            return False

    def _click_next_page(self) -> bool:
        """
        Find and click the next page button in pagination

        Returns:
            bool: True if next button found and clicked
        """
        try:
            from selenium.webdriver.common.action_chains import ActionChains
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.support.ui import WebDriverWait

            # Common pagination selectors (CoreTax specific first)
            next_button_selectors = [
                # CoreTax specific - exact class match
                "button.p-paginator-next.p-paginator-element:not(.p-disabled)",
                "button.p-paginator-next:not(.p-disabled)",
                # Generic PrimeNG/PrimeFaces selectors
                ".p-paginator-next:not(.p-disabled)",
                'button[aria-label="Next Page"]:not([disabled])',
                "a.p-paginator-next:not(.p-disabled)",
                # Generic selectors
                'button[class*="paginator-next"]:not([disabled])',
                'button[class*="next"]:not([disabled])',
                'a[class*="next"]:not(.disabled)',
                ".pagination .next:not(.disabled) a",
                'button[aria-label*="next"]:not([disabled])',
            ]

            for selector in next_button_selectors:
                try:
                    # Try to find the button
                    buttons = self.driver.find_elements(By.CSS_SELECTOR, selector)

                    for button in buttons:
                        # Check if button is visible and enabled
                        if button.is_displayed() and button.is_enabled():
                            log.info(f"Found next button with selector: {selector}")

                            # Check if button has p-disabled class (double check)
                            button_classes = button.get_attribute("class") or ""
                            if "p-disabled" in button_classes:
                                log.info("Button has p-disabled class, skipping")
                                continue

                            # Scroll into view with offset to ensure visibility
                            self.driver.execute_script(
                                """
                                arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});
                            """,
                                button,
                            )
                            time.sleep(0.5)

                            # Wait for any loading overlay to disappear
                            try:
                                WebDriverWait(self.driver, 5).until_not(
                                    EC.presence_of_element_located(
                                        (
                                            By.CSS_SELECTOR,
                                            ".p-datatable-loading-overlay",
                                        )
                                    )
                                )
                            except Exception:
                                pass  # No loading overlay, continue

                            # Try multiple click methods
                            click_success = False

                            # Method 1: ActionChains with move and click
                            try:
                                log.debug("Trying ActionChains click...")
                                actions = ActionChains(self.driver)
                                actions.move_to_element(button).pause(
                                    0.3
                                ).click().perform()
                                click_success = True
                                log.info("Clicked using ActionChains")
                            except Exception as e:
                                log.debug(f"ActionChains click failed: {e}")

                            # Method 2: Direct click
                            if not click_success:
                                try:
                                    log.debug("Trying direct click...")
                                    button.click()
                                    click_success = True
                                    log.info("Clicked using direct click")
                                except Exception as e:
                                    log.debug(f"Direct click failed: {e}")

                            # Method 3: JavaScript click with event dispatch
                            if not click_success:
                                try:
                                    log.debug("Trying JavaScript click with events...")
                                    self.driver.execute_script(
                                        """
                                        var element = arguments[0];
                                        var event = new MouseEvent('click', {
                                            view: window,
                                            bubbles: true,
                                            cancelable: true
                                        });
                                        element.dispatchEvent(event);
                                    """,
                                        button,
                                    )
                                    click_success = True
                                    log.info("Clicked using JavaScript event dispatch")
                                except Exception as e:
                                    log.debug(f"JavaScript event click failed: {e}")

                            # Method 4: Simple JavaScript click
                            if not click_success:
                                try:
                                    log.debug("Trying simple JavaScript click...")
                                    self.driver.execute_script(
                                        "arguments[0].click();", button
                                    )
                                    click_success = True
                                    log.info("Clicked using simple JavaScript click")
                                except Exception as e:
                                    log.debug(f"Simple JavaScript click failed: {e}")

                            if click_success:
                                log.info("Next button clicked successfully")

                                # Wait for loading to start and finish
                                time.sleep(0.5)
                                try:
                                    # Wait for loading overlay to appear then disappear
                                    WebDriverWait(self.driver, 2).until(
                                        EC.presence_of_element_located(
                                            (
                                                By.CSS_SELECTOR,
                                                ".p-datatable-loading-overlay, .loading",
                                            )
                                        )
                                    )
                                    WebDriverWait(self.driver, 10).until_not(
                                        EC.presence_of_element_located(
                                            (
                                                By.CSS_SELECTOR,
                                                ".p-datatable-loading-overlay, .loading",
                                            )
                                        )
                                    )
                                    log.info("Loading completed")
                                except Exception:
                                    pass  # No loading indicator, continue

                                return True

                except Exception as e:
                    log.debug(f"Selector {selector} failed: {e}")
                    continue

            log.info("No next page button found or all buttons are disabled")
            return False

        except Exception as e:
            log.error(f"Error clicking next page: {e}")
            return False

    def extract_table_data(self, table_selector: str) -> List[Dict]:
        """
        Extract data from HTML table

        Args:
            table_selector: CSS selector for table

        Returns:
            List[Dict]: Extracted data
        """
        try:
            # Get table headers using JavaScript
            headers_script = f"""
                var headers = [];
                var headerCells = document.querySelectorAll('{table_selector} thead th');
                if (headerCells.length === 0) {{
                    headerCells = document.querySelectorAll('{table_selector} tr:first-child td');
                }}
                headerCells.forEach(function(cell) {{
                    headers.push(cell.textContent.trim());
                }});
                return headers;
            """
            headers = self.driver.execute_script(headers_script)

            if not headers:
                log.error("Could not extract headers")
                return []

            headers = [h or f"Column_{i}" for i, h in enumerate(headers, start=1)]

            log.info(f"Found {len(headers)} columns: {headers}")

            # Get table rows using JavaScript
            rows_script = f"""
                var rows = [];
                var tableRows = document.querySelectorAll('{table_selector} tbody tr');
                var headers = arguments[0];

                tableRows.forEach(function(row) {{
                    var cells = row.querySelectorAll('td');
                    var rowData = {{}};
                    cells.forEach(function(cell, index) {{
                        var header = headers[index] || 'Column_' + (index + 1);
                        rowData[header] = cell.textContent.trim();
                    }});
                    rows.push(rowData);
                }});

                return rows;
            """
            rows = self.driver.execute_script(rows_script, headers)

            log.info(f"Extracted {len(rows)} rows")
            return rows

        except Exception as e:
            log.error(f"Error extracting table data: {e}")
            return []
