"""
ModalComponent - Modal alert dialog widget.

This module provides the ModalComponent class which is a CustomTkinter frame
that displays a modal alert dialog with:
- Icon based on notification type
- Title with bold font
- Message with word wrap
- Dynamic button creation from ButtonConfig list
- Fade-in and fade-out animations

Requirements:
- 2.1: Display modal dialog centered on application window
- 2.4: Execute callback when button is clicked
- 2.5: Support configurable button text and actions
- 3.1-3.4: Visual styling based on notification type
- 5.3: Fade-in animation
- 5.4: Fade-out animation
"""

import customtkinter as ctk
from typing import Callable, List, Optional
from .types import NotificationType, ButtonConfig, NOTIFICATION_STYLES, get_style_for_type


class ModalComponent(ctk.CTkFrame):
    """
    Widget for displaying a modal alert dialog.
    
    Features:
    - Centered layout with rounded corners
    - Icon based on NotificationType
    - Title label with bold font
    - Message label with word wrap
    - Dynamic button container
    - Fade-in and fade-out animations
    
    Attributes:
        title: The modal title text
        message: The modal message text
        notification_type: The type of notification (determines styling)
        buttons: List of ButtonConfig for button creation
        on_button_click: Callback function when a button is clicked
    """
    
    # Modal dimensions
    MODAL_WIDTH = 400
    MODAL_MIN_HEIGHT = 180
    MODAL_PADDING = 24
    ICON_SIZE = 48
    BUTTON_HEIGHT = 36
    BUTTON_MIN_WIDTH = 80
    BUTTON_SPACING = 12
    
    # Button style colors
    BUTTON_STYLES = {
        "primary": {
            "fg_color": "#1976D2",
            "hover_color": "#1565C0",
            "text_color": "#FFFFFF"
        },
        "secondary": {
            "fg_color": "#757575",
            "hover_color": "#616161",
            "text_color": "#FFFFFF"
        },
        "danger": {
            "fg_color": "#D32F2F",
            "hover_color": "#C62828",
            "text_color": "#FFFFFF"
        }
    }
    
    def __init__(
        self,
        parent: ctk.CTk,
        title: str,
        message: str,
        notification_type: NotificationType,
        buttons: List[ButtonConfig],
        on_button_click: Callable[[str], None]
    ):
        """
        Initialize the ModalComponent.
        
        Args:
            parent: The parent window (main CTk window)
            title: The title to display
            message: The message to display
            notification_type: The type of notification (determines styling)
            buttons: List of ButtonConfig for button creation
            on_button_click: Callback function when a button is clicked (receives button value)
        """
        # Get style for this notification type
        self._style = get_style_for_type(notification_type)
        
        # Initialize the frame with styling
        super().__init__(
            parent,
            width=self.MODAL_WIDTH,
            corner_radius=12,
            fg_color="#FFFFFF",
            border_width=0
        )
        
        # Store properties
        self._parent = parent
        self._title = title
        self._message = message
        self._notification_type = notification_type
        self._buttons = buttons if buttons else [ButtonConfig(text="OK", value="ok")]
        self._on_button_click = on_button_click
        
        # Animation state
        self._current_alpha: float = 0.0
        self._animation_id: Optional[str] = None
        self._is_dismissed: bool = False
        
        # Store button widgets for testing
        self._button_widgets: List[ctk.CTkButton] = []
        
        # Build the UI
        self._create_widgets()
    
    def _create_widgets(self) -> None:
        """Create and layout the modal widgets."""
        # Configure grid for centered layout
        self.grid_columnconfigure(0, weight=1)
        
        # Icon container with colored background
        self._icon_frame = ctk.CTkFrame(
            self,
            width=self.ICON_SIZE + 24,
            height=self.ICON_SIZE + 24,
            corner_radius=(self.ICON_SIZE + 24) // 2,
            fg_color=self._style.bg_color
        )
        self._icon_frame.grid(
            row=0,
            column=0,
            padx=self.MODAL_PADDING,
            pady=(self.MODAL_PADDING, 16),
            sticky=""
        )
        self._icon_frame.grid_propagate(False)
        
        # Icon label (centered in icon frame)
        self._icon_label = ctk.CTkLabel(
            self._icon_frame,
            text=self._style.icon,
            font=ctk.CTkFont(size=self.ICON_SIZE),
            text_color=self._style.fg_color
        )
        self._icon_label.place(relx=0.5, rely=0.5, anchor="center")
        
        # Title label with bold font
        self._title_label = ctk.CTkLabel(
            self,
            text=self._title,
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#212121",
            wraplength=self.MODAL_WIDTH - (self.MODAL_PADDING * 2),
            justify="center"
        )
        self._title_label.grid(
            row=1,
            column=0,
            padx=self.MODAL_PADDING,
            pady=(0, 8),
            sticky="ew"
        )
        
        # Message label with word wrap
        self._message_label = ctk.CTkLabel(
            self,
            text=self._message,
            font=ctk.CTkFont(size=14),
            text_color="#616161",
            wraplength=self.MODAL_WIDTH - (self.MODAL_PADDING * 2),
            justify="center"
        )
        self._message_label.grid(
            row=2,
            column=0,
            padx=self.MODAL_PADDING,
            pady=(0, 20),
            sticky="ew"
        )
        
        # Button container
        self._button_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self._button_frame.grid(
            row=3,
            column=0,
            padx=self.MODAL_PADDING,
            pady=(0, self.MODAL_PADDING),
            sticky=""
        )
        
        # Create buttons dynamically from ButtonConfig list
        self._create_buttons()
    
    def _create_buttons(self) -> None:
        """Create buttons from the ButtonConfig list."""
        self._button_widgets.clear()
        
        for i, btn_config in enumerate(self._buttons):
            # Get button style colors
            style = self.BUTTON_STYLES.get(btn_config.style, self.BUTTON_STYLES["primary"])
            
            # Create button
            button = ctk.CTkButton(
                self._button_frame,
                text=btn_config.text,
                font=ctk.CTkFont(size=14),
                width=self.BUTTON_MIN_WIDTH,
                height=self.BUTTON_HEIGHT,
                corner_radius=6,
                fg_color=style["fg_color"],
                hover_color=style["hover_color"],
                text_color=style["text_color"],
                command=lambda v=btn_config.value: self._handle_button_click(v)
            )
            
            # Grid the button with spacing
            padx = (0, self.BUTTON_SPACING) if i < len(self._buttons) - 1 else (0, 0)
            button.grid(row=0, column=i, padx=padx)
            
            # Store reference for testing
            self._button_widgets.append(button)
    
    def _handle_button_click(self, value: str) -> None:
        """
        Handle button click event.
        
        Args:
            value: The value associated with the clicked button
            
        Requirements:
            2.4: Execute callback when button is clicked
            2.5: Support configurable button text and actions
        """
        if self._is_dismissed:
            return
        
        # Call the callback with the button value
        if self._on_button_click:
            self._on_button_click(value)
    
    def animate_in(self) -> None:
        """
        Animate the modal fading in.
        
        Requirements:
            5.3: Animate modal with fade-in effect
        """
        self._cancel_animation()
        
        # Animation parameters
        animation_duration = 200  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        # Start with scale effect (grow from center)
        self._current_alpha = 0.0
        
        frame_count = [0]
        
        # Get target position (center of parent)
        try:
            parent_width = self._parent.winfo_width()
            parent_height = self._parent.winfo_height()
            self.update_idletasks()
            modal_width = self.winfo_reqwidth()
            modal_height = self.winfo_reqheight()
            
            target_x = (parent_width - modal_width) // 2
            target_y = (parent_height - modal_height) // 2
        except Exception:
            target_x = 200
            target_y = 150
        
        # Initial placement
        self.place(x=target_x, y=target_y)
        self.lift()
        
        def animate_frame():
            if self._is_dismissed:
                return
            
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-out cubic for smooth deceleration
            eased_progress = 1 - pow(1 - progress, 3)
            
            self._current_alpha = eased_progress
            
            # Simulate fade by adjusting position slightly (bounce effect)
            # Since CTkFrame doesn't support true alpha, we use a subtle scale effect
            offset_y = int((1 - eased_progress) * 20)
            
            try:
                self.place(x=target_x, y=target_y + offset_y)
            except Exception:
                return
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
                self._animation_id = None
                self._current_alpha = 1.0
        
        # Start animation
        self._animation_id = self._parent.after(frame_interval, animate_frame)
    
    def animate_out(self, callback: Optional[Callable] = None) -> None:
        """
        Animate the modal fading out.
        
        Args:
            callback: Function to call when animation completes
            
        Requirements:
            5.4: Animate modal with fade-out effect
        """
        self._cancel_animation()
        self._is_dismissed = True
        
        # Animation parameters
        animation_duration = 150  # milliseconds
        frame_interval = 16  # ~60fps
        total_frames = animation_duration // frame_interval
        
        # Get current position
        try:
            current_x = self.winfo_x()
            current_y = self.winfo_y()
        except Exception:
            if callback:
                callback()
            return
        
        frame_count = [0]
        
        def animate_frame():
            frame_count[0] += 1
            progress = min(1.0, frame_count[0] / total_frames)
            
            # Ease-in cubic for acceleration
            eased_progress = pow(progress, 2)
            
            self._current_alpha = 1.0 - eased_progress
            
            # Simulate fade with slight downward movement
            offset_y = int(eased_progress * 20)
            
            try:
                self.place(x=current_x, y=current_y + offset_y)
            except Exception:
                if callback:
                    callback()
                return
            
            if progress < 1.0:
                self._animation_id = self._parent.after(frame_interval, animate_frame)
            else:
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
    
    def _cancel_animation(self) -> None:
        """Cancel any pending animation."""
        if self._animation_id is not None:
            try:
                self._parent.after_cancel(self._animation_id)
            except Exception:
                pass
            self._animation_id = None
    
    def dismiss(self, callback: Optional[Callable] = None) -> None:
        """
        Dismiss the modal with animation.
        
        Args:
            callback: Function to call when dismiss completes
        """
        if self._is_dismissed:
            return
        
        self.animate_out(callback)
    
    @property
    def title(self) -> str:
        """Get the modal title."""
        return self._title
    
    @property
    def message(self) -> str:
        """Get the modal message."""
        return self._message
    
    @property
    def notification_type(self) -> NotificationType:
        """Get the notification type."""
        return self._notification_type
    
    @property
    def buttons(self) -> List[ButtonConfig]:
        """Get the button configurations."""
        return self._buttons
    
    @property
    def button_widgets(self) -> List[ctk.CTkButton]:
        """Get the button widgets (for testing)."""
        return self._button_widgets
    
    @property
    def is_dismissed(self) -> bool:
        """Check if the modal has been dismissed."""
        return self._is_dismissed
    
    @property
    def current_alpha(self) -> float:
        """Get the current animation alpha value."""
        return self._current_alpha
