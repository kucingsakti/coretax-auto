"""Validation timing configuration helper"""

import random
from typing import Any, Optional

from src.utils.logger import log


class ValidationTimingConfig:
    """Helper class for validation timing configuration
    
    Manages timing and timeout settings for NIK/NPWP validation process.
    Supports random values within configured ranges and validates configuration values.
    """
    
    # Default values for all timing settings
    DEFAULTS = {
        'name_field_timeout_min': 5.0,
        'name_field_timeout_max': 10.0,
        'inter_validation_delay_min': 0.3,
        'inter_validation_delay_max': 1.0,
        'input_delay_min': 2.0,
        'input_delay_max': 3.0,
        'popup_check_timeout': 3.0,
        'poll_frequency': 0.3
    }
    
    def __init__(self, config: Optional[Any] = None):
        """Initialize with config manager
        
        Args:
            config: Config manager instance. If None, uses default config.
        """
        self._settings = {}
        self.config = config
        self._load_settings()
    
    def _load_settings(self):
        """Load and validate settings from config"""
        for key, default in self.DEFAULTS.items():
            if self.config is not None:
                # Try to get value from config using dot notation
                config_key = f"validation.{key}"
                value = self.config.get(config_key)
            else:
                value = None
            
            # Validate and store the value
            self._settings[key] = self._validate_value(value, default, key)
    
    def _validate_value(self, value: Any, default: float, key: str) -> float:
        """Validate a config value, return default if invalid
        
        Args:
            value: The value to validate
            default: Default value to use if validation fails
            key: Configuration key name for logging
            
        Returns:
            Validated float value or default
        """
        # If value is None, use default silently
        if value is None:
            return default
        
        # Check if value is numeric
        try:
            float_value = float(value)
        except (TypeError, ValueError):
            log.warning(
                f"Invalid non-numeric value for '{key}': {value}. "
                f"Using default: {default}"
            )
            return default
        
        # Check if value is negative
        if float_value < 0:
            log.warning(
                f"Negative value for '{key}': {float_value}. "
                f"Using default: {default}"
            )
            return default
        
        return float_value
    
    def get_random_timeout(self, min_key: str, max_key: str) -> float:
        """Generate random timeout between min and max values
        
        Args:
            min_key: Key for minimum value in settings
            max_key: Key for maximum value in settings
            
        Returns:
            Random float between min and max, or min if min > max
        """
        min_val = self._settings.get(min_key, self.DEFAULTS.get(min_key, 0))
        max_val = self._settings.get(max_key, self.DEFAULTS.get(max_key, 0))
        
        # Handle min > max scenario: use min value
        if min_val > max_val:
            log.debug(
                f"Min value ({min_val}) > max value ({max_val}) for "
                f"{min_key}/{max_key}. Using min value."
            )
            return min_val
        
        return random.uniform(min_val, max_val)
    
    def get_name_field_timeout(self) -> float:
        """Get random timeout for name field change detection
        
        Returns:
            Random timeout between name_field_timeout_min and name_field_timeout_max
        """
        return self.get_random_timeout(
            'name_field_timeout_min',
            'name_field_timeout_max'
        )
    
    def get_inter_validation_delay(self) -> float:
        """Get random delay between validations
        
        Returns:
            Random delay between inter_validation_delay_min and inter_validation_delay_max
        """
        return self.get_random_timeout(
            'inter_validation_delay_min',
            'inter_validation_delay_max'
        )
    
    def get_input_delay(self) -> float:
        """Get random delay for input operations
        
        Returns:
            Random delay between input_delay_min and input_delay_max
        """
        return self.get_random_timeout(
            'input_delay_min',
            'input_delay_max'
        )
    
    @property
    def popup_check_timeout(self) -> float:
        """Get popup check timeout (fixed, not random)
        
        Returns:
            Configured popup_check_timeout value
        """
        return self._settings.get(
            'popup_check_timeout',
            self.DEFAULTS['popup_check_timeout']
        )
    
    @property
    def poll_frequency(self) -> float:
        """Get polling frequency (fixed, not random)
        
        Returns:
            Configured poll_frequency value
        """
        return self._settings.get(
            'poll_frequency',
            self.DEFAULTS['poll_frequency']
        )
