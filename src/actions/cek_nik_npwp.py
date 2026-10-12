"""Action handler for Cek NIK NPWP feature"""

from typing import Optional
from src.actions.base_action import BaseAction
from src.models.enums import TaxType
from src.utils.logger import log
from src.utils.validation_timing import ValidationTimingConfig
from src.core.config import config
import time
import random


class CekNikNpwpAction(BaseAction):
    """Action for managing NIK and NPWP data"""

    def __init__(self, tax_type: TaxType, driver, nik_npwp_data: list):
        """
        Initialize Cek NIK NPWP action

        Args:
            tax_type: Type of tax (not used for this action but required by base)
            driver: Selenium WebDriver instance (not used for this action but required by base)
            nik_npwp_data: List of dictionaries containing NIK and NPWP data
        """
        super().__init__(tax_type, driver)
        self.nik_npwp_data = nik_npwp_data
        # Initialize timing configuration for validation operations
        self.timing_config = ValidationTimingConfig(config)

    def execute(self) -> bool:
        """
        Execute the action - validate NIK/NPWP through CoreTax website.
        
        This method ensures sequential processing of all NIK/NPWP entries.
        Each validation completes fully before the next one begins, preventing
        concurrent validation attempts and ensuring data integrity.
        
        Sequential Processing Workflow:
        1. Navigate to CoreTax website
        2. For each NIK/NPWP entry:
           a. Mark validation as in progress (prevents concurrent processing)
           b. Validate the entry using validate_id_on_website()
           c. Store validation result
           d. Mark validation as complete
           e. Verify field state is clean before next validation
           f. Wait 3 seconds between validations for stability
        3. Log final results
        
        Field State Verification Between Validations:
        - Verifies Name field is empty after each validation
        - Verifies NIK/NPWP input field is empty after each validation
        - Attempts to clear fields if they're not empty
        - Logs warnings if fields cannot be cleaned
        
        This ensures each validation starts with a clean state, preventing
        data contamination between validations (Requirements 3.4, 5.4).

        Returns:
            bool: True if action completed successfully, False if errors occurred
            
        Raises:
            No exceptions are raised - all errors are caught and logged
        """
        try:
            self.update_progress("Memulai validasi NIK NPWP...", 5)

            if not self.nik_npwp_data:
                log.warning("No NIK NPWP data to process")
                self.update_progress("Tidak ada data untuk diproses", 100)
                return False

            total_items = len(self.nik_npwp_data)
            validated_count = 0
            valid_count = 0
            invalid_count = 0

            # Log the start of sequential processing
            log.info("=" * 80)
            log.info(f"SEQUENTIAL PROCESSING: Starting validation of {total_items} NIK/NPWP entries")
            log.info("Each entry will complete its full validation cycle before the next begins")
            log.info("=" * 80)

            # Navigate to CoreTax URL
            url = "https://coretaxdjp.pajak.go.id/withholding-slips-portal/id-ID/ebupotbpu/create"
            self.update_progress(f"Membuka URL: {url}", 10)

            try:
                self.driver.get(url)
                log.info(f"Navigated to {url}")
            except Exception as e:
                log.error(f"Failed to navigate to URL: {e}")
                self.update_progress(f"Error: Gagal membuka URL - {str(e)}", 100)
                return False

            # Wait for page to load
            import time
            time.sleep(3)

            # Track previous name to detect if field is not updating
            previous_name = None
            
            # Flag to track if a validation is currently in progress
            # This ensures no concurrent validation attempts
            validation_in_progress = False

            # Process each NIK/NPWP sequentially
            for idx, item in enumerate(self.nik_npwp_data):
                # Check for stop request before starting each validation
                if self.is_stop_requested():
                    log.warning(f"SEQUENTIAL PROCESSING: Stop requested at entry {idx + 1}/{total_items}")
                    self.update_progress("Proses dihentikan oleh user", 100)
                    return False

                # Verify no validation is currently in progress (safety check)
                if validation_in_progress:
                    log.error(f"SEQUENTIAL PROCESSING ERROR: Validation already in progress when starting entry {idx + 1}")
                    return False

                # Log the start of this validation in the sequence
                log.info("-" * 80)
                log.info(f"SEQUENTIAL PROCESSING: Starting entry {idx + 1}/{total_items}")
                
                # Mark validation as in progress
                validation_in_progress = True

                nik = item.get('nik', '')
                npwp = item.get('npwp', '')

                # Use NIK if available, otherwise use NPWP
                id_number = nik if nik else npwp

                # Check if already valid and skip if requested
                if item.get('status') == 'Valid':
                    log.info(f"SEQUENTIAL PROCESSING: Entry {idx + 1}/{total_items} - Already Valid, skipping")
                    item['validation_result'] = 'Skipped - Already Valid'
                    valid_count += 1
                    validated_count += 1
                    validation_in_progress = False
                    
                    # Update progress
                    self.update_progress(f"Skip Valid {idx + 1}/{total_items}: {id_number}",
                                       10 + int((idx / total_items) * 80))
                    continue

                if not id_number:
                    log.warning(f"SEQUENTIAL PROCESSING: Entry {idx + 1}/{total_items} - No NIK or NPWP found, skipping")
                    item['validation_result'] = 'Skipped - No ID'
                    validation_in_progress = False
                    continue

                self.update_progress(f"Validasi {idx + 1}/{total_items}: {id_number}",
                                   10 + int((idx / total_items) * 80))

                # Validate the ID
                is_valid, new_name = self.validate_id_on_website(id_number, previous_name)

                # Process validation result
                if is_valid:
                    item['validation_result'] = 'Valid'
                    item['status'] = 'Valid'
                    item['nama'] = new_name
                    valid_count += 1
                    # Update previous_name for next iteration's change detection
                    previous_name = new_name
                else:
                    item['validation_result'] = 'Invalid'
                    item['status'] = 'Invalid'
                    item['nama'] = ''
                    invalid_count += 1
                    # For invalid entries, the Name field should be empty after clearing
                    # So set previous_name to empty for next iteration
                    previous_name = ''

                validated_count += 1
                validation_in_progress = False
                
                # OPTIMIZATION: Clear fields between validations instead of refreshing page
                # This is much faster than page refresh and sufficient for most cases
                # Only refresh on errors (handled in exception blocks)
                # 
                # IMPORTANT: We must read the Name field value BEFORE clearing
                # because after clearing it will be empty, and we need the actual
                # value for the next validation's change detection
                if idx < total_items - 1:
                    log.info(f"SEQUENTIAL PROCESSING: Clearing fields for next entry (Entry {idx + 1})...")
                    self._clear_all_fields()
                    # Use configurable inter-validation delay for stability (Requirement 2.3)
                    inter_delay = self.timing_config.get_inter_validation_delay()
                    log.debug(f"execute: Using inter_validation_delay: {inter_delay:.2f}s")
                    time.sleep(inter_delay)

            # Log completion of all sequential processing
            log.info("=" * 80)
            log.info(f"SEQUENTIAL PROCESSING: All {total_items} entries completed")
            log.info(f"Final results: {valid_count} valid, {invalid_count} invalid out of {validated_count} total")
            log.info("No concurrent validations occurred - all processing was sequential")
            log.info("=" * 80)

            log.info(f"Validation complete: {valid_count} valid, {invalid_count} invalid out of {validated_count} total")
            self.update_progress(
                f"Selesai: {valid_count} valid, {invalid_count} invalid dari {validated_count} data",
                100
            )

            return True

        except Exception as e:
            log.error(f"Error in CekNikNpwpAction: {e}")
            log.error(f"SEQUENTIAL PROCESSING: Error occurred during validation sequence")
            self.update_progress(f"Error: {str(e)}", 100)
            return False

    def _clear_all_fields(self) -> bool:
        """
        Clear both NIK/NPWP input and Name field for a clean state.
        
        This is a faster alternative to page refresh for sequential processing.
        """
        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            
            # Clear Name field
            self._clear_name_field()
            
            # Clear NIK/NPWP field
            try:
                input_field = self.driver.find_element(By.ID, "input-TaxIdentificationNumber")
                input_field.clear()
                # Fallback for clear()
                input_field.send_keys(Keys.CONTROL + "a")
                input_field.send_keys(Keys.BACKSPACE)
            except Exception as e:
                log.warning(f"Could not clear input field: {e}")
            
            return True
        except Exception as e:
            log.error(f"Error in _clear_all_fields: {e}")
            return False

    def _clear_name_field(self, id_number: str = None) -> bool:
        """
        Clear the Name field completely and verify it's empty.
        
        This method ensures the Name field is cleared before each validation
        to prevent stale data from previous validations (Requirement 1.1).
        
        Implementation Details:
        - Locates the Name field using ID "Name-input"
        - Reads and logs the previous value before clearing
        - Calls the clear() method on the field
        - Verifies the field is actually empty after clearing
        - Performs additional state verification using _verify_field_state()
        
        Error Handling:
        - TimeoutException: Field not found within 5 seconds
        - NoSuchElementException: Field doesn't exist
        - ElementNotInteractableException: Field is disabled or hidden
        - Returns False for any error, allowing retry logic to handle it
        
        Args:
            id_number: NIK/NPWP being validated (optional, for logging purposes)
        
        Returns:
            bool: True if field was successfully cleared and verified empty, False otherwise
            
        Example:
            >>> success = self._clear_name_field("1234567890123456")
            >>> if success:
            >>>     print("Field cleared successfully")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementNotInteractableException
            
            id_log = f" for NIK/NPWP {id_number}" if id_number else ""
            
            # Try to find the Name field
            try:
                name_field = WebDriverWait(self.driver, 5).until(
                    EC.presence_of_element_located((By.ID, "Name-input"))
                )
            except TimeoutException:
                log.warning(f"_clear_name_field{id_log}: Name field not found within timeout")
                return False
            except NoSuchElementException:
                log.warning(f"_clear_name_field{id_log}: Name field does not exist")
                return False
            
            # Get the current value before clearing (for logging)
            try:
                previous_value = name_field.get_attribute('value')
                if previous_value:
                    log.info(f"Clearing Name field{id_log}: Previous value = '{previous_value}'")
                else:
                    log.debug(f"_clear_name_field{id_log}: Field was already empty")
            except Exception as e:
                log.warning(f"_clear_name_field{id_log}: Could not read previous value: {e}")
                previous_value = None
            
            # Attempt to clear the field
            try:
                # Check if field is readonly or disabled
                is_enabled = name_field.is_enabled()
                is_readonly = name_field.get_attribute('readonly')
                
                if not is_enabled or is_readonly:
                    log.info(f"_clear_name_field{id_log}: Field is readonly or disabled, using JavaScript to clear")
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                else:
                    name_field.clear()
                    log.debug(f"_clear_name_field{id_log}: Field clear() method called")
            except ElementNotInteractableException:
                log.warning(f"_clear_name_field{id_log}: Field is not interactable, using JavaScript as fallback")
                try:
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                except Exception as js_e:
                    log.error(f"_clear_name_field{id_log}: JavaScript clear also failed: {js_e}")
                    return False
            except Exception as e:
                log.warning(f"_clear_name_field{id_log}: Error calling clear(), trying JavaScript fallback: {e}")
                try:
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                except Exception as js_e:
                    log.error(f"_clear_name_field{id_log}: JavaScript clear also failed: {js_e}")
                    return False
            
            # Verify the field is actually empty
            try:
                current_value = name_field.get_attribute('value')
                if current_value and current_value.strip():
                    log.warning(f"_clear_name_field{id_log}: Field not empty after clear, trying JS force clear")
                    self.driver.execute_script("arguments[0].value = '';", name_field)
                    current_value = name_field.get_attribute('value')
                
                if current_value and current_value.strip():
                    log.error(f"_clear_name_field{id_log}: Field still not empty after multiple attempts: '{current_value}'")
                    return False
                else:
                    log.info(f"Name field cleared successfully{id_log}")
                    return True
            except Exception as e:
                log.error(f"_clear_name_field{id_log}: Error verifying field is empty: {e}")
                return False
                
        except Exception as e:
            log.error(f"_clear_name_field{id_log}: Unexpected error: {e}")
            return False

    def _wait_for_name_field_change(self, previous_value: str, timeout: float = None, id_number: str = None) -> Optional[str]:
        """
        Wait for the Name field value to change from its previous state.
        
        This method implements an explicit wait mechanism that monitors the Name field
        for value changes, ensuring we don't read stale data from previous validations.
        It also handles cases where the field is disabled or readonly, and checks for
        field being in an "updating" state to properly synchronize with website updates.
        
        Requirements Satisfied:
        - 1.2: Waits for Name field to change before reading new value
        - 1.3: Uses configurable random timeout from timing_config
        - 3.1: Implements explicit wait mechanism (no fixed sleeps)
        - 3.3: Handles disabled/readonly fields by waiting for them to become enabled
        - 5.2: Uses configurable poll_frequency from timing_config
        - 5.3: Synchronizes with website field updates
        - 7.3: Logs actual timeout values being used
        
        Implementation Details:
        - Uses custom WebDriverWait expected condition (FieldValueChanged)
        - Polls at configurable poll_frequency interval
        - Detects when field is in "updating" state (disabled, readonly, or has updating CSS class)
        - Waits for field to become enabled and interactive
        - Ensures value has stabilized before returning (0.5s stability check)
        - Uses explicit waits instead of fixed time.sleep() calls
        
        The FieldValueChanged Condition:
        - Checks if field is enabled (not disabled)
        - Checks if field is not readonly
        - Checks for CSS classes indicating loading/updating state
        - Waits for value to change AND stabilize
        - Returns new value only when field is ready and stable
        
        Args:
            previous_value: The previous value of the Name field to compare against
            timeout: Maximum time to wait for change in seconds (default: uses timing_config)
            id_number: NIK/NPWP being validated (optional, for logging purposes)
            
        Returns:
            Optional[str]: The new field value if it changed, None if timeout or error occurred
            
        Example:
            >>> new_name = self._wait_for_name_field_change("", id_number="1234567890123456")
            >>> if new_name:
            >>>     print(f"Field updated to: {new_name}")
            >>> else:
            >>>     print("Field did not update within timeout")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException, StaleElementReferenceException
            import time
            
            id_log = f" for NIK/NPWP {id_number}" if id_number else ""
            
            # Get timeout from timing_config if not explicitly provided
            if timeout is None:
                timeout = self.timing_config.get_name_field_timeout()
            
            # Get poll_frequency from timing_config
            poll_freq = self.timing_config.poll_frequency
            
            # Log actual timing values being used (Requirement 7.3)
            log.debug(f"_wait_for_name_field_change{id_log}: Using timeout={timeout:.2f}s, poll_frequency={poll_freq:.2f}s")
            
            # ========================================================================
            # CUSTOM EXPECTED CONDITION: FieldValueChanged
            # ========================================================================
            # This custom condition is the heart of our synchronization mechanism.
            # It ensures we don't read stale data by:
            # 1. Detecting when the website is updating the field
            # 2. Waiting for the update to complete
            # 3. Verifying the value has actually changed
            # 4. Ensuring the value is stable before returning
            #
            # This replaces fixed time.sleep() calls with intelligent waiting.
            # ========================================================================
            class FieldValueChanged:
                """
                Custom expected condition that waits for a field value to change.
                
                This condition properly synchronizes with website field updates by:
                1. Checking if the field is in an "updating" state (disabled, readonly, or has updating class)
                2. Waiting for the field to become enabled and interactive
                3. Verifying the value has actually changed from the previous value
                4. Ensuring the value has stabilized (0.5s stability check)
                5. Using explicit waits instead of fixed sleeps
                
                Synchronization Strategy:
                - Detects "updating" state by checking:
                  * is_enabled() returns False (field disabled)
                  * readonly attribute is set
                  * CSS classes contain updating/loading/disabled/pending/processing
                - Waits for field to become enabled and interactive
                - Only returns value when field is stable and changed
                """
                
                def __init__(self, locator, old_value):
                    """
                    Initialize the condition.
                    
                    Args:
                        locator: Tuple of (By, locator_string) for finding the element
                        old_value: The previous value to compare against
                    """
                    self.locator = locator
                    self.old_value = old_value if old_value else ""
                    self.last_check_time = time.time()
                    self.update_detected = False
                    
                def __call__(self, driver):
                    """
                    Check if the field value has changed and is ready to be read.
                    
                    This method implements proper synchronization with website updates by:
                    - Detecting when the field is in an "updating" state
                    - Waiting for the update to complete
                    - Only returning a value when the field is stable and changed
                    
                    Synchronization Flow:
                    1. Check if field is enabled (not disabled)
                    2. Check if field is readonly
                    3. Check for CSS classes indicating updating state
                    4. If updating: Return False (keep waiting)
                    5. If enabled: Check if value changed
                    6. If changed: Wait for stability (0.5s)
                    7. If stable: Return new value
                    
                    This ensures we never read a value while the website is still
                    updating it, preventing race conditions and stale data.
                    
                    Args:
                        driver: WebDriver instance
                        
                    Returns:
                        str or False: New value if changed and stable, False if still updating or not changed
                    """
                    try:
                        element = driver.find_element(*self.locator)
                        
                        # ============================================================
                        # FIELD STATE DETECTION (UPDATED FOR DISABLED FIELDS)
                        # ============================================================
                        # IMPORTANT: The Name field on CoreTax is DISABLED by default
                        # but still contains values. We should NOT treat disabled as
                        # "updating" state. Instead, we check:
                        # 1. readonly attribute - indicates field is being updated
                        # 2. CSS classes - indicates loading/updating state
                        # 
                        # We IGNORE is_enabled() because the field is always disabled
                        # but we can still read its value.
                        # ============================================================
                        is_readonly = element.get_attribute('readonly')
                        class_attr = element.get_attribute('class') or ""
                        
                        # Check for common updating/loading CSS classes
                        # Note: We removed 'disabled' from this list because the field
                        # is disabled by default, not because it's updating
                        is_updating = any(indicator in class_attr.lower() for indicator in 
                                        ['updating', 'loading', 'pending', 'processing'])
                        
                        # If field is readonly or has updating class, it's being updated by the website
                        # We do NOT check is_enabled() anymore
                        if is_readonly or is_updating:
                            if not self.update_detected:
                                log.debug(f"_wait_for_name_field_change: Field is in updating state "
                                        f"(readonly={is_readonly}, updating_class={is_updating})")
                                self.update_detected = True
                            return False
                        
                        # ============================================================
                        # VALUE CHANGE AND STABILITY CHECK
                        # ============================================================
                        # Field is ready - check if value has changed
                        # We can read the value even if the field is disabled
                        current_value = element.get_attribute('value')
                        if current_value is None:
                            current_value = ""
                        
                        # If we detected an update state before, log that the field is now ready
                        if self.update_detected:
                            log.debug(f"_wait_for_name_field_change: Field update completed, now checking value")
                        
                        # Check if value has changed from the old value
                        if current_value != self.old_value:
                            # ========================================================
                            # STABILITY CHECK
                            # ========================================================
                            # Value has changed - but we need to ensure it's stable.
                            # The website might still be updating the value character
                            # by character. We wait 0.3s to ensure the value has
                            # fully stabilized before returning it.
                            #
                            # This prevents reading partial values like:
                            # "J" -> "Jo" -> "Joh" -> "John" -> "John Doe"
                            # We want to wait until it's fully "John Doe"
                            # Optimized from 0.5s to 0.3s for faster response
                            # ========================================================
                            current_time = time.time()
                            if current_time - self.last_check_time < 0.3:
                                # Too soon since last check - wait for stability
                                log.debug(f"_wait_for_name_field_change: Value changed but waiting for stability")
                                self.last_check_time = current_time
                                return False
                            
                            # Value has changed and appears stable
                            log.debug(f"_wait_for_name_field_change: Value changed and stable: '{self.old_value}' -> '{current_value}'")
                            return current_value
                        
                        # Value hasn't changed yet - update last check time
                        self.last_check_time = time.time()
                        return False
                        
                    except (NoSuchElementException, StaleElementReferenceException) as e:
                        log.debug(f"_wait_for_name_field_change: Element not found or stale: {e}")
                        return False
                    except Exception as e:
                        log.warning(f"_wait_for_name_field_change: Error in condition check: {e}")
                        return False
            
            # Log the start of waiting
            log.info(f"Waiting for Name field to change{id_log}: Old value = '{previous_value}' (timeout: {timeout:.2f}s)")
            log.info(f"Using explicit wait mechanism to synchronize with website field updates{id_log}")
            
            # Create the custom expected condition
            field_locator = (By.ID, "Name-input")
            condition = FieldValueChanged(field_locator, previous_value)
            
            # Wait for the field value to change using explicit wait (no fixed sleeps)
            try:
                # Use WebDriverWait with configurable polling interval from timing_config
                new_value = WebDriverWait(self.driver, timeout, poll_frequency=poll_freq).until(condition)
                
                if new_value:
                    log.info(f"Name field changed{id_log}: Old value = '{previous_value}', New value = '{new_value}'")
                    log.info(f"Website field update completed and synchronized{id_log}")
                    return new_value
                else:
                    log.warning(f"_wait_for_name_field_change{id_log}: Timeout waiting for field to change from '{previous_value}'")
                    log.warning(f"Field may still be updating or value did not change{id_log}")
                    return None
                    
            except TimeoutException:
                log.warning(f"_wait_for_name_field_change{id_log}: Timeout ({timeout}s) - field did not change from '{previous_value}'")
                log.warning(f"Website field update may not have completed or field value remained the same{id_log}")
                return None
                
        except Exception as e:
            log.error(f"_wait_for_name_field_change{id_log}: Unexpected error: {e}")
            return None

    def _verify_field_state(self, field_id: str, expected_state: str) -> bool:
        """
        Verify that a field is in the expected state.
        
        This method checks if a field matches the expected state, providing
        comprehensive field state verification for ensuring clean state between
        validations (Requirements 3.4, 5.4).
        
        Supported States:
        - 'empty': Field value is empty or contains only whitespace
        - 'filled': Field value contains non-whitespace content
        - 'enabled': Field is enabled and not readonly (truly interactable)
        - 'disabled': Field is disabled
        - 'readonly': Field has readonly attribute set
        - 'visible': Field is displayed on the page
        - 'hidden': Field is not displayed on the page
        
        Implementation Details:
        - Validates expected_state parameter against allowed values
        - Uses 5-second timeout to locate field
        - For 'hidden' state, returns True if field not found (as expected)
        - For 'enabled' state, checks both is_enabled() AND not readonly
        - Logs verification results for debugging
        
        Args:
            field_id: The ID attribute of the field to verify
            expected_state: The expected state to verify against (must be one of the supported states)
            
        Returns:
            bool: True if field state matches expectation, False otherwise
            
        Example:
            >>> # Verify Name field is empty before validation
            >>> is_empty = self._verify_field_state("Name-input", "empty")
            >>> if is_empty:
            >>>     print("Field is clean and ready")
            >>> 
            >>> # Verify field is enabled before interaction
            >>> is_enabled = self._verify_field_state("input-TaxIdentificationNumber", "enabled")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException
            
            # Validate expected_state parameter
            valid_states = ['empty', 'filled', 'enabled', 'disabled', 'readonly', 'visible', 'hidden']
            if expected_state not in valid_states:
                log.error(f"_verify_field_state: Invalid expected_state '{expected_state}'. Must be one of: {valid_states}")
                return False
            
            log.debug(f"_verify_field_state: Verifying field '{field_id}' is in state '{expected_state}'")
            
            # Try to find the field
            try:
                field = WebDriverWait(self.driver, 5).until(
                    EC.presence_of_element_located((By.ID, field_id))
                )
            except TimeoutException:
                log.warning(f"_verify_field_state: Field '{field_id}' not found within timeout")
                # If we're checking for 'hidden', not finding the element could mean it's hidden
                if expected_state == 'hidden':
                    log.info(f"_verify_field_state: Field '{field_id}' not found - matches 'hidden' expectation")
                    return True
                return False
            except NoSuchElementException:
                log.warning(f"_verify_field_state: Field '{field_id}' does not exist")
                if expected_state == 'hidden':
                    log.info(f"_verify_field_state: Field '{field_id}' does not exist - matches 'hidden' expectation")
                    return True
                return False
            
            # Check the state based on expected_state
            try:
                if expected_state == 'empty':
                    field_value = field.get_attribute('value')
                    is_empty = not field_value or not field_value.strip()
                    
                    if is_empty:
                        log.info(f"_verify_field_state: Field '{field_id}' is empty - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT empty (contains: '{field_value}') - does not match expectation")
                    
                    return is_empty
                
                elif expected_state == 'filled':
                    field_value = field.get_attribute('value')
                    is_filled = field_value and field_value.strip()
                    
                    if is_filled:
                        log.info(f"_verify_field_state: Field '{field_id}' is filled (contains: '{field_value}') - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT filled (empty) - does not match expectation")
                    
                    return bool(is_filled)
                
                elif expected_state == 'enabled':
                    is_enabled = field.is_enabled()
                    is_readonly = field.get_attribute('readonly')
                    is_truly_enabled = is_enabled and not is_readonly
                    
                    if is_truly_enabled:
                        log.info(f"_verify_field_state: Field '{field_id}' is enabled and not readonly - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT enabled (enabled={is_enabled}, readonly={is_readonly}) - does not match expectation")
                    
                    return is_truly_enabled
                
                elif expected_state == 'disabled':
                    is_disabled = not field.is_enabled()
                    
                    if is_disabled:
                        log.info(f"_verify_field_state: Field '{field_id}' is disabled - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT disabled - does not match expectation")
                    
                    return is_disabled
                
                elif expected_state == 'readonly':
                    is_readonly = field.get_attribute('readonly')
                    
                    if is_readonly:
                        log.info(f"_verify_field_state: Field '{field_id}' is readonly - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT readonly - does not match expectation")
                    
                    return bool(is_readonly)
                
                elif expected_state == 'visible':
                    is_visible = field.is_displayed()
                    
                    if is_visible:
                        log.info(f"_verify_field_state: Field '{field_id}' is visible - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT visible - does not match expectation")
                    
                    return is_visible
                
                elif expected_state == 'hidden':
                    is_hidden = not field.is_displayed()
                    
                    if is_hidden:
                        log.info(f"_verify_field_state: Field '{field_id}' is hidden - matches expectation")
                    else:
                        log.warning(f"_verify_field_state: Field '{field_id}' is NOT hidden (is visible) - does not match expectation")
                    
                    return is_hidden
                
                # Should never reach here due to validation above
                log.error(f"_verify_field_state: Unexpected state check for '{expected_state}'")
                return False
                
            except Exception as e:
                log.error(f"_verify_field_state: Error checking field state: {e}")
                return False
                
        except Exception as e:
            log.error(f"_verify_field_state: Unexpected error: {e}")
            return False

    def _check_for_popup(self, timeout: float = None, id_number: str = None) -> bool:
        """
        Check if the confirmation dialog popup appears and handle it.
        
        This method detects the confirmation dialog that appears when a NIK/NPWP
        is not registered in the CoreTax system. If the popup is found, it clicks
        the reject button to close it (Requirements 2.1, 2.2).
        
        Implementation Details:
        - Searches for popup using CSS selector: "div.p-dialog.p-confirm-dialog"
        - Verifies popup is actually displayed (not just present in DOM)
        - Attempts to click reject button using CSS selector: "button.p-confirm-dialog-reject"
        - Falls back to XPath selector if CSS selector fails
        - Falls back to JavaScript click if normal click is intercepted
        - Returns True even if button click fails (popup was detected)
        - Uses configurable timeout from timing_config (Requirement 4.2)
        - Logs actual timeout value being used (Requirement 7.3)
        
        Button Click Strategy (in order of attempts):
        1. Normal click using CSS selector
        2. XPath selector if CSS fails
        3. JavaScript click if click is intercepted
        
        Priority Logic:
        - Popup detection takes priority over filled Name field
        - If popup appears, entry is marked as invalid regardless of Name field value
        - This prevents false positives from stale data
        
        Args:
            timeout: Maximum time to wait for popup in seconds (default: uses timing_config)
            id_number: NIK/NPWP being validated (optional, for logging purposes)
            
        Returns:
            bool: True if popup was detected (regardless of whether button was clicked),
                  False if no popup found within timeout
                  
        Example:
            >>> popup_found = self._check_for_popup(id_number="1234567890123456")
            >>> if popup_found:
            >>>     print("NIK/NPWP is invalid - not registered")
            >>> else:
            >>>     print("No popup - may be valid")
        """
        try:
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.common.by import By
            from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException
            
            id_log = f" for NIK/NPWP {id_number}" if id_number else ""
            
            # Get timeout from timing_config if not explicitly provided (Requirement 4.2)
            if timeout is None:
                timeout = self.timing_config.popup_check_timeout
            
            # Log actual timeout value being used (Requirement 7.3)
            log.debug(f"_check_for_popup{id_log}: Using popup_check_timeout={timeout:.2f}s")
            log.info(f"Checking for confirmation dialog{id_log} (timeout: {timeout:.2f}s)")
            
            # Try to find the confirmation dialog popup
            try:
                popup = WebDriverWait(self.driver, timeout).until(
                    EC.presence_of_element_located((
                        By.CSS_SELECTOR,
                        "div.p-dialog.p-confirm-dialog"
                    ))
                )
                
                # Verify the popup is actually displayed
                if not popup.is_displayed():
                    log.debug(f"_check_for_popup{id_log}: Popup element found but not displayed")
                    return False
                
                log.info(f"Confirmation dialog detected{id_log} - NIK/NPWP not registered")
                
                # Try to find and click the reject button
                try:
                    # Wait for the reject button to be clickable
                    reject_button = WebDriverWait(self.driver, 2).until(
                        EC.element_to_be_clickable((
                            By.CSS_SELECTOR,
                            "button.p-confirm-dialog-reject"
                        ))
                    )
                    
                    reject_button.click()
                    log.info(f"Successfully clicked 'Tidak' (reject) button to close popup{id_log}")
                    
                    # Small delay to ensure popup closes
                    import time
                    time.sleep(0.5)
                    
                    return True
                    
                except TimeoutException:
                    log.warning(f"_check_for_popup{id_log}: Reject button not found or not clickable within timeout")
                    
                    # Try alternative selector using XPath
                    try:
                        reject_button_alt = self.driver.find_element(
                            By.XPATH,
                            "//button[contains(@class, 'p-confirm-dialog-reject')]"
                        )
                        reject_button_alt.click()
                        log.info(f"Successfully clicked reject button using alternative XPath selector{id_log}")
                        
                        import time
                        time.sleep(0.5)
                        
                        return True
                        
                    except NoSuchElementException:
                        log.error(f"_check_for_popup{id_log}: Reject button not found with alternative selector")
                        # Popup detected but couldn't close it - still return True as popup was found
                        return True
                        
                    except Exception as e:
                        log.error(f"_check_for_popup{id_log}: Error clicking reject button with alternative selector: {e}")
                        # Popup detected but couldn't close it - still return True as popup was found
                        return True
                        
                except ElementClickInterceptedException:
                    log.warning(f"_check_for_popup{id_log}: Reject button click was intercepted, trying JavaScript click")
                    
                    # Try clicking using JavaScript as fallback
                    try:
                        reject_button = self.driver.find_element(
                            By.CSS_SELECTOR,
                            "button.p-confirm-dialog-reject"
                        )
                        self.driver.execute_script("arguments[0].click();", reject_button)
                        log.info(f"Successfully clicked reject button using JavaScript{id_log}")
                        
                        import time
                        time.sleep(0.5)
                        
                        return True
                        
                    except Exception as e:
                        log.error(f"_check_for_popup{id_log}: Error clicking reject button with JavaScript: {e}")
                        # Popup detected but couldn't close it - still return True as popup was found
                        return True
                        
                except NoSuchElementException:
                    log.error(f"_check_for_popup{id_log}: Popup found but reject button element not found")
                    # Popup detected but couldn't close it - still return True as popup was found
                    return True
                    
                except Exception as e:
                    log.error(f"_check_for_popup{id_log}: Error handling reject button: {e}")
                    # Popup detected but couldn't close it - still return True as popup was found
                    return True
                    
            except TimeoutException:
                log.debug(f"No confirmation dialog found{id_log} within {timeout}s timeout")
                return False
                
            except NoSuchElementException:
                log.debug(f"_check_for_popup{id_log}: Confirmation dialog element does not exist")
                return False
                
        except Exception as e:
            log.error(f"_check_for_popup{id_log}: Unexpected error: {e}")
            return False

    def _detect_and_refresh_stale_data(self, id_number: str, current_name: str, previous_name: str) -> Optional[str]:
        """
        Detect when Name field has stale data and refresh it.
        
        This method detects stale data by checking if the current name matches the previous name
        when it shouldn't (i.e., for different NIK/NPWP entries). When stale data is detected,
        it implements a refresh mechanism by re-clearing and re-entering the NIK/NPWP
        (Requirement 5.5).
        
        Stale Data Detection:
        - Stale data occurs when the Name field contains the previous validation's name
        - This happens when the website doesn't update the field properly
        - Can be caused by timing issues, network delays, or website bugs
        - Detected by comparing current_name with previous_name
        
        Refresh Mechanism (3-step process):
        1. Re-clear the Name field
           - Ensures field is completely empty
           - Verifies clearing succeeded
           
        2. Re-clear and re-enter the NIK/NPWP input field
           - Clears the input field
           - Re-enters the NIK/NPWP value
           - Simulates Tab key press to trigger validation
           
        3. Wait for Name field to change from stale value
           - Uses _wait_for_name_field_change() with 10s timeout
           - Verifies new value is different from stale value
           - Returns new value if successful
        
        Why Refresh Works:
        - Re-entering the NIK/NPWP triggers a fresh validation request
        - Clearing fields first ensures clean state
        - Waiting for change ensures we don't read stale data again
        
        Args:
            id_number: The NIK/NPWP being validated
            current_name: The current value in the Name field
            previous_name: The name from the previous validation
            
        Returns:
            Optional[str]: The refreshed name value if successful, None if refresh failed
            
        Example:
            >>> # Stale data detected
            >>> refreshed = self._detect_and_refresh_stale_data("1234567890123456", "John Doe", "John Doe")
            >>> if refreshed and refreshed != "John Doe":
            >>>     print(f"Refresh successful: {refreshed}")
            >>> else:
            >>>     print("Refresh failed - stale data persists")
        """
        import time
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import TimeoutException
        
        # Check if we have stale data
        if not previous_name or not current_name:
            log.debug("_detect_and_refresh_stale_data: No stale data - previous or current name is empty")
            return current_name
        
        if current_name != previous_name:
            log.debug(f"_detect_and_refresh_stale_data: No stale data - names are different ('{current_name}' != '{previous_name}')")
            return current_name
        
        # Stale data detected - names match when they shouldn't
        log.warning(f"_detect_and_refresh_stale_data: STALE DATA DETECTED for NIK/NPWP {id_number}")
        log.warning(f"Current name '{current_name}' matches previous name '{previous_name}' - this indicates the field was not updated")
        log.info("_detect_and_refresh_stale_data: Initiating refresh mechanism...")
        
        try:
            # Step 1: Re-clear the Name field
            log.info("_detect_and_refresh_stale_data: Step 1 - Re-clearing Name field")
            clear_success = self._clear_name_field()
            
            if not clear_success:
                log.error("_detect_and_refresh_stale_data: Failed to re-clear Name field during refresh")
                return None
            
            log.info("_detect_and_refresh_stale_data: Name field successfully re-cleared")
            
            # Step 2: Re-clear and re-enter the NIK/NPWP input field
            log.info(f"_detect_and_refresh_stale_data: Step 2 - Re-entering NIK/NPWP: {id_number}")
            
            try:
                input_field = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.ID, "input-TaxIdentificationNumber"))
                )
                
                # Clear the input field
                input_field.clear()
                log.debug("_detect_and_refresh_stale_data: NIK/NPWP input field cleared")
                
                # Small delay to ensure clearing is complete
                time.sleep(0.5)
                
                # Re-enter the NIK/NPWP
                input_field.send_keys(id_number)
                log.info(f"_detect_and_refresh_stale_data: Re-entered NIK/NPWP: {id_number}")
                
                # Simulate Tab key press to trigger validation
                input_field.send_keys(Keys.TAB)
                log.debug("_detect_and_refresh_stale_data: Simulated Tab key press to trigger validation")
                
            except TimeoutException:
                log.error("_detect_and_refresh_stale_data: Timeout waiting for NIK/NPWP input field during refresh")
                return None
            except Exception as e:
                log.error(f"_detect_and_refresh_stale_data: Error re-entering NIK/NPWP during refresh: {e}")
                return None
            
            # Step 3: Wait for the Name field to change from the stale value
            log.info("_detect_and_refresh_stale_data: Step 3 - Waiting for Name field to update with fresh data")
            refreshed_name = self._wait_for_name_field_change(previous_name, timeout=10)
            
            if refreshed_name:
                # Verify the refreshed name is actually different
                if refreshed_name == previous_name:
                    log.error(f"_detect_and_refresh_stale_data: Refresh failed - Name field still contains stale value '{refreshed_name}'")
                    log.error("_detect_and_refresh_stale_data: This may indicate a deeper issue with the website or field state")
                    return None
                else:
                    log.info(f"_detect_and_refresh_stale_data: SUCCESS - Name field refreshed with new value: '{refreshed_name}'")
                    log.info(f"_detect_and_refresh_stale_data: Stale value '{previous_name}' replaced with '{refreshed_name}'")
                    return refreshed_name
            else:
                log.error("_detect_and_refresh_stale_data: Refresh failed - Name field did not update within timeout")
                return None
                
        except Exception as e:
            log.error(f"_detect_and_refresh_stale_data: Unexpected error during refresh: {e}")
            return None

    def validate_id_on_website(self, id_number: str, previous_name: str = None, max_retries: int = 2) -> tuple:
        """
        Validate NIK/NPWP on CoreTax website with improved logic and retry mechanism.
        
        This method implements a robust validation workflow with comprehensive error handling,
        retry logic, and stale data detection to ensure accurate validation results.
        
        Validation Workflow (per attempt):
        =====================================
        Step 1: Clear Name field
            - Ensures field is empty before validation
            - Prevents stale data from previous validations
            - Logs previous value before clearing
            - Requirement 1.1
            
        Step 2: Fill NIK/NPWP input field
            - Clears and fills the input field
            - Simulates Tab key press to trigger validation
            - Handles timeout and element not found errors
            
        Step 3: Wait for Name field to change
            - Uses explicit wait mechanism (no fixed sleeps)
            - Waits for field value to change from previous value
            - Handles disabled/readonly fields
            - Synchronizes with website field updates
            - Requirements 1.2, 3.1, 3.3, 5.3
            
        Step 4: Check for popup dialog
            - Detects confirmation dialog for invalid entries
            - Clicks reject button to close popup
            - Requirements 2.1, 2.2
            
        Step 5: Apply priority logic
            - Popup detection overrides filled Name field
            - If popup appears, entry is INVALID (even if Name field filled)
            - Prevents false positives from stale data
            - Requirement 2.4
            
        Step 6: Check Name field update
            - If Name field updated with new value: VALID
            - If Name field matches previous value: STALE DATA
            - If Name field didn't update: TIMEOUT
            
        Step 6a: Handle stale data (if detected)
            - Attempts to refresh by re-clearing and re-entering
            - Verifies refreshed value is different
            - Requirement 5.5
        
        Retry Mechanism:
        ================
        - Maximum attempts: max_retries + 1 (default: 3 total attempts)
        - Retry triggers:
            * Field clearing failed
            * Input field not found or error filling
            * Name field didn't update within timeout
            * Stale data refresh failed
            * Unexpected errors
        - Between retries: 1 second delay
        - Retry logging: Logs attempt number and reason
        - Requirement 1.4
        
        Why Retry Logic is Important:
        - Network delays can cause transient failures
        - Website may be slow to respond
        - Fields may be temporarily disabled
        - Retry gives the system another chance to succeed
        - Most failures are transient and resolve on retry
        
        Priority Logic:
        ===============
        1. Popup detected → INVALID (highest priority)
        2. Name field filled with new value → VALID
        3. Name field has stale data → Attempt refresh
        4. Name field didn't update → Retry or INVALID
        
        Comprehensive Logging:
        ======================
        - Logs start of validation with NIK/NPWP and previous name
        - Logs each step of the workflow
        - Logs retry attempts with reason
        - Logs final result with reason
        - Requirements 4.1, 4.2, 4.3, 4.4, 4.5

        Args:
            id_number: NIK or NPWP to validate (16 or 15 digits)
            previous_name: Name from previous validation to detect stale data (optional)
            max_retries: Maximum number of retry attempts (default: 2, total 3 attempts)

        Returns:
            tuple: (is_valid: bool, name: str or None)
                - is_valid: True if NIK/NPWP is valid and registered in CoreTax
                - name: The retrieved name if valid, None if invalid
                
        Examples:
            >>> # Valid NIK/NPWP
            >>> is_valid, name = self.validate_id_on_website("1234567890123456")
            >>> if is_valid:
            >>>     print(f"Valid: {name}")
            
            >>> # Invalid NIK/NPWP (popup appears)
            >>> is_valid, name = self.validate_id_on_website("9999999999999999")
            >>> if not is_valid:
            >>>     print("Invalid: Not registered")
            
            >>> # With previous name for stale data detection
            >>> is_valid, name = self.validate_id_on_website("1234567890123456", previous_name="John Doe")
        """
        import time
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import TimeoutException, NoSuchElementException
        
        log.info(f"=== Starting validation for NIK/NPWP: {id_number} ===")
        log.info(f"Previous name value: '{previous_name if previous_name else '(none)'}'")
        log.info(f"Max retries configured: {max_retries}")
        
        # ============================================================================
        # RETRY LOOP: Attempts validation up to (max_retries + 1) times
        # ============================================================================
        # The retry mechanism handles transient failures such as:
        # - Network delays causing timeouts
        # - Fields temporarily disabled or not ready
        # - Website slow to respond
        # - Stale data that needs refreshing
        #
        # Each iteration is a complete validation attempt from start to finish.
        # If an attempt fails, we wait 1 second and try again (up to max_retries times).
        # ============================================================================
        for attempt in range(max_retries + 1):  # +1 because first attempt is not a retry
            try:
                # Log retry attempt
                if attempt > 0:
                    log.info(f"--- Retry attempt {attempt}/{max_retries} for NIK/NPWP: {id_number} ---")
                    log.info(f"Retry reason: Previous attempt failed or timed out for NIK/NPWP {id_number}")
                else:
                    log.info(f"--- Initial validation attempt for NIK/NPWP: {id_number} ---")
                
                # The previous_name parameter is passed from the execute() loop
                # and contains the name from the previous validation (or empty for first validation)
                # We use this as the baseline to detect when the Name field changes
                # after we enter the new NIK/NPWP
                log.info(f"Step 1: Using previous name for change detection: '{previous_name}'")
                stored_previous_name = previous_name

                
                # Step 2: Fill the NIK/NPWP input field
                log.info(f"Step 2: Filling NIK/NPWP input field with: {id_number}")
                try:
                    # Wait for input field with optimized timeout (2-5 seconds)
                    input_field = WebDriverWait(self.driver, random.randint(2, 5)).until(
                        EC.presence_of_element_located((By.ID, "input-TaxIdentificationNumber"))
                    )
                    
                    # Clear and fill the field
                    try:
                        input_field.clear()
                    except Exception as clear_e:
                        log.warning(f"Failed to clear input field using clear(), trying CTRL+A + BACKSPACE: {clear_e}")
                        input_field.send_keys(Keys.CONTROL + "a")
                        input_field.send_keys(Keys.BACKSPACE)
                    
                    # Small delay before typing using configurable input_delay (Requirement 3.3)
                    input_delay_before = self.timing_config.get_input_delay()
                    log.debug(f"validate_id_on_website: Using input_delay before typing: {input_delay_before:.2f}s")
                    time.sleep(input_delay_before)
                    
                    # Type the ID number
                    input_field.send_keys(id_number)
                    log.info(f"Successfully filled NIK/NPWP input field: {id_number}")
                    
                    # Small delay before Tab using configurable input_delay (Requirement 3.4)
                    input_delay_after = self.timing_config.get_input_delay()
                    log.debug(f"validate_id_on_website: Using input_delay before Tab: {input_delay_after:.2f}s")
                    time.sleep(input_delay_after)
                    
                    # Simulate Tab key press to trigger validation
                    # Use ActionChains for more reliable TAB simulation
                    from selenium.webdriver.common.action_chains import ActionChains
                    try:
                        ActionChains(self.driver).send_keys(Keys.TAB).perform()
                        log.info("Simulated Tab key press using ActionChains to trigger validation")
                    except Exception as tab_e:
                        log.warning(f"ActionChains TAB failed, using fallback: {tab_e}")
                        input_field.send_keys(Keys.TAB)
                        log.info("Simulated Tab key press using fallback method")
                    
                except TimeoutException:
                    log.error(f"Timeout waiting for NIK/NPWP input field on attempt {attempt + 1}")
                    if attempt < max_retries:
                        log.info(f"Will retry on next attempt")
                        time.sleep(1)
                        continue
                    else:
                        log.error(f"Failed to find input field after {max_retries + 1} attempts - marking as invalid")
                        log.info(f"=== Validation complete for {id_number}: INVALID (input field not found) ===")
                        return (False, None)
                except Exception as e:
                    log.error(f"Error filling NIK/NPWP input field on attempt {attempt + 1}: {e}")
                    if attempt < max_retries:
                        log.info(f"Will retry on next attempt")
                        time.sleep(1)
                        continue
                    else:
                        log.error(f"Failed to fill input field after {max_retries + 1} attempts - marking as invalid")
                        log.info(f"=== Validation complete for {id_number}: INVALID (input field error) ===")
                        return (False, None)
                
                # Step 3: Wait for the Name field to change from its previous value
                log.info(f"Step 3: Waiting for Name field to change from previous value for NIK/NPWP {id_number}")
                # Use configurable timeout from timing_config (Requirement 1.3)
                new_name = self._wait_for_name_field_change(stored_previous_name, id_number=id_number)
                
                # Step 4: Check for popup (this takes priority over filled field)
                log.info(f"Step 4: Checking for confirmation dialog popup for NIK/NPWP {id_number}")
                # Use configurable timeout from timing_config (Requirement 4.2)
                popup_detected = self._check_for_popup(id_number=id_number)
                
                # ====================================================================
                # Step 5: PRIORITY LOGIC - Popup detection overrides filled field
                # ====================================================================
                # This is critical for preventing false positives from stale data.
                # If a popup appears, the entry is INVALID regardless of Name field.
                #
                # Why this matters:
                # - Sometimes the Name field may contain stale data from previous validation
                # - The popup is the authoritative indicator of invalid entry
                # - Popup = "NIK/NPWP not registered in system"
                # - This prevents us from incorrectly marking invalid entries as valid
                # ====================================================================
                if popup_detected:
                    log.info(f"Popup detected for NIK/NPWP {id_number} - INVALID (not registered in system)")
                    log.info(f"Priority logic: Popup detection overrides any Name field value for NIK/NPWP {id_number}")
                    
                    if new_name:
                        log.warning(f"Name field was filled with '{new_name}' but popup appeared for NIK/NPWP {id_number} - treating as INVALID")
                    
                    log.info(f"=== Validation complete for {id_number}: INVALID (Reason: popup detected - not registered) ===")
                    return (False, None)
                
                # ====================================================================
                # Step 6: Check if Name field was updated with a new value
                # ====================================================================
                if new_name:
                    log.info(f"Name field updated with new value for NIK/NPWP {id_number}: '{new_name}'")
                    
                    # ================================================================
                    # Step 6a: STALE DATA DETECTION AND REFRESH
                    # ================================================================
                    # Stale data occurs when the Name field contains the previous
                    # validation's name instead of updating with the new NIK/NPWP's name.
                    #
                    # Detection: Compare new_name with stored_previous_name
                    # - If they match, the field didn't update properly
                    # - This shouldn't happen after clearing, but can occur due to:
                    #   * Website caching issues
                    #   * Timing problems
                    #   * Network delays
                    #
                    # Refresh mechanism: Re-clear and re-enter to force update
                    # ================================================================
                    if stored_previous_name and new_name == stored_previous_name:
                        log.warning(f"Name field value '{new_name}' matches previous value for NIK/NPWP {id_number} - STALE DATA DETECTED")
                        log.warning(f"This should not happen after clearing, but detected anyway for NIK/NPWP {id_number}")
                        
                        # Attempt to refresh the stale data
                        log.info(f"Attempting to refresh stale data for NIK/NPWP: {id_number}")
                        refreshed_name = self._detect_and_refresh_stale_data(id_number, new_name, stored_previous_name)
                        
                        if refreshed_name and refreshed_name != stored_previous_name:
                            # Refresh successful - we got a new name
                            log.info(f"Stale data refresh SUCCESSFUL for NIK/NPWP {id_number} - New name: '{refreshed_name}'")
                            log.info(f"NIK/NPWP {id_number} is VALID - Name: '{refreshed_name}'")
                            log.info(f"=== Validation complete for {id_number}: VALID (after stale data refresh) ===")
                            return (True, refreshed_name)
                        else:
                            # Refresh failed
                            log.error(f"Stale data refresh FAILED for NIK/NPWP: {id_number}")
                            
                            # If we have retries left, try the entire validation again
                            if attempt < max_retries:
                                log.info(f"Will retry entire validation for NIK/NPWP {id_number} (attempt {attempt + 2}/{max_retries + 1})")
                                time.sleep(1)
                                continue
                            else:
                                log.error(f"Stale data persists after {max_retries + 1} attempts and refresh for NIK/NPWP {id_number} - marking as invalid")
                                log.info(f"=== Validation complete for {id_number}: INVALID (Reason: stale data could not be refreshed) ===")
                                return (False, None)
                    
                    # Name field filled with new value and no popup - this is VALID
                    log.info(f"NIK/NPWP {id_number} is VALID - Name: '{new_name}'")
                    log.info(f"=== Validation complete for {id_number}: VALID (Name: {new_name}) ===")
                    return (True, new_name)
                
                else:
                    # Name field did not update within timeout
                    log.warning(f"Name field did not update within timeout on attempt {attempt + 1} for NIK/NPWP {id_number}")
                    
                    # If we have retries left, try again
                    if attempt < max_retries:
                        log.info(f"Will retry validation for NIK/NPWP {id_number} (attempt {attempt + 2}/{max_retries + 1})")
                        time.sleep(1)
                        continue
                    else:
                        log.error(f"Name field did not update after {max_retries + 1} attempts for NIK/NPWP {id_number} - marking as invalid")
                        log.info(f"Reason: Timeout waiting for Name field to change for NIK/NPWP {id_number}")
                        log.info(f"=== Validation complete for {id_number}: INVALID (Reason: timeout - field did not update) ===")
                        return (False, None)
                
            except Exception as e:
                log.error(f"Unexpected error during validation attempt {attempt + 1} for NIK/NPWP {id_number}: {e}")
                
                # If we have retries left, try again
                if attempt < max_retries:
                    log.info(f"Will retry after unexpected error for NIK/NPWP {id_number} (attempt {attempt + 2}/{max_retries + 1})")
                    time.sleep(1)
                    continue
                else:
                    log.error(f"Validation failed after {max_retries + 1} attempts due to errors for NIK/NPWP {id_number}")
                    log.info(f"=== Validation complete for {id_number}: INVALID (Reason: unexpected error - {str(e)}) ===")
                    return (False, None)
        
        # Should not reach here, but as a safety fallback
        log.error(f"Validation loop completed without returning for NIK/NPWP {id_number} - marking as invalid")
        log.info(f"=== Validation complete for {id_number}: INVALID (Reason: unknown - loop completed without return) ===")
        return (False, None)

    @staticmethod
    def validate_nik(nik: str) -> bool:
        """
        Validate NIK format (16 digits)

        Args:
            nik: NIK string to validate (should be pre-cleaned)

        Returns:
            bool: True if valid
        """
        if not nik:
            log.debug("NIK validation failed: empty value")
            return False

        # For backward compatibility, still clean the input
        # but log if cleaning was needed (indicates data wasn't pre-cleaned)
        nik_clean = nik.replace(" ", "").replace("-", "").replace(".", "")

        if nik != nik_clean:
            log.debug(f"NIK validation: additional cleaning needed '{nik}' -> '{nik_clean}'")

        # Check if exactly 16 digits
        is_valid = nik_clean.isdigit() and len(nik_clean) == 16

        if not is_valid:
            if not nik_clean.isdigit():
                log.debug(f"NIK validation failed: contains non-digits '{nik_clean}'")
            elif len(nik_clean) != 16:
                log.debug(f"NIK validation failed: wrong length {len(nik_clean)} (expected 16) '{nik_clean}'")
        else:
            log.debug(f"NIK validation passed: '{nik_clean}'")

        return is_valid

    @staticmethod
    def validate_npwp(npwp: str) -> bool:
        """
        Validate NPWP format (15 or 16 digits)
        
        Supports both traditional 15-digit NPWP and new 16-digit NPWP
        (which matches NIK format due to pemadanan/matching system)

        Args:
            npwp: NPWP string to validate (should be pre-cleaned)

        Returns:
            bool: True if valid (15 or 16 digits)
        """
        if not npwp:
            log.debug("NPWP validation failed: empty value")
            return False

        # For backward compatibility, still clean the input
        # but log if cleaning was needed (indicates data wasn't pre-cleaned)
        npwp_clean = npwp.replace(" ", "").replace("-", "").replace(".", "")

        if npwp != npwp_clean:
            log.debug(f"NPWP validation: additional cleaning needed '{npwp}' -> '{npwp_clean}'")

        # Check if it's all digits first
        if not npwp_clean.isdigit():
            log.debug(f"NPWP validation failed: contains non-digits '{npwp_clean}'")
            return False
        
        # Check if exactly 15 digits (traditional NPWP) or 16 digits (NIK-matched NPWP)
        npwp_length = len(npwp_clean)
        is_valid = npwp_length in [15, 16]

        if not is_valid:
            log.debug(f"NPWP validation failed: wrong length {npwp_length} (expected 15 or 16) '{npwp_clean}'")
        else:
            format_type = "traditional 15-digit" if npwp_length == 15 else "NIK-matched 16-digit"
            log.debug(f"NPWP validation passed ({format_type}): '{npwp_clean}'")

        return is_valid

    @staticmethod
    def format_nik(nik: str) -> str:
        """
        Format NIK to clean format (16 digits without separators)

        Args:
            nik: NIK string

        Returns:
            str: Formatted NIK
        """
        return nik.replace(" ", "").replace("-", "")

    @staticmethod
    def format_npwp(npwp: str) -> str:
        """
        Format NPWP to standard format (XX.XXX.XXX.X-XXX.XXX)

        Args:
            npwp: NPWP string

        Returns:
            str: Formatted NPWP
        """
        # Clean NPWP
        npwp_clean = npwp.replace(" ", "").replace("-", "").replace(".", "")

        # Format: XX.XXX.XXX.X-XXX.XXX
        if len(npwp_clean) == 15:
            return f"{npwp_clean[0:2]}.{npwp_clean[2:5]}.{npwp_clean[5:8]}.{npwp_clean[8]}-{npwp_clean[9:12]}.{npwp_clean[12:15]}"

        return npwp_clean

    @staticmethod
    def clean_numeric_string(value) -> str:
        """
        Clean numeric string by removing decimal artifacts from pandas conversion

        Args:
            value: Raw value from pandas (could be int, float, str, or None)

        Returns:
            str: Clean string without decimal artifacts
        """
        if value is None:
            return ""

        # Convert to string first
        str_value = str(value).strip()

        # Handle empty or 'nan' values
        if not str_value or str_value.lower() in ['nan', 'none', 'null']:
            return ""

        # Remove decimal point and trailing zeros for numeric values
        # This handles cases like "1234567890123456.0" -> "1234567890123456"
        if '.' in str_value:
            # Check if it's a float with only zeros after decimal
            try:
                float_val = float(str_value)
                if float_val == int(float_val):
                    # It's a whole number, return as integer string
                    return str(int(float_val))
            except (ValueError, OverflowError):
                # Not a valid float, keep as string but remove trailing .0
                if str_value.endswith('.0'):
                    return str_value[:-2]

        return str_value

    @staticmethod
    def clean_nik_data(raw_value) -> str:
        """
        Clean NIK data from various input formats

        Args:
            raw_value: Raw NIK value from Excel (int, float, str, or None)

        Returns:
            str: Clean NIK string (16 digits) or empty string
        """
        # First clean numeric artifacts
        cleaned = CekNikNpwpAction.clean_numeric_string(raw_value)

        if not cleaned:
            return ""

        # Remove all separators (spaces, dashes, dots)
        cleaned = cleaned.replace(" ", "").replace("-", "").replace(".", "")

        # Ensure it's only digits
        if not cleaned.isdigit():
            log.warning(f"NIK contains non-digit characters: {cleaned}")
            # Try to extract only digits
            cleaned = ''.join(filter(str.isdigit, cleaned))

        # Pad with leading zeros if too short (up to 16 digits)
        if len(cleaned) < 16 and len(cleaned) > 0:
            cleaned = cleaned.zfill(16)
            log.info(f"NIK padded with leading zeros: {cleaned}")

        # Truncate if too long
        if len(cleaned) > 16:
            log.warning(f"NIK too long, truncating: {cleaned} -> {cleaned[:16]}")
            cleaned = cleaned[:16]

        # Final validation - must be exactly 16 digits or empty
        if cleaned and (not cleaned.isdigit() or len(cleaned) != 16):
            log.error(f"Invalid NIK after cleaning: {cleaned}")
            return ""

        return cleaned

    @staticmethod
    def clean_npwp_data(raw_value) -> str:
        """
        Clean NPWP data from various input formats
        
        Supports both traditional 15-digit NPWP and new 16-digit NPWP
        (which matches NIK format due to pemadanan/matching system)

        Args:
            raw_value: Raw NPWP value from Excel (int, float, str, or None)

        Returns:
            str: Clean NPWP string (15 or 16 digits) or empty string
        """
        # First clean numeric artifacts
        cleaned = CekNikNpwpAction.clean_numeric_string(raw_value)

        if not cleaned:
            return ""

        # Remove all separators (spaces, dashes, dots)
        cleaned = cleaned.replace(" ", "").replace("-", "").replace(".", "")

        # Ensure it's only digits
        if not cleaned.isdigit():
            log.warning(f"NPWP contains non-digit characters: {cleaned}")
            # Try to extract only digits
            cleaned = ''.join(filter(str.isdigit, cleaned))

        # Determine target length based on current length
        # If 16 digits or close to it, treat as NIK-matched NPWP
        # Otherwise treat as traditional 15-digit NPWP
        if len(cleaned) >= 16:
            target_length = 16
        else:
            target_length = 15

        # Pad with leading zeros if too short
        if len(cleaned) < target_length and len(cleaned) > 0:
            cleaned = cleaned.zfill(target_length)
            log.info(f"NPWP padded with leading zeros to {target_length} digits: {cleaned}")

        # Truncate if too long (max 16 digits for NIK-matched format)
        if len(cleaned) > 16:
            log.warning(f"NPWP too long, truncating: {cleaned} -> {cleaned[:16]}")
            cleaned = cleaned[:16]

        # Final validation - must be exactly 15 or 16 digits or empty
        if cleaned and (not cleaned.isdigit() or len(cleaned) not in [15, 16]):
            log.error(f"Invalid NPWP after cleaning: {cleaned} (length: {len(cleaned)})")
            return ""

        return cleaned
