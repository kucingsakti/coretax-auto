"""
ToastManager - Manages lifecycle and positioning of toast notifications.

This module provides the ToastManager class which handles:
- Creating and displaying toast notifications
- Managing active toasts list
- Positioning toasts with vertical stacking
- Queue management when max_visible is exceeded
- Dismissing and repositioning toasts

Requirements:
- 1.1: Display toast at top-right corner of application window
- 1.3: Stack multiple toasts vertically without overlapping
- 1.5: Close button for immediate dismiss
"""

from queue import Queue
from typing import List, Optional, TYPE_CHECKING

from .types import NotificationType
from .toast_component import ToastComponent

if TYPE_CHECKING:
    import customtkinter as ctk


class ToastManager:
    """
    Manages the lifecycle and positioning of toast notifications.
    
    Features:
    - Creates and displays toast notifications at top-right corner
    - Manages list of active toasts
    - Handles vertical stacking without overlap
    - Queues toasts when max_visible limit is reached
    - Repositions remaining toasts when one is dismissed
    
    Attributes:
        root: The main CustomTkinter window
        active_toasts: List of currently visible ToastComponent instances
        toast_queue: Queue of pending toasts when max_visible is exceeded
        max_visible: Maximum number of toasts visible at once (default: 5)
    """
    
    # Positioning constants
    TOAST_MARGIN_RIGHT = 20   # Margin from right edge of window
    TOAST_MARGIN_TOP = 20     # Margin from top edge of window
    TOAST_SPACING = 10        # Vertical spacing between toasts
    
    def __init__(self, root: 'ctk.CTk', max_visible: int = 5):
        """
        Initialize the ToastManager.
        
        Args:
            root: The main CustomTkinter window
            max_visible: Maximum number of toasts visible at once
        """
        self._root = root
        self._active_toasts: List[ToastComponent] = []
        self._toast_queue: Queue = Queue()
        self._max_visible = max_visible

    @property
    def active_toasts(self) -> List[ToastComponent]:
        """Get the list of currently active toasts."""
        return self._active_toasts.copy()
    
    @property
    def max_visible(self) -> int:
        """Get the maximum number of visible toasts."""
        return self._max_visible
    
    @property
    def queue_size(self) -> int:
        """Get the number of toasts waiting in queue."""
        return self._toast_queue.qsize()
    
    def show_toast(
        self,
        message: str,
        notification_type: NotificationType,
        duration: int
    ) -> Optional[ToastComponent]:
        """
        Create and display a new toast notification.
        
        If max_visible toasts are already displayed, the toast is queued
        and will be shown when space becomes available.
        
        Args:
            message: The message to display
            notification_type: The type of notification (determines styling)
            duration: Auto-dismiss duration in milliseconds
            
        Returns:
            The created ToastComponent if displayed immediately, None if queued
            
        Requirements:
            1.1: Display toast at top-right corner
            1.3: Stack toasts vertically without overlapping
        """
        # Check if we can display immediately or need to queue
        if len(self._active_toasts) >= self._max_visible:
            # Queue the toast for later
            self._toast_queue.put((message, notification_type, duration))
            return None
        
        # Create the toast component
        toast = ToastComponent(
            parent=self._root,
            message=message,
            notification_type=notification_type,
            duration=duration,
            on_dismiss=self._on_toast_dismiss
        )
        
        # Add to active list
        self._active_toasts.append(toast)
        
        # Calculate position and animate in
        x, y = self._calculate_toast_position(len(self._active_toasts) - 1)
        toast.animate_in(x, y)
        
        return toast
    
    def dismiss_toast(self, toast: ToastComponent) -> None:
        """
        Dismiss a specific toast notification.
        
        This removes the toast from the active list and repositions
        remaining toasts to fill the gap.
        
        Args:
            toast: The ToastComponent to dismiss
            
        Requirements:
            1.5: Close button for immediate dismiss
        """
        if toast in self._active_toasts:
            # Remove from active list
            self._active_toasts.remove(toast)
            
            # Dismiss the toast (triggers animation)
            if not toast.is_dismissed:
                toast.dismiss()
            
            # Reposition remaining toasts
            self.reposition_toasts()
            
            # Check if we can show a queued toast
            self._process_queue()

    def reposition_toasts(self) -> None:
        """
        Recalculate and update positions of all active toasts.
        
        This is called after a toast is dismissed to fill gaps
        and maintain proper vertical stacking.
        
        Requirements:
            1.3: Stack toasts vertically without overlapping
        """
        for index, toast in enumerate(self._active_toasts):
            if not toast.is_dismissed:
                x, y = self._calculate_toast_position(index)
                self._animate_toast_to_position(toast, x, y)
    
    def _calculate_toast_position(self, index: int) -> tuple:
        """
        Calculate the position for a toast at the given index.
        
        Toasts are positioned at the top-right corner of the window,
        stacked vertically with spacing between them.
        
        Args:
            index: The index of the toast in the active list (0 = topmost)
            
        Returns:
            Tuple of (x, y) coordinates for the toast
            
        Requirements:
            1.1: Display toast at top-right corner
            1.3: Stack toasts vertically without overlapping
        """
        try:
            window_width = self._root.winfo_width()
        except Exception:
            window_width = 800  # Fallback
        
        # X position: right edge minus toast width minus margin
        x = window_width - ToastComponent.TOAST_WIDTH - self.TOAST_MARGIN_RIGHT
        
        # Y position: top margin plus (toast height + spacing) * index
        # Estimate toast height (actual height may vary based on message length)
        estimated_toast_height = ToastComponent.TOAST_MIN_HEIGHT + 20
        y = self.TOAST_MARGIN_TOP + (estimated_toast_height + self.TOAST_SPACING) * index
        
        return (x, y)
    
    def _animate_toast_to_position(
        self,
        toast: ToastComponent,
        target_x: int,
        target_y: int
    ) -> None:
        """
        Animate a toast to a new position (for repositioning after dismiss).
        
        Args:
            toast: The toast to animate
            target_x: Target X coordinate
            target_y: Target Y coordinate
        """
        try:
            current_x = toast.winfo_x()
            current_y = toast.winfo_y()
        except Exception:
            # Widget may not be placed yet
            toast.place(x=target_x, y=target_y)
            return
        
        # If already at target position, no animation needed
        if current_y == target_y:
            return
        
        # Simple animation to slide to new position
        animation_duration = 150  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        distance_y = target_y - current_y
        frame_count = [0]
        
        def animate_frame():
            if toast.is_dismissed:
                return
            
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-out for smooth deceleration
            eased_progress = 1 - pow(1 - progress, 2)
            
            new_y = current_y + (distance_y * eased_progress)
            
            try:
                toast.place(x=target_x, y=int(new_y))
            except Exception:
                return
            
            if progress < 1.0:
                self._root.after(frame_interval, animate_frame)
        
        self._root.after(frame_interval, animate_frame)
    
    def _on_toast_dismiss(self, toast: ToastComponent) -> None:
        """
        Callback when a toast is dismissed (by timer or close button).
        
        Args:
            toast: The dismissed ToastComponent
        """
        if toast in self._active_toasts:
            self._active_toasts.remove(toast)
            
            # Reposition remaining toasts
            self.reposition_toasts()
            
            # Check if we can show a queued toast
            self._process_queue()
    
    def _process_queue(self) -> None:
        """
        Process the toast queue and show next toast if space available.
        """
        if len(self._active_toasts) < self._max_visible and not self._toast_queue.empty():
            try:
                message, notification_type, duration = self._toast_queue.get_nowait()
                self.show_toast(message, notification_type, duration)
            except Exception:
                pass  # Queue was empty or other error
    
    def dismiss_all(self) -> None:
        """
        Dismiss all active toasts and clear the queue.
        """
        # Clear the queue
        while not self._toast_queue.empty():
            try:
                self._toast_queue.get_nowait()
            except Exception:
                break
        
        # Dismiss all active toasts
        for toast in self._active_toasts.copy():
            if not toast.is_dismissed:
                toast.dismiss()
        
        self._active_toasts.clear()
    
    def get_toast_bounds(self, index: int) -> tuple:
        """
        Get the bounding box for a toast at the given index.
        
        This is useful for testing toast positioning and overlap detection.
        
        Args:
            index: The index of the toast
            
        Returns:
            Tuple of (x, y, width, height) representing the bounding box
        """
        x, y = self._calculate_toast_position(index)
        width = ToastComponent.TOAST_WIDTH
        height = ToastComponent.TOAST_MIN_HEIGHT + 20  # Estimated height
        return (x, y, width, height)
    
    def get_window_bounds(self) -> tuple:
        """
        Get the current window dimensions.
        
        Returns:
            Tuple of (width, height) of the window
        """
        try:
            width = self._root.winfo_width()
            height = self._root.winfo_height()
        except Exception:
            width, height = 800, 600  # Fallback
        return (width, height)
