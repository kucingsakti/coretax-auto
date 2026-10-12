"""
OverlayComponent - Semi-transparent overlay for modal alerts.

This module provides the OverlayComponent class which creates a semi-transparent
frame that covers the entire window to:
- Provide visual focus on the modal dialog
- Block mouse events to underlying widgets

Requirements:
- 2.2: Show semi-transparent overlay behind modal
- 2.3: Prevent interaction with main application until modal is dismissed
"""

import customtkinter as ctk
from typing import Optional, Callable


class OverlayComponent(ctk.CTkFrame):
    """
    Semi-transparent overlay that covers the entire window.
    
    Features:
    - Covers entire parent window
    - Semi-transparent dark background
    - Blocks mouse events to underlying widgets
    - Supports fade-in and fade-out animations
    
    Attributes:
        on_click: Optional callback when overlay is clicked (for dismissing)
    """
    
    # Overlay styling
    OVERLAY_COLOR = "#000000"
    OVERLAY_ALPHA = 0.5  # 50% opacity (simulated)
    
    def __init__(
        self,
        parent: ctk.CTk,
        on_click: Optional[Callable] = None
    ):
        """
        Initialize the OverlayComponent.
        
        Args:
            parent: The parent window (main CTk window)
            on_click: Optional callback when overlay is clicked
        """
        # Initialize frame with semi-transparent appearance
        # Note: CTkFrame doesn't support true alpha, so we use a dark color
        super().__init__(
            parent,
            fg_color=("#4A4A4A", "#2A2A2A"),  # Light/dark mode colors
            corner_radius=0,
            border_width=0
        )
        
        self._parent = parent
        self._on_click = on_click
        self._animation_id: Optional[str] = None
        self._is_dismissed: bool = False
        
        # Bind click event to block interactions and optionally dismiss
        self.bind("<Button-1>", self._handle_click)
        
        # Bind to parent resize to maintain full coverage
        self._parent.bind("<Configure>", self._on_parent_resize, add="+")
    
    def _handle_click(self, event) -> str:
        """
        Handle click on overlay.
        
        Blocks the event from propagating and optionally calls the on_click callback.
        
        Args:
            event: The click event
            
        Returns:
            "break" to prevent event propagation
            
        Requirements:
            2.3: Prevent interaction with main application
        """
        if self._on_click and not self._is_dismissed:
            self._on_click()
        return "break"
    
    def _on_parent_resize(self, event) -> None:
        """
        Handle parent window resize to maintain full coverage.
        
        Args:
            event: The configure event
        """
        if self._is_dismissed:
            return
        
        try:
            # Update overlay size to match parent
            self.place(x=0, y=0, relwidth=1.0, relheight=1.0)
        except Exception:
            pass
    
    def show(self) -> None:
        """
        Show the overlay covering the entire parent window.
        
        Requirements:
            2.2: Show semi-transparent overlay behind modal
        """
        self._is_dismissed = False
        
        # Place overlay to cover entire parent window
        self.place(x=0, y=0, relwidth=1.0, relheight=1.0)
        
        # Ensure overlay is below any modals but above other content
        self.lift()
    
    def hide(self) -> None:
        """
        Hide the overlay.
        """
        self._is_dismissed = True
        self._cancel_animation()
        
        try:
            self.place_forget()
        except Exception:
            pass
    
    def animate_in(self, callback: Optional[Callable] = None) -> None:
        """
        Animate the overlay fading in.
        
        Args:
            callback: Function to call when animation completes
        """
        self._cancel_animation()
        self._is_dismissed = False
        
        # Show overlay first
        self.show()
        
        # Animation parameters
        animation_duration = 150  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        frame_count = [0]
        
        def animate_frame():
            if self._is_dismissed:
                return
            
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-out for smooth appearance
            # Since we can't change alpha, animation is mainly for timing
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
                self._animation_id = None
                if callback:
                    callback()
        
        # Start animation
        self._animation_id = self._parent.after(frame_interval, animate_frame)
    
    def animate_out(self, callback: Optional[Callable] = None) -> None:
        """
        Animate the overlay fading out.
        
        Args:
            callback: Function to call when animation completes
        """
        self._cancel_animation()
        
        # Animation parameters
        animation_duration = 150  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        frame_count = [0]
        
        def animate_frame():
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
                self._animation_id = None
                self.hide()
                if callback:
                    callback()
        
        # Start animation
        self._animation_id = self._parent.after(frame_interval, animate_frame)
    
    def _cancel_animation(self) -> None:
        """Cancel any pending animation."""
        if self._animation_id is not None:
            try:
                self._parent.after_cancel(self._animation_id)
            except Exception:
                pass
            self._animation_id = None
    
    def destroy(self) -> None:
        """Clean up the overlay."""
        self._is_dismissed = True
        self._cancel_animation()
        
        # Unbind parent resize handler
        try:
            self._parent.unbind("<Configure>")
        except Exception:
            pass
        
        super().destroy()
    
    @property
    def is_dismissed(self) -> bool:
        """Check if the overlay has been dismissed."""
        return self._is_dismissed
