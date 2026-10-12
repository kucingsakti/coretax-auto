"""
Toast/Alert Notification System for CoreTax Auto GUI.

This module provides a modern notification system with:
- Toast notifications: Temporary notifications at the top-right corner
- Modal alerts: Centered dialogs requiring user interaction

Public API:
- NotificationManager: Singleton entry point for notifications
- NotificationType: Enum for notification categories
- ButtonConfig: Configuration for modal buttons
- NotificationStyle: Visual styling configuration
- NOTIFICATION_STYLES: Mapping of types to styles
- get_style_for_type: Helper to get style for a notification type
- ToastComponent: Individual toast notification widget
- ToastManager: Manages toast lifecycle and positioning
- ModalComponent: Modal alert dialog widget
- OverlayComponent: Semi-transparent overlay for modals
- AlertManager: Manages modal alerts with overlay
"""

from .types import (
    NotificationType,
    ButtonConfig,
    NotificationStyle,
    NOTIFICATION_STYLES,
    get_style_for_type,
)
from .manager import NotificationManager
from .toast_component import ToastComponent
from .toast_manager import ToastManager
from .modal_component import ModalComponent
from .overlay_component import OverlayComponent
from .alert_manager import AlertManager

__all__ = [
    "NotificationManager",
    "NotificationType",
    "ButtonConfig",
    "NotificationStyle",
    "NOTIFICATION_STYLES",
    "get_style_for_type",
    "ToastComponent",
    "ToastManager",
    "ModalComponent",
    "OverlayComponent",
    "AlertManager",
]
