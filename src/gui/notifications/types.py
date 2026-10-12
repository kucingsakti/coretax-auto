"""
Notification system types and styles.

This module defines the core types used throughout the notification system:
- NotificationType: Enum for notification categories (success, error, warning, info)
- ButtonConfig: Configuration for modal alert buttons
- NotificationStyle: Visual styling for each notification type
- NOTIFICATION_STYLES: Mapping of notification types to their styles
"""

from enum import Enum
from dataclasses import dataclass
from typing import Dict


class NotificationType(Enum):
    """Enum representing the type/category of a notification."""
    SUCCESS = "success"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class ButtonConfig:
    """Configuration for a button in a modal alert.
    
    Attributes:
        text: Display text for the button
        value: Value returned when button is clicked
        style: Visual style - 'primary', 'secondary', or 'danger'
    """
    text: str
    value: str
    style: str = "primary"


@dataclass
class NotificationStyle:
    """Visual styling configuration for a notification type.
    
    Attributes:
        bg_color: Background color (hex)
        fg_color: Foreground/text color (hex)
        icon: Unicode icon character
        border_color: Border color (hex)
    """
    bg_color: str
    fg_color: str
    icon: str
    border_color: str


# Notification styles mapping for all 4 types
# Requirements 3.1: Success - green color scheme and checkmark icon
# Requirements 3.2: Error - red color scheme and X icon
# Requirements 3.3: Warning - orange/yellow color scheme and exclamation icon
# Requirements 3.4: Info - blue color scheme and info icon
NOTIFICATION_STYLES: Dict[NotificationType, NotificationStyle] = {
    NotificationType.SUCCESS: NotificationStyle(
        bg_color="#1B5E20",      # Dark green background
        fg_color="#E8F5E9",      # Light green text
        icon="✓",               # Checkmark icon
        border_color="#2E7D32"   # Medium green border
    ),
    NotificationType.ERROR: NotificationStyle(
        bg_color="#B71C1C",      # Dark red background
        fg_color="#FFEBEE",      # Light red/pink text
        icon="✕",               # X icon
        border_color="#C62828"   # Medium red border
    ),
    NotificationType.WARNING: NotificationStyle(
        bg_color="#E65100",      # Dark orange background
        fg_color="#FFF3E0",      # Light orange text
        icon="⚠",               # Exclamation/warning icon
        border_color="#EF6C00"   # Medium orange border
    ),
    NotificationType.INFO: NotificationStyle(
        bg_color="#0D47A1",      # Dark blue background
        fg_color="#E3F2FD",      # Light blue text
        icon="ℹ",               # Info icon
        border_color="#1565C0"   # Medium blue border
    ),
}


def get_style_for_type(notification_type: NotificationType) -> NotificationStyle:
    """Get the NotificationStyle for a given NotificationType.
    
    Args:
        notification_type: The type of notification
        
    Returns:
        NotificationStyle with colors and icon for the type
        
    Raises:
        KeyError: If notification_type is not in NOTIFICATION_STYLES
    """
    return NOTIFICATION_STYLES[notification_type]
