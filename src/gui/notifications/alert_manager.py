"""
AlertManager - Manages modal alerts with overlay.

This module provides the AlertManager class which handles:
- Creating and displaying modal alerts with overlay
- Managing alert queue when multiple alerts are triggered
- Dismissing alerts and executing callbacks

Requirements:
- 2.1: Display modal dialog centered on application window
- 2.2: Show semi-transparent overlay behind modal
- 2.3: Prevent interaction with main application until modal is dismissed
- 2.4: Execute callback when button is clicked
"""

import customtkinter as ctk
from typing import Callable, List, Optional
from queue import Queue
from dataclasses import dataclass

from .types import NotificationType, ButtonConfig
from .modal_component import ModalComponent
from .overlay_component import OverlayComponent


@dataclass
class AlertRequest:
    """Data class representing a queued alert request."""
    title: str
    message: str
    notification_type: NotificationType
    buttons: List[ButtonConfig]
    callback: Optional[Callable[[str], None]]


class AlertManager:
    """
    Manages modal alerts with overlay.
    
    Features:
    - Creates overlay and modal components
    - Centers modal on parent window
    - Handles alert queue when alert already visible
    - Executes callbacks on button click
    - Cleans up resources on dismiss
    
    Attributes:
        root: The parent CustomTkinter window
        current_alert: The currently displayed modal (if any)
        overlay: The current overlay component (if any)
    """
    
    def __init__(self, root: ctk.CTk):
        """
        Initialize the AlertManager.
        
        Args:
            root: The main CustomTkinter window
        """
        self._root = root
        self._current_alert: Optional[ModalComponent] = None
        self._overlay: Optional[OverlayComponent] = None
        self._alert_queue: Queue[AlertRequest] = Queue()
        self._current_callback: Optional[Callable[[str], None]] = None
        self._is_showing: bool = False
    
    def show_alert(
        self,
        title: str,
        message: str,
        notification_type: NotificationType = NotificationType.INFO,
        buttons: Optional[List[ButtonConfig]] = None,
        callback: Optional[Callable[[str], None]] = None
    ) -> None:
        """
        Display a modal alert.
        
        If an alert is already visible, the new alert is queued.
        
        Args:
            title: The alert title
            message: The alert message
            notification_type: The type of notification (determines styling)
            buttons: List of button configurations (default: single "OK" button)
            callback: Function called with button value when clicked
            
        Requirements:
            2.1: Display modal dialog centered on application window
            2.2: Show semi-transparent overlay behind modal
            2.3: Prevent interaction with main application until modal is dismissed
        """
        # Default to single OK button if none provided
        if buttons is None:
            buttons = [ButtonConfig(text="OK", value="ok")]
        
        # Create alert request
        request = AlertRequest(
            title=title,
            message=message,
            notification_type=notification_type,
            buttons=buttons,
            callback=callback
        )
        
        # If alert already showing, queue this one
        if self._is_showing:
            self._alert_queue.put(request)
            return
        
        # Show the alert
        self._show_alert_internal(request)
    
    def _show_alert_internal(self, request: AlertRequest) -> None:
        """
        Internal method to display an alert.
        
        Args:
            request: The AlertRequest to display
        """
        self._is_showing = True
        self._current_callback = request.callback
        
        # Create overlay first
        self._overlay = OverlayComponent(self._root)
        self._overlay.show()
        
        # Create modal component
        self._current_alert = ModalComponent(
            parent=self._root,
            title=request.title,
            message=request.message,
            notification_type=request.notification_type,
            buttons=request.buttons,
            on_button_click=self._on_button_click
        )
        
        # Center the modal on the window
        self._center_modal()
        
        # Ensure modal is above overlay
        self._current_alert.lift()
        
        # Animate in
        self._overlay.animate_in()
        self._current_alert.animate_in()
    
    def _center_modal(self) -> None:
        """
        Center the modal on the parent window.
        
        Requirements:
            2.1: Display modal dialog centered on application window
        """
        if self._current_alert is None:
            return
        
        try:
            # Update to get accurate dimensions
            self._root.update_idletasks()
            self._current_alert.update_idletasks()
            
            # Get parent window dimensions
            parent_width = self._root.winfo_width()
            parent_height = self._root.winfo_height()
            
            # Get modal dimensions
            modal_width = self._current_alert.winfo_reqwidth()
            modal_height = self._current_alert.winfo_reqheight()
            
            # Calculate centered position
            x = (parent_width - modal_width) // 2
            y = (parent_height - modal_height) // 2
            
            # Ensure modal stays within window bounds
            x = max(0, x)
            y = max(0, y)
            
            # Place the modal
            self._current_alert.place(x=x, y=y)
        except Exception:
            # Fallback to default position
            self._current_alert.place(relx=0.5, rely=0.5, anchor="center")
    
    def _on_button_click(self, value: str) -> None:
        """
        Handle button click from modal.
        
        Args:
            value: The value of the clicked button
            
        Requirements:
            2.4: Execute callback when button is clicked
        """
        self.dismiss_alert(value)
    
    def dismiss_alert(self, result: Optional[str] = None) -> None:
        """
        Dismiss the current alert and execute callback.
        
        Args:
            result: The result value to pass to callback (button value)
            
        Requirements:
            2.4: Execute callback when button is clicked
        """
        if not self._is_showing:
            return
        
        # Store callback reference before cleanup
        callback = self._current_callback
        
        def on_dismiss_complete():
            """Called when dismiss animation completes."""
            # Execute callback with result
            if callback and result is not None:
                try:
                    callback(result)
                except Exception:
                    pass  # Log error in production
            
            # Clean up references
            self._current_alert = None
            self._overlay = None
            self._current_callback = None
            self._is_showing = False
            
            # Process next alert in queue if any
            self._process_queue()
        
        # Animate out modal first
        if self._current_alert:
            self._current_alert.animate_out(callback=lambda: self._dismiss_overlay(on_dismiss_complete))
        else:
            self._dismiss_overlay(on_dismiss_complete)
    
    def _dismiss_overlay(self, callback: Optional[Callable] = None) -> None:
        """
        Dismiss the overlay with animation.
        
        Args:
            callback: Function to call when animation completes
        """
        if self._overlay:
            self._overlay.animate_out(callback=callback)
        elif callback:
            callback()
    
    def _process_queue(self) -> None:
        """Process the next alert in the queue if any."""
        if not self._alert_queue.empty():
            next_request = self._alert_queue.get()
            # Use after to allow UI to settle
            self._root.after(100, lambda: self._show_alert_internal(next_request))
    
    @property
    def current_alert(self) -> Optional[ModalComponent]:
        """Get the currently displayed modal."""
        return self._current_alert
    
    @property
    def overlay(self) -> Optional[OverlayComponent]:
        """Get the current overlay component."""
        return self._overlay
    
    @property
    def is_showing(self) -> bool:
        """Check if an alert is currently showing."""
        return self._is_showing
    
    @property
    def queue_size(self) -> int:
        """Get the number of alerts in the queue."""
        return self._alert_queue.qsize()
