"""
ToastComponent - Individual toast notification widget.

This module provides the ToastComponent class which is a CustomTkinter frame
that displays a single toast notification with:
- Icon based on notification type
- Message with word wrap
- Close button
- Auto-dismiss timer with hover pause/resume

Requirements:
- 1.2: Auto-dismiss after configurable duration
- 1.4: Pause timer on hover
- 1.5: Close button for immediate dismiss
- 3.1-3.4: Visual styling based on notification type
"""

import customtkinter as ctk
from typing import Callable, Optional
from .types import NotificationType, NOTIFICATION_STYLES, get_style_for_type


class ToastComponent(ctk.CTkFrame):
    """
    Widget for displaying a single toast notification.
    
    Features:
    - Rounded corners with shadow effect
    - Icon based on NotificationType
    - Message label with word wrap
    - Close button (X)
    - Auto-dismiss timer with hover pause/resume
    - Slide-in and fade-out animations
    
    Attributes:
        message: The notification message text
        notification_type: The type of notification (determines styling)
        duration: Auto-dismiss duration in milliseconds
        on_dismiss: Callback function when toast is dismissed
    """
    
    # Toast dimensions
    TOAST_WIDTH = 320
    TOAST_MIN_HEIGHT = 60
    TOAST_PADDING = 12
    ICON_SIZE = 24
    CLOSE_BUTTON_SIZE = 20
    
    def __init__(
        self,
        parent: ctk.CTk,
        message: str,
        notification_type: NotificationType,
        duration: int,
        on_dismiss: Callable[['ToastComponent'], None]
    ):
        """
        Initialize the ToastComponent.
        
        Args:
            parent: The parent window (main CTk window)
            message: The message to display
            notification_type: The type of notification (determines styling)
            duration: Auto-dismiss duration in milliseconds
            on_dismiss: Callback function when toast is dismissed
        """
        # Get style for this notification type
        self._style = get_style_for_type(notification_type)
        
        # Initialize the frame with styling
        super().__init__(
            parent,
            width=self.TOAST_WIDTH,
            corner_radius=10,
            fg_color=self._style.bg_color,
            border_width=2,
            border_color=self._style.border_color
        )
        
        # Store properties
        self._parent = parent
        self._message = message
        self._notification_type = notification_type
        self._duration = duration
        self._on_dismiss = on_dismiss
        
        # Timer state
        self._timer_id: Optional[str] = None
        self._remaining_time: int = duration
        self._is_hovered: bool = False
        self._is_dismissed: bool = False
        
        # Animation state
        self._current_alpha: float = 1.0
        self._animation_id: Optional[str] = None
        
        # Build the UI
        self._create_widgets()
        self._bind_events()
    
    def _create_widgets(self) -> None:
        """Create and layout the toast widgets."""
        # Configure grid
        self.grid_columnconfigure(1, weight=1)  # Message column expands
        
        # Icon label
        self._icon_label = ctk.CTkLabel(
            self,
            text=self._style.icon,
            font=ctk.CTkFont(size=self.ICON_SIZE),
            text_color=self._style.fg_color,
            width=self.ICON_SIZE + 8,
            anchor="center"
        )
        self._icon_label.grid(
            row=0,
            column=0,
            padx=(self.TOAST_PADDING, 4),
            pady=self.TOAST_PADDING,
            sticky="n"
        )
        
        # Message label with word wrap
        self._message_label = ctk.CTkLabel(
            self,
            text=self._message,
            font=ctk.CTkFont(size=13),
            text_color=self._style.fg_color,
            wraplength=self.TOAST_WIDTH - self.ICON_SIZE - self.CLOSE_BUTTON_SIZE - 60,
            justify="left",
            anchor="w"
        )
        self._message_label.grid(
            row=0,
            column=1,
            padx=(4, 4),
            pady=self.TOAST_PADDING,
            sticky="nsew"
        )
        
        # Close button (X)
        self._close_button = ctk.CTkButton(
            self,
            text="✕",
            font=ctk.CTkFont(size=14),
            width=self.CLOSE_BUTTON_SIZE,
            height=self.CLOSE_BUTTON_SIZE,
            corner_radius=4,
            fg_color="transparent",
            hover_color=self._style.border_color,
            text_color=self._style.fg_color,
            command=self._on_close_click
        )
        self._close_button.grid(
            row=0,
            column=2,
            padx=(4, self.TOAST_PADDING),
            pady=self.TOAST_PADDING,
            sticky="ne"
        )
    
    def _bind_events(self) -> None:
        """Bind hover events for timer pause/resume."""
        # Bind to self and all child widgets
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        
        self._icon_label.bind("<Enter>", self._on_enter)
        self._icon_label.bind("<Leave>", self._on_leave)
        
        self._message_label.bind("<Enter>", self._on_enter)
        self._message_label.bind("<Leave>", self._on_leave)
        
        self._close_button.bind("<Enter>", self._on_enter)
        self._close_button.bind("<Leave>", self._on_leave)
    
    def _on_enter(self, event=None) -> None:
        """Handle mouse enter event - pause timer."""
        if not self._is_hovered:
            self._is_hovered = True
            self.pause_timer()
    
    def _on_leave(self, event=None) -> None:
        """Handle mouse leave event - resume timer."""
        # Check if mouse is still within the toast bounds
        if event:
            x, y = event.x, event.y
            widget = event.widget
            
            # Get widget position relative to toast
            try:
                widget_x = widget.winfo_x()
                widget_y = widget.winfo_y()
                toast_width = self.winfo_width()
                toast_height = self.winfo_height()
                
                # Calculate absolute position within toast
                abs_x = widget_x + x if widget != self else x
                abs_y = widget_y + y if widget != self else y
                
                # Check if still within toast bounds
                if 0 <= abs_x <= toast_width and 0 <= abs_y <= toast_height:
                    return  # Still inside, don't resume
            except Exception:
                pass  # If we can't determine, assume left
        
        self._is_hovered = False
        self.resume_timer()
    
    def _on_close_click(self) -> None:
        """Handle close button click - immediate dismiss."""
        self.dismiss()
    
    def start_timer(self) -> None:
        """
        Start the auto-dismiss timer.
        
        Requirements:
            1.2: Auto-dismiss after configurable duration
        """
        if self._is_dismissed:
            return
            
        self._cancel_timer()
        self._remaining_time = self._duration
        self._schedule_dismiss()
    
    def _schedule_dismiss(self) -> None:
        """Schedule the dismiss callback."""
        if self._is_dismissed or self._is_hovered:
            return
            
        if self._remaining_time > 0:
            # Use smaller intervals for smoother countdown
            interval = min(100, self._remaining_time)
            self._timer_id = self._parent.after(interval, self._timer_tick)
    
    def _timer_tick(self) -> None:
        """Handle timer tick - decrement remaining time."""
        if self._is_dismissed or self._is_hovered:
            return
            
        self._remaining_time -= 100
        
        if self._remaining_time <= 0:
            self.dismiss()
        else:
            self._schedule_dismiss()
    
    def pause_timer(self) -> None:
        """
        Pause the auto-dismiss timer.
        
        Requirements:
            1.4: Pause timer on hover
        """
        self._cancel_timer()
    
    def resume_timer(self) -> None:
        """
        Resume the auto-dismiss timer.
        
        Requirements:
            1.4: Resume timer when hover ends
        """
        if not self._is_dismissed and not self._is_hovered:
            self._schedule_dismiss()
    
    def _cancel_timer(self) -> None:
        """Cancel any pending timer."""
        if self._timer_id is not None:
            try:
                self._parent.after_cancel(self._timer_id)
            except Exception:
                pass
            self._timer_id = None
    
    def _cancel_animation(self) -> None:
        """Cancel any pending animation."""
        if self._animation_id is not None:
            try:
                self._parent.after_cancel(self._animation_id)
            except Exception:
                pass
            self._animation_id = None
    
    def dismiss(self) -> None:
        """
        Dismiss the toast notification.
        
        Requirements:
            1.5: Close button for immediate dismiss
        """
        if self._is_dismissed:
            return
            
        self._is_dismissed = True
        self._cancel_timer()
        
        # Animate out then call dismiss callback
        self.animate_out(lambda: self._on_dismiss(self))
    
    def animate_in(self, target_x: int, target_y: int) -> None:
        """
        Animate the toast sliding in from the right.
        
        Args:
            target_x: The final X position for the toast
            target_y: The final Y position for the toast
        
        Requirements:
            5.1: Animate toast sliding in from right edge
        """
        self._cancel_animation()
        
        # Get window width for starting position (off-screen to the right)
        try:
            window_width = self._parent.winfo_width()
        except Exception:
            window_width = 800  # Fallback
        
        # Start position: off-screen to the right
        start_x = window_width + 20
        current_x = start_x
        
        # Animation parameters
        animation_duration = 300  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        distance = start_x - target_x
        
        # Place toast at starting position
        self.place(x=start_x, y=target_y)
        self.lift()  # Bring to front
        
        frame_count = [0]  # Use list to allow modification in nested function
        
        def animate_frame():
            if self._is_dismissed:
                return
                
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-out cubic for smooth deceleration
            eased_progress = 1 - pow(1 - progress, 3)
            
            # Calculate current position
            current_x = start_x - (distance * eased_progress)
            
            try:
                self.place(x=int(current_x), y=target_y)
            except Exception:
                return  # Widget may have been destroyed
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
                # Animation complete, start the auto-dismiss timer
                self._animation_id = None
                self.start_timer()
        
        # Start animation
        self._animation_id = self._parent.after(frame_interval, animate_frame)
    
    def animate_out(self, callback: Optional[Callable] = None) -> None:
        """
        Animate the toast fading out.
        
        Args:
            callback: Function to call when animation completes
            
        Requirements:
            5.2: Animate toast fading out
        """
        self._cancel_animation()
        
        # Animation parameters
        animation_duration = 200  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        # Get current position for slide-out effect
        try:
            current_x = self.winfo_x()
            current_y = self.winfo_y()
            window_width = self._parent.winfo_width()
        except Exception:
            # Widget may have been destroyed, just call callback
            if callback:
                callback()
            return
        
        target_x = window_width + 20  # Off-screen to the right
        distance = target_x - current_x
        
        frame_count = [0]
        
        def animate_frame():
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-in cubic for acceleration
            eased_progress = pow(progress, 3)
            
            # Calculate current position (slide out to right)
            new_x = current_x + (distance * eased_progress)
            
            # Also fade out by reducing opacity (simulated with color)
            # Note: CTkFrame doesn't support true alpha, so we slide out instead
            
            try:
                self.place(x=int(new_x), y=current_y)
            except Exception:
                # Widget may have been destroyed
                if callback:
                    callback()
                return
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
                # Animation complete
                self._animation_id = None
                try:
                    self.place_forget()
                    self.destroy()
                except Exception:
                    pass
                if callback:
                    callback()
        
        # Start animation
        self._animation_id = self._parent.after(frame_interval, animate_frame)
    
    @property
    def message(self) -> str:
        """Get the toast message."""
        return self._message
    
    @property
    def notification_type(self) -> NotificationType:
        """Get the notification type."""
        return self._notification_type
    
    @property
    def duration(self) -> int:
        """Get the auto-dismiss duration."""
        return self._duration
    
    @property
    def is_hovered(self) -> bool:
        """Check if the toast is currently hovered."""
        return self._is_hovered
    
    @property
    def is_dismissed(self) -> bool:
        """Check if the toast has been dismissed."""
        return self._is_dismissed
    
    @property
    def remaining_time(self) -> int:
        """Get the remaining time before auto-dismiss."""
        return self._remaining_time
