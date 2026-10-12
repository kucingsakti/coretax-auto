"""
NotificationManager - Singleton entry point for the notification system.

This module provides the main API for displaying toast notifications and modal alerts.
It implements a singleton pattern and handles thread-safe UI updates.

Requirements:
- 4.1: Toast method accepts message, type, and optional duration
- 4.2: Alert method accepts title, message, type, and optional button configurations
- 4.3: Notification system attaches to main application window automatically
- 4.4: Thread-safe UI updates from background threads
"""

import threading
from typing import Callable, List, Optional, TYPE_CHECKING

from .types import NotificationType, ButtonConfig
from .toast_manager import ToastManager
from .alert_manager import AlertManager

if TYPE_CHECKING:
    import customtkinter as ctk


class NotificationManager:
    """
    Singleton manager for toast notifications and modal alerts.
    
    This class provides the main API for the notification system:
    - toast(): Display temporary notifications
    - alert(): Display modal dialogs requiring user interaction
    - Shortcut methods: success(), error(), warning(), info()
    
    Thread Safety:
    All UI operations are wrapped with root.after() to ensure
    thread-safe execution from background threads.
    """
    
    _instance: Optional['NotificationManager'] = None
    _lock: threading.Lock = threading.Lock()
    
    def __init__(self, root: 'ctk.CTk'):
        """
        Initialize the NotificationManager.
        
        Args:
            root: The main CustomTkinter window
            
        Note:
            Use get_instance() instead of direct instantiation.
        """
        self._root = root
        self._toast_manager = ToastManager(root)  # Initialize ToastManager
        self._alert_manager = AlertManager(root)  # Initialize AlertManager
    
    @classmethod
    def get_instance(cls, root: 'ctk.CTk' = None) -> 'NotificationManager':
        """
        Get or create the singleton NotificationManager instance.
        
        Args:
            root: The main CustomTkinter window (required on first call)
            
        Returns:
            The singleton NotificationManager instance
            
        Raises:
            ValueError: If root is None on first call
        """
        with cls._lock:
            if cls._instance is None:
                if root is None:
                    raise ValueError("root window is required for first initialization")
                cls._instance = cls(root)
            return cls._instance
    
    @classmethod
    def reset_instance(cls) -> None:
        """
        Reset the singleton instance (primarily for testing).
        """
        with cls._lock:
            cls._instance = None
    
    def _run_on_ui_thread(self, func: Callable, *args, **kwargs) -> None:
        """
        Execute a function on the UI thread using root.after().
        
        This ensures thread-safe UI updates when called from background threads.
        
        Args:
            func: The function to execute
            *args: Positional arguments for the function
            **kwargs: Keyword arguments for the function
        """
        def wrapper():
            func(*args, **kwargs)
        
        # Use after(0, ...) to schedule on the main thread
        self._root.after(0, wrapper)
    
    def toast(
        self,
        message: str,
        type: NotificationType = NotificationType.INFO,
        duration: int = 3000
    ) -> None:
        """
        Display a toast notification.
        
        Args:
            message: The message to display
            type: The notification type (determines styling)
            duration: Auto-dismiss duration in milliseconds (default: 3000)
            
        Requirements:
            4.1: Accept parameters for message, type, and optional duration
            4.4: Handle thread-safe UI updates
        """
        def _show_toast():
            self._toast_manager.show_toast(message, type, duration)
        
        self._run_on_ui_thread(_show_toast)
    
    def alert(
        self,
        title: str,
        message: str,
        type: NotificationType = NotificationType.INFO,
        buttons: Optional[List[ButtonConfig]] = None,
        callback: Optional[Callable[[str], None]] = None
    ) -> None:
        """
        Display a modal alert dialog.
        
        Args:
            title: The alert title
            message: The alert message
            type: The notification type (determines styling)
            buttons: List of button configurations (default: single "OK" button)
            callback: Function called with button value when clicked
            
        Requirements:
            4.2: Accept parameters for title, message, type, and optional button configurations
            4.4: Handle thread-safe UI updates
        """
        # Default to single OK button if none provided
        if buttons is None:
            buttons = [ButtonConfig(text="OK", value="ok")]
        
        def _show_alert():
            self._alert_manager.show_alert(title, message, type, buttons, callback)
        
        self._run_on_ui_thread(_show_alert)
    
    def success(self, message: str, duration: int = 3000) -> None:
        """
        Shortcut for success toast notification.
        
        Args:
            message: The message to display
            duration: Auto-dismiss duration in milliseconds (default: 3000)
        """
        self.toast(message, NotificationType.SUCCESS, duration)
    
    def error(self, message: str, duration: int = 5000) -> None:
        """
        Shortcut for error toast notification.
        
        Args:
            message: The message to display
            duration: Auto-dismiss duration in milliseconds (default: 5000)
        """
        self.toast(message, NotificationType.ERROR, duration)
    
    def warning(self, message: str, duration: int = 4000) -> None:
        """
        Shortcut for warning toast notification.
        
        Args:
            message: The message to display
            duration: Auto-dismiss duration in milliseconds (default: 4000)
        """
        self.toast(message, NotificationType.WARNING, duration)
    
    def info(self, message: str, duration: int = 3000) -> None:
        """
        Shortcut for info toast notification.
        
        Args:
            message: The message to display
            duration: Auto-dismiss duration in milliseconds (default: 3000)
        """
        self.toast(message, NotificationType.INFO, duration)
