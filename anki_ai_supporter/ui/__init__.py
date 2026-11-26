"""
PyQt6 / aqt UI components for Anki AI Supporter.
Provides:
  - UI/UX Pro Max Theme & Vector SVG Icon System (`theme.py`)
  - Dedicated Main Screen "Khung Box AI" — Deck Browser Embedded Box & Right-Side Dockable Quick Box (`quick_box.py`)
  - Zero-friction Quick Model Switcher, OAuth/BaseURL Settings Dialog (`settings_dialog.py`)
  - AI Deck Studio for bulk card generation with preview (`studio_dialog.py`)
  - Editor & Browser integration (`editor_integration.py`)
"""

from .theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_pointing_hand_cursors,
    apply_pro_max_stylesheet,
    get_inline_svg,
    get_palette,
    get_palette_tokens,
    get_pro_max_stylesheet,
    get_svg_icon,
    is_dark_mode,
)
from .quick_box import (
    AIQuickDockWidget,
    build_deck_browser_box_html,
    get_or_create_quick_dock,
    handle_deck_browser_js_message,
    setup_deck_browser_box,
    toggle_quick_dock,
)
try:
    from .settings_dialog import SettingsDialog, open_settings_dialog
    from .studio_dialog import StudioDialog, open_studio_dialog
    from .editor_integration import setup_editor_and_browser_hooks
except ImportError:
    SettingsDialog = None  # type: ignore
    open_settings_dialog = None  # type: ignore
    StudioDialog = None  # type: ignore
    open_studio_dialog = None  # type: ignore
    setup_editor_and_browser_hooks = None  # type: ignore

__all__ = [
    "DARK_PALETTE",
    "LIGHT_PALETTE",
    "is_dark_mode",
    "get_palette",
    "get_palette_tokens",
    "get_inline_svg",
    "get_svg_icon",
    "get_pro_max_stylesheet",
    "apply_pro_max_stylesheet",
    "apply_pointing_hand_cursors",
    "AIQuickDockWidget",
    "build_deck_browser_box_html",
    "handle_deck_browser_js_message",
    "setup_deck_browser_box",
    "get_or_create_quick_dock",
    "toggle_quick_dock",
    "SettingsDialog",
    "open_settings_dialog",
    "StudioDialog",
    "open_studio_dialog",
    "setup_editor_and_browser_hooks",
]
