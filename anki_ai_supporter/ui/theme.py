# -*- coding: utf-8 -*-
"""
UI/UX Pro Max Theme & Vector SVG Icon System for Anki AI Supporter.
Implements the design tokens from `design-system/anki-ai-supporter/MASTER.md`:
  - Adaptive Light & Dark Mode palettes (>= 4.5:1 text contrast ratio)
  - Primary Teal (#0D9488 light / #14B8A6 dark), Secondary (#14B8A6), Accent CTA Orange (#EA580C light / #F97316 dark)
  - Crisp Lucide/Heroicons vector SVG icon generator (QSvgRenderer with QPainter fallback)
  - 8px spacing grid, visible focus rings (#0D9488), PointingHandCursor, and zero layout-shifting hover states
"""

from __future__ import annotations

from typing import Any, Dict, Optional

try:
    from aqt import mw
    from aqt.qt import *
    _HAS_QT = True
except ImportError:
    mw = None
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
        _HAS_QT = True
    except ImportError:
        _HAS_QT = False

        class _HeadlessMeta(type):
            def __getattr__(cls, _name: str) -> Any:
                return _HeadlessStub()

        class _HeadlessStub(metaclass=_HeadlessMeta):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            def __call__(self, *args: Any, **kwargs: Any) -> "_HeadlessStub":
                return _HeadlessStub()

            def __getattr__(self, _name: str) -> Any:
                return _HeadlessStub()

            def __or__(self, _other: Any) -> "_HeadlessStub":
                return self

            def __int__(self) -> int:
                return 0

            def __float__(self) -> float:
                return 0.3

            def __str__(self) -> str:
                return ""

            def __bool__(self) -> bool:
                return False

            def strip(self) -> str:
                return ""

            def count(self) -> int:
                return 0

            def findChildren(self, *_args: Any, **_kwargs: Any) -> list:
                return []

            def isNull(self) -> bool:
                return False

            def pixmap(self, *args: Any, **kwargs: Any) -> "_HeadlessStub":
                return _HeadlessStub()

        QApplication = _HeadlessStub  # type: ignore
        QWidget = _HeadlessStub  # type: ignore
        QAbstractButton = _HeadlessStub  # type: ignore
        QComboBox = _HeadlessStub  # type: ignore
        QIcon = _HeadlessStub  # type: ignore
        QPixmap = _HeadlessStub  # type: ignore
        QPainter = _HeadlessStub  # type: ignore
        QColor = _HeadlessStub  # type: ignore
        QPen = _HeadlessStub  # type: ignore
        QCursor = _HeadlessStub  # type: ignore
        QPalette = _HeadlessStub  # type: ignore
        QByteArray = bytes  # type: ignore
        Qt = _HeadlessStub()  # type: ignore

try:
    from PyQt6.QtSvg import QSvgRenderer
except ImportError:
    try:
        from aqt.qt import QSvgRenderer  # type: ignore
    except ImportError:
        QSvgRenderer = None  # type: ignore


# ============================================================================
# 1. Color Palette Tokens (MASTER.md Light & Dark Mode)
# ============================================================================

LIGHT_PALETTE: Dict[str, str] = {
    "mode": "light",
    "primary": "#0F766E",
    "primary_hover": "#115E59",
    "on_primary": "#FFFFFF",
    "secondary": "#14B8A6",
    "on_secondary": "#0F172A",
    "accent": "#C2410C",
    "accent_hover": "#9A3412",
    "on_accent": "#FFFFFF",
    "background": "#F0FDFA",
    "surface": "#FFFFFF",
    "card": "#FFFFFF",
    "card_alt": "#F0FDFA",
    "foreground": "#134E4A",
    "card_foreground": "#134E4A",
    "muted": "#E8F1F4",
    "muted_foreground": "#475569",
    "border": "#99F6E4",
    "input_border": "#CBD5E1",
    "destructive": "#B91C1C",
    "destructive_bg": "#FEF2F2",
    "destructive_border": "#F87171",
    "on_destructive": "#FFFFFF",
    "success": "#059669",
    "success_bg": "#ECFDF5",
    "warning": "#D97706",
    "warning_bg": "#FFFBEB",
    "ring": "#0F766E",
    "ring_alpha": "rgba(15, 118, 110, 0.22)",
    "pill_bg": "#CCFBF1",
    "pill_fg": "#115E59",
}

DARK_PALETTE: Dict[str, str] = {
    "mode": "dark",
    "primary": "#14B8A6",
    "primary_hover": "#2DD4BF",
    "on_primary": "#0F172A",
    "secondary": "#14B8A6",
    "on_secondary": "#0F172A",
    "accent": "#F97316",
    "accent_hover": "#FB923C",
    "on_accent": "#0F172A",
    "background": "#0F172A",
    "surface": "#1E293B",
    "card": "#1E293B",
    "card_alt": "#0F172A",
    "foreground": "#F8FAFC",
    "card_foreground": "#F8FAFC",
    "muted": "#1E293B",
    "muted_foreground": "#94A3B8",
    "border": "#334155",
    "input_border": "#475569",
    "destructive": "#F87171",
    "destructive_bg": "#2D0A0E",
    "destructive_border": "#F87171",
    "on_destructive": "#0F172A",
    "success": "#10B981",
    "success_bg": "#064E3B",
    "warning": "#F59E0B",
    "warning_bg": "#451A03",
    "ring": "#14B8A6",
    "ring_alpha": "rgba(20, 184, 166, 0.28)",
    "pill_bg": "#134E4A",
    "pill_fg": "#CCFBF1",
}

SPACING_TOKENS: Dict[str, int] = {
    "xs": 4,
    "sm": 8,
    "md": 16,
    "lg": 24,
    "xl": 32,
}


def is_dark_mode() -> bool:
    """
    Detect whether Anki or the current Qt application is running in Dark / Night Mode.
    Checks:
      1. `aqt.theme.theme_manager.night_mode`
      2. `mw.pm.night_mode()` if available
      3. `QApplication.palette()` window background luminance (< 128)
    """
    try:
        from aqt.theme import theme_manager  # type: ignore

        nm = getattr(theme_manager, "night_mode", None)
        if isinstance(nm, bool):
            return nm
        if callable(nm):
            return bool(nm())
    except Exception:
        pass

    try:
        if mw is not None and hasattr(mw, "pm") and hasattr(mw.pm, "night_mode"):
            return bool(mw.pm.night_mode())
    except Exception:
        pass

    try:
        app = QApplication.instance()
        if app is not None and hasattr(app, "palette"):
            pal = app.palette()
            bg = pal.color(QPalette.ColorRole.Window)
            luminance = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
            return luminance < 128.0
    except Exception:
        pass

    return False


def get_palette(dark: Optional[bool] = None) -> Dict[str, str]:
    """Return the active Pro Max color token dictionary for Light or Dark mode."""
    use_dark = is_dark_mode() if dark is None else bool(dark)
    return dict(DARK_PALETTE if use_dark else LIGHT_PALETTE)


def get_palette_tokens(dark: Optional[bool] = None) -> Dict[str, str]:
    """Alias for get_palette() used by peer UI modules."""
    return get_palette(dark)


# ============================================================================
# 2. Crisp Vector SVG Icon System (Lucide / Heroicons)
# ============================================================================

# SVG inner path elements on a 24x24 viewBox
SVG_INNER_PATHS: Dict[str, str] = {
    "sparkles": (
        '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>'
        '<path d="M20 3v4"/><path d="M22 5h-4"/><path d="M4 17v2"/><path d="M5 18H3"/>'
    ),
    "bolt": '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
    "cpu": (
        '<rect width="16" height="16" x="4" y="4" rx="2"/>'
        '<rect width="6" height="6" x="9" y="9" rx="1"/>'
        '<path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/>'
        '<path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/>'
    ),
    "refresh": (
        '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/>'
        '<path d="M21 3v5h-5"/>'
        '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/>'
        '<path d="M8 16H3v5"/>'
    ),
    "settings": (
        '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "trash": (
        '<path d="M3 6h18"/>'
        '<path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
        '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>'
        '<line x1="10" x2="10" y1="11" y2="17"/>'
        '<line x1="14" x2="14" y1="11" y2="17"/>'
    ),
    "layers": (
        '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
        '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>'
        '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>'
    ),
    "globe": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
        '<path d="M2 12h20"/>'
    ),
    "key": (
        '<circle cx="7.5" cy="15.5" r="5.5"/>'
        '<path d="m21 2-9.6 9.6"/>'
        '<path d="m15.5 7.5 3 3L22 7l-3-3"/>'
    ),
    "send": (
        '<path d="m22 2-7 20-4-9-9-4Z"/>'
        '<path d="M22 2 11 13"/>'
    ),
    "panel_right": (
        '<rect width="18" height="18" x="3" y="3" rx="2"/>'
        '<path d="M15 3v18"/>'
    ),
    "book_open": (
        '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/>'
        '<path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>'
    ),
    "alert": (
        '<circle cx="12" cy="12" r="10"/>'
        '<line x1="12" x2="12" y1="8" y2="12"/>'
        '<line x1="12" x2="12.01" y1="16" y2="16"/>'
    ),
    "copy": (
        '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/>'
        '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>'
    ),
    "message": (
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'
    ),
    "stop": (
        '<rect width="12" height="12" x="6" y="6" rx="2"/>'
    ),
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
}


def get_inline_svg(name: str, color: str = "currentColor", size: int = 16) -> str:
    """
    Return an inline `<svg>...</svg>` markup string for HTML/Webview rendering
    (e.g., Anki's Deck Browser Embedded Khung Box AI).
    """
    inner = SVG_INNER_PATHS.get(name) or SVG_INNER_PATHS["sparkles"]
    stroke_color = color.strip() if color and color.strip() else "currentColor"
    px = max(10, int(size or 16))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{stroke_color}" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'style="vertical-align:middle;flex-shrink:0;">{inner}</svg>'
    )


def get_svg_icon(name: str, color: str = "", size: int = 18) -> QIcon:
    """
    Render a vector SVG icon into a crisp QIcon using PyQt6.QtSvg.QSvgRenderer,
    with a clean QPainter vector fallback if QtSvg is unavailable.
    """
    if not _HAS_QT:
        return QIcon()
    pal = get_palette()
    stroke_color = (color or pal["foreground"]).strip()
    px = max(12, int(size or 18))

    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)

    svg_str = get_inline_svg(name=name, color=stroke_color, size=px)

    if QSvgRenderer is not None:
        try:
            renderer = QSvgRenderer(QByteArray(svg_str.encode("utf-8")))
            if renderer.isValid():
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                renderer.render(painter)
                painter.end()
                return QIcon(pixmap)
        except Exception:
            pass

    # Clean QPainter geometric fallback if QtSvg is unavailable
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    qcolor = QColor(stroke_color)
    pen = QPen(qcolor)
    pen.setWidthF(max(1.6, px / 10.0))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    m = int(px * 0.2)
    w = px - 2 * m
    c = px // 2

    if name == "plus":
        painter.drawLine(c, m, c, px - m)
        painter.drawLine(m, c, px - m, c)
    elif name == "check":
        painter.drawLine(m, c, int(px * 0.44), px - m)
        painter.drawLine(int(px * 0.44), px - m, px - m, m)
    elif name in ("refresh", "globe"):
        painter.drawEllipse(m, m, w, w)
    elif name in ("bolt", "sparkles"):
        painter.drawLine(c, m, m + 2, c)
        painter.drawLine(m + 2, c, px - m - 2, c)
        painter.drawLine(px - m - 2, c, c, px - m)
    else:
        painter.drawRoundedRect(m, m, w, w, 3.0, 3.0)

    painter.end()
    return QIcon(pixmap)


# ============================================================================
# 3. Pro Max Qt Stylesheet & Cursor / Focus Enforcement
# ============================================================================

def get_pro_max_stylesheet(dark: Optional[bool] = None) -> str:
    """
    Generate the UI/UX Pro Max stylesheet adhering strictly to `MASTER.md`:
      - Primary Teal (#0D9488 light / #14B8A6 dark)
      - Accent CTA Orange (#EA580C light / #F97316 dark)
      - >= 4.5:1 foreground contrast (#134E4A on #FFFFFF/#F0FDFA in light, #F8FAFC on #0F172A/#1E293B in dark)
      - Visible 2px focus ring (#0D9488 / #14B8A6)
      - 8px spacing rhythm, flat design with clean borders
    """
    p = get_palette(dark)
    return f"""
    QWidget {{
        font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
        font-size: 13px;
        color: {p['foreground']};
    }}
    QDialog, QDockWidget {{
        background-color: {p['background']};
        color: {p['foreground']};
    }}
    QDockWidget::title {{
        background-color: {p['surface']};
        color: {p['foreground']};
        padding: 8px 12px;
        font-weight: 700;
        border-bottom: 1px solid {p['border']};
    }}
    QFrame#proMaxCard, QFrame#quickBar, QFrame#headerCard, QFrame#editorAiBox, QFrame#dockSection {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 0px;
    }}
    QFrame#oauthLinkCard {{
        background-color: {p['card_alt']};
        border: 1.5px solid {p['primary']};
        border-radius: 8px;
        padding: 0px;
    }}
    QFrame#errorBanner {{
        background-color: {p['destructive_bg']};
        border: 1px solid {p['destructive']};
        border-radius: 8px;
        padding: 0px;
    }}
    QFrame#statusBanner {{
        background-color: {p['card_alt']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 0px;
    }}
    QGroupBox {{
        background-color: {p['surface']};
        color: {p['foreground']};
        font-weight: 700;
        border: 1px solid {p['border']};
        border-radius: 10px;
        margin-top: 10px;
        padding: 12px 10px 10px 10px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {p['primary']};
        font-weight: 700;
    }}
    QLabel {{
        color: {p['foreground']};
    }}
    QLabel#mutedLabel {{
        color: {p['muted_foreground']};
    }}
    QLabel#pillBadge {{
        background-color: {p['pill_bg']};
        color: {p['pill_fg']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 4px 8px;
        font-weight: 600;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background-color: {p['surface']};
        color: {p['foreground']};
        border: 1px solid {p['input_border']};
        border-radius: 8px;
        padding: 4px 10px;
        selection-background-color: {p['primary']};
        selection-color: {p['on_primary']};
    }}
    QComboBox QLineEdit, QSpinBox QLineEdit, QDoubleSpinBox QLineEdit, QAbstractSpinBox QLineEdit {{
        background: transparent;
        border: none;
        padding: 0px;
        margin: 0px;
        min-height: 0px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
        border: 2px solid {p['ring']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p['card']};
        color: {p['card_foreground']};
        border: 1px solid {p['border']};
        selection-background-color: {p['primary']};
        selection-color: {p['on_primary']};
        outline: none;
        padding: 4px;
    }}
    QPushButton {{
        background-color: {p['surface']};
        color: {p['foreground']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {p['card_alt']};
        border-color: {p['primary']};
    }}
    QPushButton:focus {{
        border: 2px solid {p['ring']};
    }}
    QPushButton:disabled {{
        color: {p['muted_foreground']};
        background-color: {p['muted']};
        border-color: {p['input_border']};
    }}
    QPushButton#ctaBtn, QPushButton#generateBtn {{
        background-color: {p['accent']};
        color: {p['on_accent']};
        border: 1px solid {p['accent']};
        font-weight: 700;
        padding: 8px 16px;
    }}
    QPushButton#ctaBtn:hover, QPushButton#generateBtn:hover {{
        background-color: {p['accent_hover']};
        border-color: {p['accent_hover']};
    }}
    QPushButton#primaryTealBtn, QPushButton#importBtn {{
        background-color: {p['primary']};
        color: {p['on_primary']};
        border: 1px solid {p['primary']};
        font-weight: 700;
        padding: 8px 16px;
    }}
    QPushButton#primaryTealBtn:hover, QPushButton#importBtn:hover {{
        background-color: {p['primary_hover']};
        border-color: {p['primary_hover']};
    }}
    QPushButton#secondaryTealBtn {{
        background-color: transparent;
        color: {p['primary']};
        border: 2px solid {p['primary']};
        font-weight: 600;
        padding: 6px 14px;
    }}
    QPushButton#secondaryTealBtn:hover {{
        background-color: {p['card_alt']};
    }}
    QPushButton#destructiveBtn {{
        background-color: transparent;
        color: {p['destructive']};
        border: 1.5px solid {p['destructive']};
        font-weight: 600;
    }}
    QPushButton#destructiveBtn:hover {{
        background-color: {p['destructive_bg']};
    }}
    QPushButton#modeTabBtn {{
        background-color: {p['card_alt']};
        color: {p['muted_foreground']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 4px 10px;
        font-weight: 600;
    }}
    QPushButton#modeTabBtn:hover {{
        color: {p['foreground']};
        border-color: {p['primary']};
    }}
    QPushButton#modeTabBtn:checked {{
        background-color: {p['primary']};
        color: {p['on_primary']};
        border: 1px solid {p['primary']};
        font-weight: 700;
    }}
    QTextBrowser#lookupChatHistory {{
        background-color: {p['card']};
        color: {p['foreground']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 6px;
    }}
    QPushButton#ctaBtn:disabled, QPushButton#generateBtn:disabled,
    QPushButton#primaryTealBtn:disabled, QPushButton#importBtn:disabled,
    QPushButton#secondaryTealBtn:disabled, QPushButton#destructiveBtn:disabled {{
        color: {p['muted_foreground']};
        background-color: {p['muted']};
        border-color: {p['input_border']};
    }}
    QTableWidget {{
        background-color: {p['surface']};
        alternate-background-color: {p['card_alt']};
        color: {p['foreground']};
        gridline-color: {p['border']};
        border: 1px solid {p['border']};
        border-radius: 8px;
    }}
    QHeaderView::section {{
        background-color: {p['card_alt']};
        color: {p['foreground']};
        font-weight: 700;
        padding: 6px 8px;
        border: none;
        border-bottom: 1px solid {p['border']};
        border-right: 1px solid {p['border']};
    }}
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    """


def apply_pointing_hand_cursors(widget: QWidget) -> None:
    """
    Ensure every clickable control (QPushButton, QToolButton, QComboBox, QCheckBox, QRadioButton)
    under `widget` uses `Qt.CursorShape.PointingHandCursor` and visible focus policy.
    """
    if widget is None:
        return

    clickable_types = (QAbstractButton, QComboBox)
    if isinstance(widget, clickable_types):
        try:
            widget.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        except Exception:
            pass

    try:
        for child in widget.findChildren(QWidget):
            if isinstance(child, clickable_types):
                try:
                    child.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                    if child.focusPolicy() == Qt.FocusPolicy.NoFocus:
                        child.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                except Exception:
                    pass
    except Exception:
        pass


def apply_pro_max_stylesheet(widget: QWidget, dark: Optional[bool] = None) -> None:
    """
    Apply the UI/UX Pro Max stylesheet and PointingHandCursor accessibility rules
    to a dialog, dock widget, or panel.
    """
    if widget is None:
        return
    widget.setStyleSheet(get_pro_max_stylesheet(dark))
    apply_pointing_hand_cursors(widget)
