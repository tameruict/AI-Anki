"""
Compact Settings Dialog for Anki AI Supporter (EGM v2.1 — Zero-Lag Models & Copy-Paste Isolated OAuth).
- Zero-lag (0ms) tab switching: populates cached models immediately and fetches live models asynchronously.
- Copy-Paste OAuth Login Link UI (never auto-opens external browser; supports loopback or manual callback paste).
- Strictly isolated OAuth sessions stored ONLY in `anki_ai_supporter/user_files/oauth_vault.json`.
- Default Deck & Card Rich Rule toggle (`Ảnh minh họa + Ví dụ + Voice phát âm`).
"""

from __future__ import annotations

import atexit
import traceback
import weakref
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

try:
    from aqt import mw
    from aqt.qt import *
    from aqt.utils import showInfo, showWarning, tooltip
except ImportError:
    mw = None
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
    except ImportError:

        class _HeadlessClipboard:
            _text: str = ""

            def setText(self, val: Any) -> None:
                self._text = str(val or "")

            def text(self) -> str:
                return self._text

        _SHARED_HEADLESS_CLIPBOARD = _HeadlessClipboard()

        class _HeadlessQtMeta(type):
            def __getattr__(cls, name: str) -> Any:
                if name == "clipboard":
                    return lambda *_a, **_kw: _SHARED_HEADLESS_CLIPBOARD
                if name == "instance":
                    return lambda *_a, **_kw: None
                return _HeadlessQtStub()

        class _HeadlessQtStub(metaclass=_HeadlessQtMeta):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self._text: str = str(args[0]) if args and isinstance(args[0], str) else ""
                self._placeholder: str = ""
                self._checked: bool = False
                self._visible: bool = True
                self._enabled: bool = True
                self._read_only: bool = False
                self._items: List[tuple[str, Any]] = []
                self._current_idx: int = -1
                self._value: Any = 0.3
                self._line_edit: Optional["_HeadlessQtStub"] = None
                self._single_shot: bool = False
                self._interval: int = 0

            def __call__(self, *args: Any, **kwargs: Any) -> "_HeadlessQtStub":
                return _HeadlessQtStub(*args, **kwargs)

            def __getattr__(self, _name: str) -> Any:
                return _HeadlessQtStub()

            def __or__(self, _other: Any) -> "_HeadlessQtStub":
                return self

            def __lt__(self, _other: Any) -> bool:
                return False

            def __le__(self, _other: Any) -> bool:
                return True

            def __gt__(self, _other: Any) -> bool:
                return True

            def __ge__(self, _other: Any) -> bool:
                return True

            def __int__(self) -> int:
                return 0

            def __float__(self) -> float:
                try:
                    return float(self._value)
                except Exception:
                    return 0.3

            def __str__(self) -> str:
                return self._text

            def __bool__(self) -> bool:
                return False

            def strip(self) -> str:
                return self._text.strip()

            # Stateful QWidget / QLineEdit / QComboBox / QCheckBox / QTimer helpers for headless tests
            def setText(self, val: Any) -> None:
                self._text = str(val or "")

            def text(self) -> str:
                return self._text

            def setPlainText(self, val: Any) -> None:
                self._text = str(val or "")

            def toPlainText(self) -> str:
                return self._text

            def setPlaceholderText(self, val: Any) -> None:
                self._placeholder = str(val or "")

            def placeholderText(self) -> str:
                return self._placeholder

            def setReadOnly(self, val: Any) -> None:
                self._read_only = bool(val)

            def isReadOnly(self) -> bool:
                return self._read_only

            def lineEdit(self) -> "_HeadlessQtStub":
                if self._line_edit is None:
                    self._line_edit = _HeadlessQtStub()
                return self._line_edit

            def clear(self) -> None:
                self._items = []
                self._current_idx = -1
                self._text = ""

            def addItem(self, *args: Any) -> None:
                if len(args) >= 2 and not isinstance(args[0], str):
                    label = str(args[1] or "")
                    data = args[2] if len(args) >= 3 else None
                elif len(args) >= 1:
                    label = str(args[0] if isinstance(args[0], str) else getattr(args[0], "_text", ""))
                    data = args[1] if len(args) >= 2 else None
                else:
                    label, data = "", None
                self._items.append((label, data))
                if self._current_idx < 0:
                    self._current_idx = 0
                    self._text = label

            def addItems(self, labels: Any) -> None:
                for lbl in labels or []:
                    self.addItem(str(lbl))

            def count(self) -> int:
                return len(self._items)

            def currentIndex(self) -> int:
                return max(0, self._current_idx) if self._items else -1

            def setCurrentIndex(self, idx: int) -> None:
                i = int(idx)
                if 0 <= i < len(self._items):
                    self._current_idx = i
                    self._text = self._items[i][0]

            def setCurrentText(self, val: Any) -> None:
                txt = str(val or "")
                self._text = txt
                for idx, (lbl, _) in enumerate(self._items):
                    if lbl == txt:
                        self._current_idx = idx
                        break

            def setEditText(self, val: Any) -> None:
                self._text = str(val or "")

            def currentText(self) -> str:
                return self._text

            def currentData(self) -> Any:
                if 0 <= self._current_idx < len(self._items):
                    return self._items[self._current_idx][1]
                return None

            def itemText(self, idx: int) -> str:
                i = int(idx)
                return self._items[i][0] if 0 <= i < len(self._items) else ""

            def itemData(self, idx: int) -> Any:
                i = int(idx)
                return self._items[i][1] if 0 <= i < len(self._items) else None

            def setChecked(self, val: Any) -> None:
                self._checked = bool(val)

            def isChecked(self) -> bool:
                return self._checked

            def setVisible(self, val: Any) -> None:
                self._visible = bool(val)

            def isVisible(self) -> bool:
                return self._visible

            def hide(self) -> None:
                self._visible = False

            def show(self) -> None:
                self._visible = True

            def setEnabled(self, val: Any) -> None:
                self._enabled = bool(val)

            def isEnabled(self) -> bool:
                return self._enabled

            def setValue(self, val: Any) -> None:
                self._value = val

            def value(self) -> Any:
                return self._value

            def setSingleShot(self, val: Any) -> None:
                self._single_shot = bool(val)

            def setInterval(self, ms: int) -> None:
                self._interval = int(ms)

            def start(self, *_args: Any) -> None:
                pass

            def stop(self) -> None:
                pass

            def isRunning(self) -> bool:
                return False

            def wait(self, *_args: Any) -> bool:
                return True

            def setSizeAdjustPolicy(self, *_args: Any) -> None:
                pass

            def setMinimumContentsLength(self, *_args: Any) -> None:
                pass

            def setMinimumHeight(self, *_args: Any) -> None:
                pass

            def setMinimumWidth(self, *_args: Any) -> None:
                pass

            def setSizePolicy(self, *_args: Any) -> None:
                pass

            def setTabIcon(self, *_args: Any) -> None:
                pass

            def view(self) -> "_HeadlessQtStub":
                return _HeadlessQtStub()

            def layout(self) -> "_HeadlessQtStub":
                return _HeadlessQtStub()

            def activate(self) -> None:
                pass

            def sizeHint(self) -> "_HeadlessQtStub":
                return _HeadlessQtStub()

            def minimumSizeHint(self) -> "_HeadlessQtStub":
                return _HeadlessQtStub()

            def height(self) -> int:
                return 0

            def width(self) -> int:
                return 0

            def resize(self, *_args: Any) -> None:
                pass

        QObject = _HeadlessQtStub  # type: ignore
        QThread = _HeadlessQtStub  # type: ignore
        QTimer = _HeadlessQtStub  # type: ignore
        QWidget = _HeadlessQtStub  # type: ignore
        QDialog = _HeadlessQtStub  # type: ignore
        QFrame = _HeadlessQtStub  # type: ignore
        QLabel = _HeadlessQtStub  # type: ignore
        QPushButton = _HeadlessQtStub  # type: ignore
        QCheckBox = _HeadlessQtStub  # type: ignore
        QComboBox = _HeadlessQtStub  # type: ignore
        QLineEdit = _HeadlessQtStub  # type: ignore
        QSpinBox = _HeadlessQtStub  # type: ignore
        QDoubleSpinBox = _HeadlessQtStub  # type: ignore
        QTabWidget = _HeadlessQtStub  # type: ignore
        QTabBar = _HeadlessQtStub  # type: ignore
        QGroupBox = _HeadlessQtStub  # type: ignore
        QListWidget = _HeadlessQtStub  # type: ignore
        QListWidgetItem = _HeadlessQtStub  # type: ignore
        QVBoxLayout = _HeadlessQtStub  # type: ignore
        QHBoxLayout = _HeadlessQtStub  # type: ignore
        QGridLayout = _HeadlessQtStub  # type: ignore
        QSizePolicy = _HeadlessQtStub  # type: ignore
        QAbstractButton = _HeadlessQtStub  # type: ignore
        QApplication = _HeadlessQtStub  # type: ignore
        QPalette = _HeadlessQtStub  # type: ignore
        QIcon = _HeadlessQtStub  # type: ignore
        QPixmap = _HeadlessQtStub  # type: ignore
        QPainter = _HeadlessQtStub  # type: ignore
        QPen = _HeadlessQtStub  # type: ignore
        QColor = _HeadlessQtStub  # type: ignore
        QMessageBox = _HeadlessQtStub()  # type: ignore
        Qt = _HeadlessQtStub()  # type: ignore
        QByteArray = bytes  # type: ignore

        def pyqtSignal(*_a: Any, **_kw: Any) -> Any:  # type: ignore
            return _HeadlessQtStub()

    def tooltip(msg: str, parent: Any = None) -> None:
        print(f"[Tooltip] {msg}")

    def showInfo(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Info] {title}: {msg}")

    def showWarning(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Warning] {title}: {msg}")


from ..ai_client import AIClient
from ..config_manager import ConfigManager
from ..i18n import (
    CARD_LANGUAGE_PRESETS,
    UI_LANGUAGES,
    get_provider_display_name,
    get_provider_labels,
    get_ui_language,
    normalize_ui_language,
    notify_ui_language_changed,
    qt_escape_amp,
    tr,
)
from ..oauth_providers import OAuthManager
from .theme import (
    apply_pointing_hand_cursors,
    apply_pro_max_stylesheet,
    get_palette_tokens,
    get_svg_icon,
    is_dark_mode,
)

PROVIDER_LABELS = get_provider_labels("en")

MODEL_INPUT_PLACEHOLDER = tr("model_input_placeholder", "en")

_GLOBAL_BG_WORKERS: List[QThread] = []


def _cleanup_global_bg_workers() -> None:
    """Ensure no background QThread is destroyed while running at interpreter shutdown."""
    for worker in list(_GLOBAL_BG_WORKERS):
        try:
            if worker is not None and worker.isRunning():
                worker.wait(1500)
        except Exception:
            pass
    _GLOBAL_BG_WORKERS.clear()


atexit.register(_cleanup_global_bg_workers)


def is_legacy_fake_model(model_name: str) -> bool:
    """Return True if `model_name` is empty or a legacy guessed placeholder (`*-sol` / `*-astra`)."""
    low = str(model_name or "").strip().lower()
    return not low or low.endswith("-sol") or low.endswith("-astra")


def normalize_model_list(raw_models: Any) -> List[str]:
    """Deduplicate and sanitize model IDs returned by cached or live provider queries."""
    out: List[str] = []
    seen: set[str] = set()
    for item in raw_models or []:
        m_id = ""
        if isinstance(item, str):
            m_id = item.strip()
        elif isinstance(item, dict):
            m_id = str(
                item.get("id") or item.get("slug") or item.get("model") or item.get("name") or ""
            ).strip()
        if m_id and not is_legacy_fake_model(m_id) and m_id not in seen:
            seen.add(m_id)
            out.append(m_id)
    return out


def get_cached_models_instant(provider: str, ai_client: Any = None) -> List[str]:
    """
    0ms non-blocking lookup of cached models for `provider` (ZERO network I/O).
    Never returns fake fallback models.
    """
    target = ai_client if ai_client is not None else AIClient
    try:
        if hasattr(target, "get_cached_models"):
            return normalize_model_list(target.get_cached_models(provider))
        if hasattr(AIClient, "get_cached_models"):
            return normalize_model_list(AIClient.get_cached_models(provider))
        if hasattr(ConfigManager, "get_cached_models"):
            return normalize_model_list(ConfigManager.get_cached_models(provider))
        return normalize_model_list(AIClient.list_models(provider, live=False))
    except TypeError:
        return []
    except Exception:
        return []


def fetch_models_live_sync(
    provider: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: int = 8,
    ai_client: Any = None,
) -> List[str]:
    """Live HTTP model discovery meant ONLY to run inside `AsyncTaskWorker`."""
    target = ai_client if ai_client is not None else AIClient
    if hasattr(target, "fetch_models_live"):
        raw = target.fetch_models_live(
            provider, base_url=base_url, api_key=api_key, timeout=timeout
        )
        return normalize_model_list(raw)
    if hasattr(AIClient, "fetch_models_live"):
        raw = AIClient.fetch_models_live(
            provider, base_url=base_url, api_key=api_key, timeout=timeout
        )
        return normalize_model_list(raw)
    raw = AIClient.list_models(provider, base_url=base_url, api_key=api_key, live=True)
    return normalize_model_list(raw)


def get_default_card_rules_safe(config_mgr: Any = None) -> Dict[str, bool]:
    """Safely read `default_card_rules` with rich + Chinese Pinyin defaults enabled."""
    defaults = {
        "include_image": True,
        "include_example": True,
        "include_audio": True,
        "include_example_audio": True,
        "auto_apply_on_new_deck": True,
        "chinese_auto_pinyin": True,
        "chinese_include_hanviet": True,
    }
    try:
        target = config_mgr if config_mgr is not None else ConfigManager
        if hasattr(target, "get_default_card_rules"):
            raw = target.get_default_card_rules()
            if isinstance(raw, dict):
                merged = dict(defaults)
                for k in defaults:
                    if k in raw:
                        merged[k] = bool(raw[k])
                return merged
        if hasattr(ConfigManager, "get_default_card_rules"):
            raw = ConfigManager.get_default_card_rules()
            if isinstance(raw, dict):
                merged = dict(defaults)
                for k in defaults:
                    if k in raw:
                        merged[k] = bool(raw[k])
                return merged
        cfg = target.get_config() if hasattr(target, "get_config") else ConfigManager.get_config()
        if isinstance(cfg, dict) and isinstance(cfg.get("default_card_rules"), dict):
            merged = dict(defaults)
            for k in defaults:
                if k in cfg["default_card_rules"]:
                    merged[k] = bool(cfg["default_card_rules"][k])
            return merged
    except Exception:
        pass
    return defaults


def set_default_card_rules_safe(rules: Dict[str, Any], config_mgr: Any = None) -> Dict[str, Any]:
    """Safely persist `default_card_rules` via `ConfigManager`."""
    clean = {
        "include_image": bool(rules.get("include_image", True)),
        "include_example": bool(rules.get("include_example", True)),
        "include_audio": bool(rules.get("include_audio", True)),
        "include_example_audio": bool(rules.get("include_example_audio", True)),
        "auto_apply_on_new_deck": bool(rules.get("auto_apply_on_new_deck", True)),
        "chinese_auto_pinyin": bool(rules.get("chinese_auto_pinyin", True)),
        "chinese_include_hanviet": bool(rules.get("chinese_include_hanviet", True)),
    }
    try:
        target = config_mgr if config_mgr is not None else ConfigManager
        if hasattr(target, "set_default_card_rules"):
            target.set_default_card_rules(clean)
            return clean
        if hasattr(ConfigManager, "set_default_card_rules"):
            ConfigManager.set_default_card_rules(clean)
            return clean
        if hasattr(target, "update_config"):
            target.update_config({"default_card_rules": clean})
    except Exception:
        pass
    return clean


def is_worker_running(worker: Optional[QThread]) -> bool:
    """Safely check if a QThread worker is currently running, returning False if C++ object was deleted."""
    if worker is None:
        return False
    try:
        return bool(worker.isRunning())
    except RuntimeError:
        return False


def register_bg_worker(worker: QThread, owner_list: Optional[List[QThread]] = None) -> QThread:
    """
    Track `worker` in both `owner_list` and `_GLOBAL_BG_WORKERS` until `finished`
    so PyQt6 never aborts with `QThread: Destroyed while thread is still running`.
    Do not call `worker.deleteLater()` here, as callers may still hold Python attribute
    references (e.g. `self._active_worker`) and check `worker.isRunning()`.
    """
    if owner_list is not None and worker not in owner_list:
        owner_list.append(worker)
    if worker not in _GLOBAL_BG_WORKERS:
        _GLOBAL_BG_WORKERS.append(worker)

    def _cleanup() -> None:
        if owner_list is not None and worker in owner_list:
            try:
                owner_list.remove(worker)
            except ValueError:
                pass
        if worker in _GLOBAL_BG_WORKERS:
            try:
                _GLOBAL_BG_WORKERS.remove(worker)
            except ValueError:
                pass

    try:
        worker.finished.connect(_cleanup)
    except Exception:
        pass
    return worker


def build_pro_max_dialog_qss(tokens: Optional[Dict[str, str]] = None) -> str:
    t = tokens or get_palette_tokens()
    return f"""
        QDialog {{
            background-color: {t['background']};
            color: {t['foreground']};
            font-family: 'Inter', 'Segoe UI', -apple-system, sans-serif;
            font-size: 12.5px;
        }}
        QLabel, QCheckBox {{
            color: {t['foreground']};
        }}
        QCheckBox {{
            spacing: 6px;
            font-size: 12px;
        }}
        QFrame#quickBar, QFrame#headerCard {{
            background-color: {t['card']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 0px;
        }}
        QFrame#oauthLinkCard {{
            background-color: {t.get('card_alt', t['card'])};
            border: 1.5px solid {t['primary']};
            border-radius: 8px;
            padding: 0px;
        }}
        QFrame#errorBanner {{
            background-color: {t.get('destructive_bg', '#FEF2F2')};
            border: 1.5px solid {t['destructive']};
            border-radius: 8px;
            padding: 0px;
        }}
        QFrame#errorBanner QLabel {{
            color: {t['destructive']};
            font-weight: 600;
        }}
        QGroupBox {{
            background-color: {t['card']};
            color: {t['card_foreground']};
            font-weight: 600;
            border: 1px solid {t['border']};
            border-radius: 8px;
            margin-top: 8px;
            padding: 10px 8px 6px 8px;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px;
            color: {t['primary']};
        }}
        QTabWidget::pane {{
            background-color: {t['card']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 4px;
        }}
        QTabBar::tab {{
            background-color: {t['muted']};
            color: {t['muted_foreground']};
            border: 1px solid {t['border']};
            border-bottom: none;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            padding: 6px 12px;
            margin-right: 4px;
            font-weight: 600;
        }}
        QTabBar::tab:selected {{
            background-color: {t['primary']};
            color: {t.get('on_primary', '#FFFFFF')};
            border-color: {t['primary']};
        }}
        QPushButton {{
            background-color: {t['card']};
            color: {t['primary']};
            border: 1.5px solid {t['primary']};
            border-radius: 6px;
            padding: 4px 12px;
            font-weight: 600;
        }}
        QPushButton:hover {{
            background-color: {t['muted']};
        }}
        QPushButton:focus {{
            border: 2px solid {t['ring']};
        }}
        QPushButton:disabled {{
            background-color: {t['muted']};
            color: {t['muted_foreground']};
            border-color: {t['input_border']};
        }}
        QPushButton#ctaBtn, QPushButton#generateBtn, QPushButton#primaryBtn {{
            background-color: {t['accent']};
            color: {t.get('on_accent', '#FFFFFF')};
            border: 1.5px solid {t['accent']};
            font-weight: 700;
        }}
        QPushButton#ctaBtn:hover, QPushButton#generateBtn:hover, QPushButton#primaryBtn:hover {{
            background-color: {t.get('accent_hover', '#9A3412')};
            border-color: {t.get('accent_hover', '#9A3412')};
        }}
        QPushButton#tealPrimaryBtn, QPushButton#importBtn, QPushButton#successBtn {{
            background-color: {t['primary']};
            color: {t.get('on_primary', '#FFFFFF')};
            border: 1.5px solid {t['primary']};
            font-weight: 700;
        }}
        QPushButton#tealPrimaryBtn:hover, QPushButton#importBtn:hover, QPushButton#successBtn:hover {{
            background-color: {t.get('primary_hover', '#115E59')};
            border-color: {t.get('primary_hover', '#115E59')};
        }}
        QPushButton#destructiveBtn {{
            background-color: transparent;
            color: {t['destructive']};
            border: 1.5px solid {t['destructive']};
            font-weight: 600;
        }}
        QPushButton#destructiveBtn:hover {{
            background-color: {t.get('destructive_bg', '#FEF2F2')};
        }}
        QPushButton#modeTabBtn {{
            background-color: {t.get('card_alt', t['muted'])};
            color: {t['muted_foreground']};
            border: 1px solid {t['border']};
            border-radius: 6px;
            padding: 4px 12px;
            font-weight: 600;
        }}
        QPushButton#modeTabBtn:hover {{
            color: {t['foreground']};
            border-color: {t['primary']};
        }}
        QPushButton#modeTabBtn:checked {{
            background-color: {t['primary']};
            color: {t.get('on_primary', '#FFFFFF')};
            border: 1.5px solid {t['primary']};
            font-weight: 700;
        }}
        QPushButton#ctaBtn:disabled, QPushButton#generateBtn:disabled, QPushButton#primaryBtn:disabled,
        QPushButton#tealPrimaryBtn:disabled, QPushButton#importBtn:disabled, QPushButton#successBtn:disabled,
        QPushButton#destructiveBtn:disabled {{
            background-color: {t['muted']};
            color: {t['muted_foreground']};
            border-color: {t['input_border']};
        }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QTextBrowser, QListWidget, QTableWidget {{
            background-color: {t['card']};
            color: {t['card_foreground']};
            border: 1px solid {t['border']};
            border-radius: 6px;
            padding: 3px 8px;
        }}
        QComboBox QLineEdit, QSpinBox QLineEdit, QDoubleSpinBox QLineEdit, QAbstractSpinBox QLineEdit {{
            background: transparent;
            border: none;
            padding: 0px;
            margin: 0px;
            min-height: 0px;
        }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus, QTextBrowser:focus, QListWidget:focus, QTableWidget:focus {{
            border: 2px solid {t['ring']};
        }}
        QComboBox QAbstractItemView {{
            background-color: {t['card']};
            color: {t['card_foreground']};
            border: 1px solid {t['border']};
            selection-background-color: {t['primary']};
            selection-color: {t.get('on_primary', '#FFFFFF')};
            outline: none;
            padding: 4px;
        }}
        QListWidget::item {{
            padding: 4px 6px;
            border-radius: 4px;
        }}
        QListWidget::item:selected {{
            background-color: {t['primary']};
            color: {t.get('on_primary', '#FFFFFF')};
        }}
    """


class AsyncTaskWorker(QThread):
    """Generic background QThread worker so Anki's UI never blocks on OAuth or HTTP calls."""

    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QObject] = None) -> None:
        # Never attach a transient QWidget parent that might be destroyed while thread runs
        super().__init__(None)
        self._fn = fn
        self.was_interrupted: bool = False

    def isRunning(self) -> bool:  # type: ignore[override]
        try:
            return bool(super().isRunning())
        except RuntimeError:
            return False

    def run(self) -> None:
        try:
            result = self._fn()
            self.succeeded.emit(result)
        except InterruptedError as exc:
            self.was_interrupted = True
            self.failed.emit(str(exc) or tr("err_oauth_cancelled"))
        except Exception as exc:
            err_msg = f"{exc}\n{traceback.format_exc()}"
            self.failed.emit(str(exc) or err_msg)


class SettingsDialog(QDialog):
    """Compact 3-tab configuration dialog with 0ms tab switching & Copy-Paste isolated OAuth."""

    settings_saved = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ui_lang = get_ui_language()
        self.setWindowTitle(tr("settings_title", self._ui_lang))
        self.setMinimumSize(620, 540)
        self.resize(660, 600)

        self.config_mgr = ConfigManager()
        self.oauth_mgr = OAuthManager(self.config_mgr)
        self.ai_client = AIClient(self.config_mgr, self.oauth_mgr)

        self._active_worker: Optional[AsyncTaskWorker] = None
        self._bg_workers: List[QThread] = []
        self._oauth_sessions: Dict[str, Any] = {}
        self._model_fetch_seq: int = 0
        self._is_closing: bool = False
        self._last_populated_provider: Optional[str] = None
        self._tab_icon_names: List[str] = ["sparkles", "cpu", "globe"]
        self._tokens = get_palette_tokens()

        self._custom_url_debounce_timer = QTimer(self)
        self._custom_url_debounce_timer.setSingleShot(True)
        self._custom_url_debounce_timer.setInterval(550)
        self._custom_url_debounce_timer.timeout.connect(self._on_custom_url_debounced)

        self._setup_styles()
        self._build_ui()
        apply_pointing_hand_cursors(self)
        self._load_current_state()

    def _setup_styles(self) -> None:
        self._tokens = get_palette_tokens()
        self.setStyleSheet(build_pro_max_dialog_qss(self._tokens))

    def _configure_compact_combo(
        self,
        combo: QComboBox,
        min_chars: int = 14,
        popup_min_width: int = 320,
        min_height: int = 30,
    ) -> None:
        try:
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(min_chars)
            combo.setMinimumHeight(min_height)
            view = combo.view()
            if view is not None:
                view.setMinimumWidth(popup_min_width)
        except Exception:
            pass

    def _update_tab_icons(self) -> None:
        t = self._tokens
        try:
            cur_idx = int(self.tabs.currentIndex())
        except Exception:
            cur_idx = 0
        for i, icon_name in enumerate(self._tab_icon_names):
            if i >= self.tabs.count():
                break
            color = t["on_primary"] if i == cur_idx else t["muted_foreground"]
            self.tabs.setTabIcon(i, get_svg_icon(icon_name, color, 15))

    def _sync_dialog_geometry(self) -> None:
        try:
            for i in range(self.tabs.count()):
                tab_w = self.tabs.widget(i)
                if tab_w is not None and tab_w.layout() is not None:
                    tab_w.layout().activate()
            if self.layout() is not None:
                self.layout().activate()
            hint = self.sizeHint()
            needed_h = int(hint.height()) if hint is not None else 0
            cur_h = int(self.height())
            cur_w = int(self.width())
            if needed_h > cur_h:
                self.resize(max(cur_w, 640), min(760, needed_h + 8))
        except Exception:
            pass

    def _build_ui(self) -> None:
        t = self._tokens
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(6)
        root_layout.setContentsMargins(12, 12, 12, 12)

        # Focusable Top Error Banner (hidden by default)
        self.error_banner = QFrame()
        self.error_banner.setObjectName("errorBanner")
        self.error_banner.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.error_banner.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        err_layout = QHBoxLayout(self.error_banner)
        err_layout.setContentsMargins(10, 6, 10, 6)
        err_layout.setSpacing(6)

        self.error_banner_label = QLabel("")
        self.error_banner_label.setWordWrap(True)
        err_layout.addWidget(self.error_banner_label, 1)

        self.error_dismiss_btn = QPushButton(qt_escape_amp(tr("close_btn", self._ui_lang)))
        self.error_dismiss_btn.setObjectName("destructiveBtn")
        self.error_dismiss_btn.setMinimumHeight(30)
        self.error_dismiss_btn.clicked.connect(self.hide_error_banner)
        err_layout.addWidget(self.error_dismiss_btn)
        self.error_banner.setVisible(False)
        root_layout.addWidget(self.error_banner)

        # Active Provider Selector bar
        provider_bar = QHBoxLayout()
        provider_bar.setSpacing(6)
        self.provider_active_label = QLabel(tr("provider_active_label", self._ui_lang))
        provider_bar.addWidget(self.provider_active_label)
        self.provider_combo = QComboBox()
        self._configure_compact_combo(self.provider_combo, min_chars=14, popup_min_width=320, min_height=30)
        provider_icons = ["sparkles", "cpu", "globe"]
        for idx, (key, label) in enumerate(get_provider_labels(self._ui_lang)):
            icon_name = provider_icons[idx] if idx < len(provider_icons) else "cpu"
            self.provider_combo.addItem(get_svg_icon(icon_name, t["primary"], 15), label, key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_combo_changed)
        provider_bar.addWidget(self.provider_combo, 1)
        root_layout.addLayout(provider_bar)

        # 3 Compact Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(
            self._build_antigravity_tab(),
            get_svg_icon("sparkles", t["on_primary"], 15),
            qt_escape_amp(tr("tab_antigravity", self._ui_lang)),
        )
        self.tabs.addTab(
            self._build_codex_tab(),
            get_svg_icon("cpu", t["muted_foreground"], 15),
            qt_escape_amp(tr("tab_codex", self._ui_lang)),
        )
        self.tabs.addTab(
            self._build_custom_url_tab(),
            get_svg_icon("globe", t["muted_foreground"], 15),
            qt_escape_amp(tr("tab_custom_url", self._ui_lang)),
        )
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._update_tab_icons()
        root_layout.addWidget(self.tabs, 1)

        # Compact Model, Language & Default Rich Card Rule group
        self.model_group = QGroupBox(qt_escape_amp(tr("model_group_title", self._ui_lang)))
        model_layout = QGridLayout(self.model_group)
        model_layout.setSpacing(6)
        model_layout.setColumnStretch(1, 1)

        self.model_label = QLabel(tr("model_label", self._ui_lang))
        model_layout.addWidget(self.model_label, 0, 0)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._configure_compact_combo(self.model_combo, min_chars=14, popup_min_width=320, min_height=30)
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", self._ui_lang))
            self.model_combo.lineEdit().textChanged.connect(self._validate_inline_inputs)
        model_layout.addWidget(self.model_combo, 0, 1)

        self.refresh_models_btn = QPushButton(qt_escape_amp(tr("refresh_btn", self._ui_lang)))
        self.refresh_models_btn.setMinimumHeight(30)
        self.refresh_models_btn.setIcon(get_svg_icon("refresh", t["primary"], 14))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", self._ui_lang))
        self.refresh_models_btn.clicked.connect(self._on_refresh_models)
        model_layout.addWidget(self.refresh_models_btn, 0, 2)

        self.card_lang_label = QLabel(tr("card_lang_label", self._ui_lang))
        model_layout.addWidget(self.card_lang_label, 1, 0)
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        self._configure_compact_combo(self.lang_combo, min_chars=14, popup_min_width=320, min_height=30)
        self.lang_combo.addItems(list(CARD_LANGUAGE_PRESETS))
        model_layout.addWidget(self.lang_combo, 1, 1)

        temp_box = QHBoxLayout()
        temp_box.setSpacing(4)
        self.temp_label = QLabel(tr("temp_label", self._ui_lang))
        temp_box.addWidget(self.temp_label)
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setMinimumHeight(30)
        self.temp_spin.setRange(0.0, 1.5)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(0.3)
        temp_box.addWidget(self.temp_spin)
        model_layout.addLayout(temp_box, 1, 2)

        self.ui_lang_label = QLabel(tr("ui_lang_label", self._ui_lang))
        model_layout.addWidget(self.ui_lang_label, 2, 0)
        self.ui_lang_combo = QComboBox()
        self._configure_compact_combo(self.ui_lang_combo, min_chars=14, popup_min_width=240, min_height=30)
        for code, disp in UI_LANGUAGES:
            self.ui_lang_combo.addItem(disp, code)
        self.ui_lang_combo.currentIndexChanged.connect(self._on_ui_lang_changed)
        model_layout.addWidget(self.ui_lang_combo, 2, 1, 1, 2)

        self.default_rich_rule_chk = QCheckBox(qt_escape_amp(tr("rule_rich_default", self._ui_lang)))
        self.default_rich_rule_chk.setMinimumHeight(24)
        self.default_rich_rule_chk.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.default_rich_rule_chk.setChecked(True)
        model_layout.addWidget(self.default_rich_rule_chk, 3, 0, 1, 3)

        self.chinese_pinyin_rule_chk = QCheckBox(qt_escape_amp(tr("rule_chinese_pinyin", self._ui_lang)))
        self.chinese_pinyin_rule_chk.setMinimumHeight(24)
        self.chinese_pinyin_rule_chk.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.chinese_pinyin_rule_chk.setChecked(True)
        model_layout.addWidget(self.chinese_pinyin_rule_chk, 4, 0, 1, 3)

        root_layout.addWidget(self.model_group)

        # Status & Footer Bar
        footer_layout = QHBoxLayout()
        footer_layout.setSpacing(6)
        self.status_label = QLabel(tr("status_isolated_default", self._ui_lang))
        self.status_label.setWordWrap(True)
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        footer_layout.addWidget(self.status_label, 1)

        self.test_conn_btn = QPushButton(qt_escape_amp(tr("test_conn_btn", self._ui_lang)))
        self.test_conn_btn.setMinimumHeight(30)
        self.test_conn_btn.setIcon(get_svg_icon("bolt", t["primary"], 14))
        self.test_conn_btn.clicked.connect(self._on_test_connection)
        footer_layout.addWidget(self.test_conn_btn)

        self.cancel_btn = QPushButton(qt_escape_amp(tr("close_btn", self._ui_lang)))
        self.cancel_btn.setMinimumHeight(30)
        self.cancel_btn.clicked.connect(self.reject)
        footer_layout.addWidget(self.cancel_btn)

        self.save_btn = QPushButton(qt_escape_amp(tr("save_btn", self._ui_lang)))
        self.save_btn.setObjectName("primaryBtn")
        self.save_btn.setMinimumHeight(30)
        self.save_btn.setIcon(get_svg_icon("check", t["on_accent"], 14))
        self.save_btn.clicked.connect(self._on_save_clicked)
        footer_layout.addWidget(self.save_btn)

        root_layout.addLayout(footer_layout)

    def _cleanup_on_close(self) -> None:
        self._is_closing = True
        self._model_fetch_seq += 1
        try:
            self._custom_url_debounce_timer.stop()
        except Exception:
            pass
        for prov_key in list(self._oauth_sessions.keys()):
            sess = self._oauth_sessions.pop(prov_key, None)
            if sess is not None and hasattr(sess, "cancel"):
                try:
                    sess.cancel()
                except Exception:
                    pass

    def closeEvent(self, event: Any) -> None:
        self._cleanup_on_close()
        super().closeEvent(event)

    def reject(self) -> None:
        self._cleanup_on_close()
        super().reject()

    def show_error_banner(self, message: str, focus_widget: Optional[QWidget] = None) -> None:
        self.error_banner_label.setText(f"⚠ {message}")
        self.error_banner.setVisible(True)
        self._sync_dialog_geometry()
        if focus_widget is not None:
            focus_widget.setFocus()
        else:
            self.error_banner.setFocus()

    def hide_error_banner(self) -> None:
        was_visible = False
        try:
            was_visible = bool(self.error_banner.isVisible())
        except Exception:
            pass
        self.error_banner.setVisible(False)
        self.error_banner_label.setText("")
        if was_visible:
            self._sync_dialog_geometry()

    def _validate_inline_inputs(self) -> bool:
        t = self._tokens
        provider = self._current_provider_key()
        model_text = self.model_combo.currentText().strip()

        if hasattr(self, "url_validation_label"):
            base_url = self.base_url_combo.currentText().strip()
            parsed = urlparse(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                if provider == "custom_base_url":
                    self.url_validation_label.setText(
                        f"<span style='color:{t['destructive']}; font-weight:600;'>"
                        f"{tr('url_invalid_inline', self._ui_lang)}</span>"
                    )
                    return False
            else:
                self.url_validation_label.setText(
                    f"<span style='color:{t['primary']};'>{tr('url_valid_inline', self._ui_lang)}</span>"
                )

        if not model_text:
            return False

        self.hide_error_banner()
        return True

    def _build_antigravity_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        self.ag_desc_label = QLabel(tr("ag_tab_desc", self._ui_lang))
        self.ag_desc_label.setWordWrap(True)
        self.ag_desc_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.ag_desc_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.ag_login_btn = QPushButton(qt_escape_amp(tr("oauth_login_btn", self._ui_lang)))
        self.ag_login_btn.setObjectName("successBtn")
        self.ag_login_btn.setMinimumHeight(30)
        self.ag_login_btn.setIcon(get_svg_icon("globe", t["on_primary"], 14))
        self.ag_login_btn.setToolTip(tr("ag_login_tip", self._ui_lang))
        self.ag_login_btn.clicked.connect(self._on_browser_login_antigravity)
        btn_row.addWidget(self.ag_login_btn)

        self.ag_logout_btn = QPushButton(qt_escape_amp(tr("oauth_logout_btn", self._ui_lang)))
        self.ag_logout_btn.setObjectName("destructiveBtn")
        self.ag_logout_btn.setMinimumHeight(30)
        self.ag_logout_btn.setIcon(get_svg_icon("trash", t["destructive"], 14))
        self.ag_logout_btn.clicked.connect(self._on_logout_antigravity)
        btn_row.addWidget(self.ag_logout_btn)

        self.ag_creds_toggle_btn = QPushButton(qt_escape_amp(tr("oauth_creds_btn", self._ui_lang)))
        self.ag_creds_toggle_btn.setMinimumHeight(30)
        self.ag_creds_toggle_btn.setIcon(get_svg_icon("key", t["primary"], 14))
        self.ag_creds_toggle_btn.setCheckable(True)
        self.ag_creds_toggle_btn.toggled.connect(self._on_toggle_ag_creds)
        btn_row.addWidget(self.ag_creds_toggle_btn)

        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        # Collapsible OAuth Client ID / Secret Configuration Card
        self.ag_creds_frame = QFrame()
        self.ag_creds_frame.setObjectName("oauthLinkCard")
        self.ag_creds_frame.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        ag_creds_grid = QGridLayout(self.ag_creds_frame)
        ag_creds_grid.setContentsMargins(10, 8, 10, 8)
        ag_creds_grid.setSpacing(6)
        ag_creds_grid.setColumnStretch(1, 1)

        self.ag_client_id_label = QLabel(tr("ag_client_id_label", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_client_id_label, 0, 0)
        self.ag_client_id_edit = QLineEdit()
        self.ag_client_id_edit.setMinimumHeight(28)
        self.ag_client_id_edit.setPlaceholderText(tr("ag_client_id_ph", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_client_id_edit, 0, 1, 1, 2)

        self.ag_client_secret_label = QLabel(tr("ag_client_secret_label", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_client_secret_label, 1, 0)
        self.ag_client_secret_edit = QLineEdit()
        self.ag_client_secret_edit.setMinimumHeight(28)
        self.ag_client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ag_client_secret_edit.setPlaceholderText(tr("ag_client_secret_ph", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_client_secret_edit, 1, 1)

        self.ag_toggle_secret_btn = QPushButton(qt_escape_amp(tr("show_btn", self._ui_lang)))
        self.ag_toggle_secret_btn.setMinimumHeight(28)
        self.ag_toggle_secret_btn.setCheckable(True)
        self.ag_toggle_secret_btn.toggled.connect(self._on_toggle_ag_secret_visibility)
        ag_creds_grid.addWidget(self.ag_toggle_secret_btn, 1, 2)

        self.ag_broker_url_label = QLabel(tr("ag_broker_url_label", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_broker_url_label, 2, 0)
        self.ag_broker_url_edit = QLineEdit()
        self.ag_broker_url_edit.setMinimumHeight(28)
        self.ag_broker_url_edit.setPlaceholderText(tr("ag_broker_url_ph", self._ui_lang))
        ag_creds_grid.addWidget(self.ag_broker_url_edit, 2, 1, 1, 2)

        self.ag_creds_frame.setVisible(False)
        layout.addWidget(self.ag_creds_frame)

        # Collapsible Copy-Paste OAuth Login Link Card (hidden until clicked)
        self.ag_oauth_link_frame = QFrame()
        self.ag_oauth_link_frame.setObjectName("oauthLinkCard")
        self.ag_oauth_link_frame.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.ag_oauth_link_frame.setMinimumHeight(112)
        ag_card_layout = QVBoxLayout(self.ag_oauth_link_frame)
        ag_card_layout.setContentsMargins(10, 8, 10, 8)
        ag_card_layout.setSpacing(6)

        self.ag_link_title_label = QLabel(tr("oauth_link_title", self._ui_lang))
        self.ag_link_title_label.setWordWrap(True)
        self.ag_link_title_label.setMinimumHeight(20)
        ag_card_layout.addWidget(self.ag_link_title_label)

        ag_row1 = QHBoxLayout()
        ag_row1.setSpacing(6)
        self.ag_oauth_url_edit = QLineEdit()
        self.ag_oauth_url_edit.setReadOnly(True)
        self.ag_oauth_url_edit.setMinimumHeight(30)
        self.ag_oauth_url_edit.setPlaceholderText(tr("ag_oauth_url_ph", self._ui_lang))
        ag_row1.addWidget(self.ag_oauth_url_edit, 1)

        self.ag_copy_url_btn = QPushButton(qt_escape_amp(tr("copy_link_btn", self._ui_lang)))
        self.ag_copy_url_btn.setObjectName("tealPrimaryBtn")
        self.ag_copy_url_btn.setMinimumHeight(30)
        self.ag_copy_url_btn.setIcon(get_svg_icon("copy", t["on_primary"], 13))
        self.ag_copy_url_btn.clicked.connect(lambda: self._on_copy_oauth_url("antigravity_oauth"))
        ag_row1.addWidget(self.ag_copy_url_btn)

        self.ag_cancel_login_btn = QPushButton(qt_escape_amp(tr("cancel_btn", self._ui_lang)))
        self.ag_cancel_login_btn.setObjectName("destructiveBtn")
        self.ag_cancel_login_btn.setMinimumHeight(30)
        self.ag_cancel_login_btn.setIcon(get_svg_icon("x", t["destructive"], 13))
        self.ag_cancel_login_btn.clicked.connect(lambda: self._on_cancel_oauth_login("antigravity_oauth"))
        ag_row1.addWidget(self.ag_cancel_login_btn)
        ag_card_layout.addLayout(ag_row1)

        ag_row2 = QHBoxLayout()
        ag_row2.setSpacing(6)
        self.ag_callback_paste_edit = QLineEdit()
        self.ag_callback_paste_edit.setMinimumHeight(30)
        self.ag_callback_paste_edit.setPlaceholderText(tr("oauth_paste_ph", self._ui_lang))
        self.ag_callback_paste_edit.returnPressed.connect(
            lambda: self._on_submit_oauth_callback("antigravity_oauth")
        )
        ag_row2.addWidget(self.ag_callback_paste_edit, 1)

        self.ag_submit_code_btn = QPushButton(qt_escape_amp(tr("confirm_btn", self._ui_lang)))
        self.ag_submit_code_btn.setMinimumHeight(30)
        self.ag_submit_code_btn.setIcon(get_svg_icon("check", t["primary"], 13))
        self.ag_submit_code_btn.clicked.connect(
            lambda: self._on_submit_oauth_callback("antigravity_oauth")
        )
        ag_row2.addWidget(self.ag_submit_code_btn)
        ag_card_layout.addLayout(ag_row2)

        self.ag_oauth_link_frame.setVisible(False)
        layout.addWidget(self.ag_oauth_link_frame)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(6)
        self.ag_session_label = QLabel(tr("ag_session_label", self._ui_lang))
        acc_row.addWidget(self.ag_session_label)
        self.ag_account_combo = QComboBox()
        self._configure_compact_combo(self.ag_account_combo, min_chars=14, popup_min_width=320, min_height=30)
        acc_row.addWidget(self.ag_account_combo, 1)
        layout.addLayout(acc_row)

        self.ag_accounts_list = QListWidget()
        self.ag_accounts_list.setMinimumHeight(48)
        self.ag_accounts_list.setMaximumHeight(78)
        self.ag_accounts_list.setWordWrap(True)
        self.ag_accounts_list.itemClicked.connect(self._on_ag_list_item_clicked)
        layout.addWidget(self.ag_accounts_list, 1)

        return tab

    def _build_codex_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        self.codex_desc_label = QLabel(tr("codex_tab_desc", self._ui_lang))
        self.codex_desc_label.setWordWrap(True)
        self.codex_desc_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.codex_desc_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.codex_login_btn = QPushButton(qt_escape_amp(tr("oauth_login_btn", self._ui_lang)))
        self.codex_login_btn.setObjectName("successBtn")
        self.codex_login_btn.setMinimumHeight(30)
        self.codex_login_btn.setIcon(get_svg_icon("globe", t["on_primary"], 14))
        self.codex_login_btn.setToolTip(tr("codex_login_tip", self._ui_lang))
        self.codex_login_btn.clicked.connect(self._on_browser_login_codex)
        btn_row.addWidget(self.codex_login_btn)

        self.codex_logout_btn = QPushButton(qt_escape_amp(tr("oauth_logout_btn", self._ui_lang)))
        self.codex_logout_btn.setObjectName("destructiveBtn")
        self.codex_logout_btn.setMinimumHeight(30)
        self.codex_logout_btn.setIcon(get_svg_icon("trash", t["destructive"], 14))
        self.codex_logout_btn.clicked.connect(self._on_logout_codex)
        btn_row.addWidget(self.codex_logout_btn)

        self.codex_creds_toggle_btn = QPushButton(qt_escape_amp(tr("oauth_creds_btn", self._ui_lang)))
        self.codex_creds_toggle_btn.setMinimumHeight(30)
        self.codex_creds_toggle_btn.setIcon(get_svg_icon("key", t["primary"], 14))
        self.codex_creds_toggle_btn.setCheckable(True)
        self.codex_creds_toggle_btn.toggled.connect(self._on_toggle_codex_creds)
        btn_row.addWidget(self.codex_creds_toggle_btn)

        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        # Collapsible Codex OAuth Client ID Configuration Card
        self.codex_creds_frame = QFrame()
        self.codex_creds_frame.setObjectName("oauthLinkCard")
        self.codex_creds_frame.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        cx_creds_grid = QGridLayout(self.codex_creds_frame)
        cx_creds_grid.setContentsMargins(10, 8, 10, 8)
        cx_creds_grid.setSpacing(6)
        cx_creds_grid.setColumnStretch(1, 1)

        self.codex_client_id_label = QLabel(tr("codex_client_id_label", self._ui_lang))
        cx_creds_grid.addWidget(self.codex_client_id_label, 0, 0)
        self.codex_client_id_edit = QLineEdit()
        self.codex_client_id_edit.setMinimumHeight(28)
        self.codex_client_id_edit.setPlaceholderText(tr("codex_client_id_ph", self._ui_lang))
        cx_creds_grid.addWidget(self.codex_client_id_edit, 0, 1)

        self.codex_creds_frame.setVisible(False)
        layout.addWidget(self.codex_creds_frame)

        # Collapsible Copy-Paste OAuth Login Link Card (hidden until clicked)
        self.codex_oauth_link_frame = QFrame()
        self.codex_oauth_link_frame.setObjectName("oauthLinkCard")
        self.codex_oauth_link_frame.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.codex_oauth_link_frame.setMinimumHeight(112)
        cx_card_layout = QVBoxLayout(self.codex_oauth_link_frame)
        cx_card_layout.setContentsMargins(10, 8, 10, 8)
        cx_card_layout.setSpacing(6)

        self.codex_link_title_label = QLabel(tr("oauth_link_title", self._ui_lang))
        self.codex_link_title_label.setWordWrap(True)
        self.codex_link_title_label.setMinimumHeight(20)
        cx_card_layout.addWidget(self.codex_link_title_label)

        cx_row1 = QHBoxLayout()
        cx_row1.setSpacing(6)
        self.codex_oauth_url_edit = QLineEdit()
        self.codex_oauth_url_edit.setReadOnly(True)
        self.codex_oauth_url_edit.setMinimumHeight(30)
        self.codex_oauth_url_edit.setPlaceholderText(tr("codex_oauth_url_ph", self._ui_lang))
        cx_row1.addWidget(self.codex_oauth_url_edit, 1)

        self.codex_copy_url_btn = QPushButton(qt_escape_amp(tr("copy_link_btn", self._ui_lang)))
        self.codex_copy_url_btn.setObjectName("tealPrimaryBtn")
        self.codex_copy_url_btn.setMinimumHeight(30)
        self.codex_copy_url_btn.setIcon(get_svg_icon("copy", t["on_primary"], 13))
        self.codex_copy_url_btn.clicked.connect(lambda: self._on_copy_oauth_url("codex_oauth"))
        cx_row1.addWidget(self.codex_copy_url_btn)

        self.codex_cancel_login_btn = QPushButton(qt_escape_amp(tr("cancel_btn", self._ui_lang)))
        self.codex_cancel_login_btn.setObjectName("destructiveBtn")
        self.codex_cancel_login_btn.setMinimumHeight(30)
        self.codex_cancel_login_btn.setIcon(get_svg_icon("x", t["destructive"], 13))
        self.codex_cancel_login_btn.clicked.connect(lambda: self._on_cancel_oauth_login("codex_oauth"))
        cx_row1.addWidget(self.codex_cancel_login_btn)
        cx_card_layout.addLayout(cx_row1)

        cx_row2 = QHBoxLayout()
        cx_row2.setSpacing(6)
        self.codex_callback_paste_edit = QLineEdit()
        self.codex_callback_paste_edit.setMinimumHeight(30)
        self.codex_callback_paste_edit.setPlaceholderText(tr("oauth_paste_ph", self._ui_lang))
        self.codex_callback_paste_edit.returnPressed.connect(
            lambda: self._on_submit_oauth_callback("codex_oauth")
        )
        cx_row2.addWidget(self.codex_callback_paste_edit, 1)

        self.codex_submit_code_btn = QPushButton(qt_escape_amp(tr("confirm_btn", self._ui_lang)))
        self.codex_submit_code_btn.setMinimumHeight(30)
        self.codex_submit_code_btn.setIcon(get_svg_icon("check", t["primary"], 13))
        self.codex_submit_code_btn.clicked.connect(
            lambda: self._on_submit_oauth_callback("codex_oauth")
        )
        cx_row2.addWidget(self.codex_submit_code_btn)
        cx_card_layout.addLayout(cx_row2)

        self.codex_oauth_link_frame.setVisible(False)
        layout.addWidget(self.codex_oauth_link_frame)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(6)
        self.codex_session_label = QLabel(tr("codex_session_label", self._ui_lang))
        acc_row.addWidget(self.codex_session_label)
        self.codex_account_combo = QComboBox()
        self._configure_compact_combo(self.codex_account_combo, min_chars=14, popup_min_width=320, min_height=30)
        acc_row.addWidget(self.codex_account_combo, 1)
        layout.addLayout(acc_row)

        self.codex_info_list = QListWidget()
        self.codex_info_list.setMinimumHeight(48)
        self.codex_info_list.setMaximumHeight(78)
        self.codex_info_list.setWordWrap(True)
        layout.addWidget(self.codex_info_list, 1)

        return tab

    def _build_custom_url_tab(self) -> QWidget:
        t = self._tokens
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        self.custom_desc_label = QLabel(tr("custom_tab_desc", self._ui_lang))
        self.custom_desc_label.setWordWrap(True)
        layout.addWidget(self.custom_desc_label)

        form = QGridLayout()
        form.setSpacing(6)
        form.setColumnStretch(1, 1)
        self.base_url_label = QLabel(tr("base_url_label", self._ui_lang))
        form.addWidget(self.base_url_label, 0, 0)
        self.base_url_combo = QComboBox()
        self.base_url_combo.setEditable(True)
        self._configure_compact_combo(self.base_url_combo, min_chars=14, popup_min_width=320, min_height=30)
        self.base_url_combo.addItems(
            [
                "http://localhost:50298/v1",
                "http://localhost:8045/v1",
                "http://127.0.0.1:11434/v1",
                "https://api.openai.com/v1",
                "https://openrouter.ai/api/v1",
            ]
        )
        self.base_url_combo.currentTextChanged.connect(self._on_custom_credentials_edited)
        form.addWidget(self.base_url_combo, 0, 1, 1, 2)

        self.url_validation_label = QLabel("")
        self.url_validation_label.setWordWrap(True)
        form.addWidget(self.url_validation_label, 1, 1, 1, 2)

        self.api_key_label = QLabel(tr("api_key_label", self._ui_lang))
        form.addWidget(self.api_key_label, 2, 0)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setMinimumHeight(30)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText(tr("api_key_ph", self._ui_lang))
        self.api_key_edit.textChanged.connect(self._on_custom_credentials_edited)
        form.addWidget(self.api_key_edit, 2, 1)

        self.toggle_key_btn = QPushButton(qt_escape_amp(tr("show_btn", self._ui_lang)))
        self.toggle_key_btn.setMinimumHeight(30)
        self.toggle_key_btn.setIcon(get_svg_icon("key", t["primary"], 14))
        self.toggle_key_btn.setCheckable(True)
        self.toggle_key_btn.toggled.connect(self._on_toggle_api_key_visibility)
        form.addWidget(self.toggle_key_btn, 2, 2)

        layout.addLayout(form)
        layout.addStretch(1)
        return tab

    def _on_custom_credentials_edited(self, _text: str = "") -> None:
        """0ms keystroke handler: validates inline format and restarts 550ms debounce timer."""
        self._validate_inline_inputs()
        if not self._is_closing:
            self._custom_url_debounce_timer.start(550)

    def _on_custom_url_debounced(self) -> None:
        """Triggered 550ms after typing stops in Base URL or API Key."""
        if self._is_closing:
            return
        base_url = self.base_url_combo.currentText().strip()
        parsed = urlparse(base_url)
        if base_url.startswith(("http://", "https://")) and parsed.netloc:
            self._trigger_async_model_fetch("custom_base_url", force_ui_feedback=False)

    def _on_toggle_api_key_visibility(self, checked: bool) -> None:
        if checked:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText(tr("hide_btn", self._ui_lang))
        else:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText(tr("show_btn", self._ui_lang))

    def _on_toggle_ag_creds(self, checked: bool) -> None:
        self.ag_creds_frame.setVisible(bool(checked))
        self._sync_dialog_geometry()

    def _on_toggle_codex_creds(self, checked: bool) -> None:
        self.codex_creds_frame.setVisible(bool(checked))
        self._sync_dialog_geometry()

    def _on_toggle_ag_secret_visibility(self, checked: bool) -> None:
        if checked:
            self.ag_client_secret_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.ag_toggle_secret_btn.setText(tr("hide_btn", self._ui_lang))
        else:
            self.ag_client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.ag_toggle_secret_btn.setText(tr("show_btn", self._ui_lang))

    def _current_provider_key(self) -> str:
        return str(self.provider_combo.currentData() or "antigravity_oauth")

    def _on_provider_combo_changed(self, index: int) -> None:
        """0ms provider switch: never blocks main thread or writes config to disk."""
        if 0 <= index < self.tabs.count() and self.tabs.currentIndex() != index:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(index)
            self.tabs.blockSignals(False)
        self._update_tab_icons()
        self._sync_dialog_geometry()
        self._validate_inline_inputs()
        provider = self._current_provider_key()
        self._populate_models_from_cache_instant(provider)
        self._trigger_async_model_fetch(provider, force_ui_feedback=False)

    def _on_tab_changed(self, index: int) -> None:
        """0ms tab switch: populates cached models instantly and fetches live models asynchronously."""
        if 0 <= index < self.provider_combo.count() and self.provider_combo.currentIndex() != index:
            self.provider_combo.blockSignals(True)
            self.provider_combo.setCurrentIndex(index)
            self.provider_combo.blockSignals(False)
        self._update_tab_icons()
        self._sync_dialog_geometry()
        self._validate_inline_inputs()
        provider = self._current_provider_key()
        self._populate_models_from_cache_instant(provider)
        self._trigger_async_model_fetch(provider, force_ui_feedback=False)

    def _load_current_state(self) -> None:
        """0ms initial state load without synchronous HTTP or disk writes."""
        cfg = self._get_config_dict()
        provider = str(cfg.get("provider") or cfg.get("active_provider") or "antigravity_oauth")

        idx = 0
        for i, (key, _) in enumerate(PROVIDER_LABELS):
            if key == provider:
                idx = i
                break

        self.provider_combo.blockSignals(True)
        self.tabs.blockSignals(True)
        self.provider_combo.setCurrentIndex(idx)
        self.tabs.setCurrentIndex(idx)
        self.provider_combo.blockSignals(False)
        self.tabs.blockSignals(False)
        self._update_tab_icons()

        base_url = cfg.get("custom_base_url") or cfg.get("base_url") or "http://localhost:50298/v1"
        self.base_url_combo.blockSignals(True)
        self.base_url_combo.setCurrentText(str(base_url))
        self.base_url_combo.blockSignals(False)

        api_key = cfg.get("custom_api_key") or cfg.get("api_key") or ""
        self.api_key_edit.blockSignals(True)
        self.api_key_edit.setText(str(api_key))
        self.api_key_edit.blockSignals(False)

        self.ag_client_id_edit.blockSignals(True)
        self.ag_client_id_edit.setText(str(cfg.get("antigravity_client_id") or ""))
        self.ag_client_id_edit.blockSignals(False)

        ag_secret_val = str(cfg.get("antigravity_client_secret") or "").strip()
        if ag_secret_val.lower().startswith(("http://", "https://")) or "code=" in ag_secret_val:
            ag_secret_val = ""
        self.ag_client_secret_edit.blockSignals(True)
        self.ag_client_secret_edit.setText(ag_secret_val)
        self.ag_client_secret_edit.blockSignals(False)

        self.ag_broker_url_edit.blockSignals(True)
        self.ag_broker_url_edit.setText(str(cfg.get("antigravity_oauth_broker_url") or ""))
        self.ag_broker_url_edit.blockSignals(False)

        self.codex_client_id_edit.blockSignals(True)
        self.codex_client_id_edit.setText(str(cfg.get("codex_client_id") or ""))
        self.codex_client_id_edit.blockSignals(False)

        lang = cfg.get("language") or cfg.get("default_language") or "English"
        self.lang_combo.setCurrentText(str(lang))

        ui_code = normalize_ui_language(cfg.get("ui_language") or self._ui_lang)
        self._ui_lang = ui_code
        self.ui_lang_combo.blockSignals(True)
        for i in range(self.ui_lang_combo.count()):
            if self.ui_lang_combo.itemData(i) == ui_code:
                self.ui_lang_combo.setCurrentIndex(i)
                break
        self.ui_lang_combo.blockSignals(False)
        self.retranslate_ui(ui_code)

        temp = float(cfg.get("temperature", 0.3) or 0.3)
        self.temp_spin.setValue(temp)

        rules = get_default_card_rules_safe(self.config_mgr)
        rich_enabled = bool(
            rules.get("auto_apply_on_new_deck", True)
            and rules.get("include_image", True)
            and rules.get("include_example", True)
            and rules.get("include_audio", True)
        )
        self.default_rich_rule_chk.setChecked(rich_enabled)
        self.chinese_pinyin_rule_chk.setChecked(bool(rules.get("chinese_auto_pinyin", True)))

        self._refresh_antigravity_accounts_ui(silent=True)
        self._refresh_codex_accounts_ui(silent=True)

        saved_model = ""
        try:
            saved_model = str(self.config_mgr.get_model(provider) or "")
        except Exception:
            saved_model = str(cfg.get("model") or cfg.get("active_model") or "")
        if is_legacy_fake_model(saved_model):
            saved_model = ""

        self._populate_models_from_cache_instant(provider, preferred_model=saved_model)
        self._validate_inline_inputs()
        self._trigger_async_model_fetch(provider, force_ui_feedback=False)

    def _get_config_dict(self) -> Dict[str, Any]:
        if hasattr(self.config_mgr, "get_config"):
            return dict(self.config_mgr.get_config() or {})
        return {}

    def _save_config_dict(self, updates: Dict[str, Any]) -> None:
        if hasattr(self.config_mgr, "update_config"):
            self.config_mgr.update_config(updates)
            return
        cfg = self._get_config_dict()
        cfg.update(updates)
        if hasattr(self.config_mgr, "save_config"):
            self.config_mgr.save_config(cfg)

    def _refresh_antigravity_accounts_ui(self, silent: bool = False) -> None:
        accounts = self.oauth_mgr.get_antigravity_accounts()
        cfg = self._get_config_dict()
        active_acc = cfg.get("antigravity_account_id") or cfg.get("active_account_id") or "auto"

        self.ag_account_combo.clear()
        self.ag_accounts_list.clear()

        if not accounts:
            self.ag_account_combo.addItem(tr("ag_no_session", self._ui_lang), "none")
            self.ag_accounts_list.addItem(tr("ag_no_session_item", self._ui_lang))
            return

        self.ag_account_combo.addItem(tr("ag_auto_rotate", self._ui_lang), "auto")
        selected_idx = 0
        session_tag = tr("session_tag_private", self._ui_lang)
        item_prefix = tr("session_item_prefix", self._ui_lang)
        for idx, acc in enumerate(accounts, start=1):
            acc_id = str(acc.get("id") or acc.get("email") or f"account_{idx}")
            email = str(acc.get("email") or acc.get("name") or acc_id)
            project = str(acc.get("project_id") or "")
            label = f"{email}" + (f" [{project}]" if project else "")
            self.ag_account_combo.addItem(f"{label} ({session_tag})", acc_id)
            if acc_id == active_acc or email == active_acc:
                selected_idx = idx

            item = QListWidgetItem(
                tr(
                    "session_list_item",
                    self._ui_lang,
                    prefix=item_prefix,
                    email=email,
                    sid=acc_id[:8],
                )
            )
            item.setData(Qt.ItemDataRole.UserRole, acc_id)
            self.ag_accounts_list.addItem(item)

        self.ag_account_combo.setCurrentIndex(selected_idx)
        if not silent:
            self.status_label.setText(tr("ag_sessions_count", self._ui_lang, count=len(accounts)))

    def _on_ag_list_item_clicked(self, item: QListWidgetItem) -> None:
        acc_id = item.data(Qt.ItemDataRole.UserRole)
        if not acc_id:
            return
        for i in range(self.ag_account_combo.count()):
            if self.ag_account_combo.itemData(i) == acc_id:
                self.ag_account_combo.setCurrentIndex(i)
                break

    def _refresh_codex_accounts_ui(self, silent: bool = False) -> None:
        accounts = self.oauth_mgr.get_codex_accounts()
        cfg = self._get_config_dict()
        active_codex = cfg.get("codex_account_id") or "auto"

        self.codex_account_combo.clear()
        self.codex_info_list.clear()

        if not accounts:
            self.codex_account_combo.addItem(tr("codex_no_session", self._ui_lang), "none")
            self.codex_info_list.addItem(tr("codex_no_session_item", self._ui_lang))
            return

        selected_idx = 0
        session_tag = tr("session_tag_private", self._ui_lang)
        item_prefix = tr("session_item_prefix", self._ui_lang)
        for idx, acc in enumerate(accounts):
            acc_id = str(acc.get("id") or acc.get("account_id") or f"codex_{idx}")
            email = str(acc.get("email") or acc.get("name") or acc_id)
            self.codex_account_combo.addItem(f"{email} ({session_tag})", acc_id)
            if acc_id == active_codex:
                selected_idx = idx
            self.codex_info_list.addItem(
                tr(
                    "session_list_item",
                    self._ui_lang,
                    prefix=item_prefix,
                    email=email,
                    sid=acc_id[:8],
                )
            )

        self.codex_account_combo.setCurrentIndex(selected_idx)
        if not silent:
            self.status_label.setText(tr("codex_sessions_count", self._ui_lang, count=len(accounts)))

    def _on_ui_lang_changed(self, _index: int) -> None:
        code = normalize_ui_language(self.ui_lang_combo.currentData() or self._ui_lang)
        self.retranslate_ui(code)

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-translate every label, button, tab, tooltip, placeholder, and session list live."""
        code = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self._ui_lang = code
        self.setWindowTitle(tr("settings_title", code))

        self.error_dismiss_btn.setText(qt_escape_amp(tr("close_btn", code)))
        self.provider_active_label.setText(tr("provider_active_label", code))

        cur_prov = self._current_provider_key()
        self.provider_combo.blockSignals(True)
        for i, (key, label) in enumerate(get_provider_labels(code)):
            if i < self.provider_combo.count():
                self.provider_combo.setItemText(i, label)
                self.provider_combo.setItemData(i, key)
            if key == cur_prov:
                self.provider_combo.setCurrentIndex(i)
        self.provider_combo.blockSignals(False)

        self.tabs.setTabText(0, qt_escape_amp(tr("tab_antigravity", code)))
        self.tabs.setTabText(1, qt_escape_amp(tr("tab_codex", code)))
        self.tabs.setTabText(2, qt_escape_amp(tr("tab_custom_url", code)))

        self.ag_desc_label.setText(tr("ag_tab_desc", code))
        self.ag_login_btn.setText(qt_escape_amp(tr("oauth_login_btn", code)))
        self.ag_login_btn.setToolTip(tr("ag_login_tip", code))
        self.ag_logout_btn.setText(qt_escape_amp(tr("oauth_logout_btn", code)))
        self.ag_creds_toggle_btn.setText(qt_escape_amp(tr("oauth_creds_btn", code)))
        self.ag_client_id_label.setText(tr("ag_client_id_label", code))
        self.ag_client_id_edit.setPlaceholderText(tr("ag_client_id_ph", code))
        self.ag_client_secret_label.setText(tr("ag_client_secret_label", code))
        self.ag_client_secret_edit.setPlaceholderText(tr("ag_client_secret_ph", code))
        ag_sec_key = "hide_btn" if self.ag_toggle_secret_btn.isChecked() else "show_btn"
        self.ag_toggle_secret_btn.setText(qt_escape_amp(tr(ag_sec_key, code)))
        self.ag_broker_url_label.setText(tr("ag_broker_url_label", code))
        self.ag_broker_url_edit.setPlaceholderText(tr("ag_broker_url_ph", code))
        self.ag_link_title_label.setText(tr("oauth_link_title", code))
        self.ag_oauth_url_edit.setPlaceholderText(tr("ag_oauth_url_ph", code))
        self.ag_copy_url_btn.setText(qt_escape_amp(tr("copy_link_btn", code)))
        self.ag_cancel_login_btn.setText(qt_escape_amp(tr("cancel_btn", code)))
        self.ag_callback_paste_edit.setPlaceholderText(tr("oauth_paste_ph", code))
        self.ag_submit_code_btn.setText(qt_escape_amp(tr("confirm_btn", code)))
        self.ag_session_label.setText(tr("ag_session_label", code))

        self.codex_desc_label.setText(tr("codex_tab_desc", code))
        self.codex_login_btn.setText(qt_escape_amp(tr("oauth_login_btn", code)))
        self.codex_login_btn.setToolTip(tr("codex_login_tip", code))
        self.codex_logout_btn.setText(qt_escape_amp(tr("oauth_logout_btn", code)))
        self.codex_creds_toggle_btn.setText(qt_escape_amp(tr("oauth_creds_btn", code)))
        self.codex_client_id_label.setText(tr("codex_client_id_label", code))
        self.codex_client_id_edit.setPlaceholderText(tr("codex_client_id_ph", code))
        self.codex_link_title_label.setText(tr("oauth_link_title", code))
        self.codex_oauth_url_edit.setPlaceholderText(tr("codex_oauth_url_ph", code))
        self.codex_copy_url_btn.setText(qt_escape_amp(tr("copy_link_btn", code)))
        self.codex_cancel_login_btn.setText(qt_escape_amp(tr("cancel_btn", code)))
        self.codex_callback_paste_edit.setPlaceholderText(tr("oauth_paste_ph", code))
        self.codex_submit_code_btn.setText(qt_escape_amp(tr("confirm_btn", code)))
        self.codex_session_label.setText(tr("codex_session_label", code))

        self.custom_desc_label.setText(tr("custom_tab_desc", code))
        self.base_url_label.setText(tr("base_url_label", code))
        self.api_key_label.setText(tr("api_key_label", code))
        self.api_key_edit.setPlaceholderText(tr("api_key_ph", code))
        key_btn_key = "hide_btn" if self.toggle_key_btn.isChecked() else "show_btn"
        self.toggle_key_btn.setText(qt_escape_amp(tr(key_btn_key, code)))

        self.model_group.setTitle(qt_escape_amp(tr("model_group_title", code)))
        self.model_label.setText(tr("model_label", code))
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", code))
        self.refresh_models_btn.setText(qt_escape_amp(tr("refresh_btn", code)))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", code))
        self.card_lang_label.setText(tr("card_lang_label", code))
        self.temp_label.setText(tr("temp_label", code))
        self.ui_lang_label.setText(tr("ui_lang_label", code))
        self.default_rich_rule_chk.setText(qt_escape_amp(tr("rule_rich_default", code)))
        self.chinese_pinyin_rule_chk.setText(qt_escape_amp(tr("rule_chinese_pinyin", code)))

        self.test_conn_btn.setText(qt_escape_amp(tr("test_conn_btn", code)))
        self.cancel_btn.setText(qt_escape_amp(tr("close_btn", code)))
        self.save_btn.setText(qt_escape_amp(tr("save_btn", code)))

        self._refresh_antigravity_accounts_ui(silent=True)
        self._refresh_codex_accounts_ui(silent=True)
        self._validate_inline_inputs()
        self.status_label.setText(tr("status_isolated_default", code))
        self._sync_dialog_geometry()

    def _on_logout_antigravity(self) -> None:
        self._on_cancel_oauth_login("antigravity_oauth", silent=True)
        acc_id = str(self.ag_account_combo.currentData() or "all")
        removed = self.oauth_mgr.logout_account("antigravity_oauth", account_id=acc_id, revoke_remote=True)
        if not self.oauth_mgr.get_antigravity_accounts() and hasattr(self.config_mgr, "set_cached_models"):
            try:
                self.config_mgr.set_cached_models("antigravity_oauth", [])
            except Exception:
                pass
        self._refresh_antigravity_accounts_ui(silent=False)
        if self._current_provider_key() == "antigravity_oauth":
            self._populate_models_from_cache_instant("antigravity_oauth")
        self.status_label.setText(tr("ag_logged_out_status", self._ui_lang, count=removed))
        tooltip(tr("ag_logged_out_tip", self._ui_lang), parent=self)

    def _on_logout_codex(self) -> None:
        self._on_cancel_oauth_login("codex_oauth", silent=True)
        acc_id = str(self.codex_account_combo.currentData() or "all")
        removed = self.oauth_mgr.logout_account("codex_oauth", account_id=acc_id, revoke_remote=False)
        if not self.oauth_mgr.get_codex_accounts() and hasattr(self.config_mgr, "set_cached_models"):
            try:
                self.config_mgr.set_cached_models("codex_oauth", [])
            except Exception:
                pass
        self._refresh_codex_accounts_ui(silent=False)
        if self._current_provider_key() == "codex_oauth":
            self._populate_models_from_cache_instant("codex_oauth")
        self.status_label.setText(tr("codex_logged_out_status", self._ui_lang, count=removed))
        tooltip(tr("codex_logged_out_tip", self._ui_lang), parent=self)

    # =========================================================================
    # Copy-Paste OAuth Login Link Flow (NO Auto-Browser Open!)
    # =========================================================================

    def _oauth_ui_widgets(self, provider: str) -> tuple[QFrame, QLineEdit, QLineEdit, QPushButton]:
        if provider == "codex_oauth":
            return (
                self.codex_oauth_link_frame,
                self.codex_oauth_url_edit,
                self.codex_callback_paste_edit,
                self.codex_login_btn,
            )
        return (
            self.ag_oauth_link_frame,
            self.ag_oauth_url_edit,
            self.ag_callback_paste_edit,
            self.ag_login_btn,
        )

    def _start_oauth_link_login(self, provider: str) -> None:
        # 1. Cancel any previous pending OAuth session for that tab if active
        prev_session = self._oauth_sessions.pop(provider, None)
        if prev_session is not None and hasattr(prev_session, "cancel"):
            try:
                prev_session.cancel()
            except Exception:
                pass

        self.hide_error_banner()
        frame, url_edit, paste_edit, _login_btn = self._oauth_ui_widgets(provider)

        # Persist non-empty OAuth Client ID / Secret typed into the UI before creating the session
        cred_updates: Dict[str, Any] = {}
        if provider == "antigravity_oauth":
            ag_id = self.ag_client_id_edit.text().strip()
            ag_sec = self.ag_client_secret_edit.text().strip()
            ag_broker = self.ag_broker_url_edit.text().strip().rstrip("/")
            if ag_id:
                cred_updates["antigravity_client_id"] = ag_id
            if ag_sec:
                cred_updates["antigravity_client_secret"] = ag_sec
            if ag_broker:
                cred_updates["antigravity_oauth_broker_url"] = ag_broker
        else:
            cx_id = self.codex_client_id_edit.text().strip()
            if cx_id:
                cred_updates["codex_client_id"] = cx_id
        if cred_updates:
            self._save_config_dict(cred_updates)

        # 2. Prepare PKCE OAuth login session (<10ms, does NOT open browser!)
        try:
            if hasattr(self.oauth_mgr, "prepare_oauth_login_session"):
                session = self.oauth_mgr.prepare_oauth_login_session(provider, timeout=300)
            else:
                raise RuntimeError(tr("oauth_no_prepare", self._ui_lang))
        except Exception as exc:
            prov_disp = get_provider_display_name(provider, self._ui_lang, short=True)
            focus_widget: Optional[QWidget] = None
            err_lower = str(exc).lower()
            if provider == "antigravity_oauth" and "credentials" in err_lower:
                self.ag_creds_toggle_btn.setChecked(True)
                focus_widget = (
                    self.ag_client_id_edit
                    if not self.ag_client_id_edit.text().strip()
                    else self.ag_client_secret_edit
                )
            elif provider == "codex_oauth" and "client id" in err_lower:
                self.codex_creds_toggle_btn.setChecked(True)
                focus_widget = self.codex_client_id_edit
            self.show_error_banner(
                tr("oauth_link_create_err", self._ui_lang, provider=prov_disp, err=exc),
                focus_widget=focus_widget,
            )
            return

        self._oauth_sessions[provider] = session
        auth_url = str(getattr(session, "auth_url", "") or "")

        # 3. Display OAuth Login Link Card for Copy & Paste (collapse credentials box to prevent paste mix-ups)
        if provider == "antigravity_oauth":
            self.ag_creds_toggle_btn.setChecked(False)
        else:
            self.codex_creds_toggle_btn.setChecked(False)
        paste_edit.clear()
        frame.setVisible(True)
        url_edit.setText(auth_url)
        url_edit.selectAll()
        url_edit.setFocus()
        self._sync_dialog_geometry()
        self.status_label.setText(tr("oauth_wait_copy_status", self._ui_lang))

        # 5. Wait for loopback callback OR manual callback paste on background QThread
        self_ref = weakref.ref(self)

        def _task() -> Any:
            return session.wait_and_exchange()

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._active_worker = worker

        def _done(res: Any) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                if dlg._oauth_sessions.get(provider) is session:
                    dlg._oauth_sessions.pop(provider, None)
                frame.setVisible(False)
                paste_edit.clear()
                dlg._sync_dialog_geometry()

                if provider == "antigravity_oauth":
                    dlg._refresh_antigravity_accounts_ui(silent=True)
                    email = res.get("email", "Account") if isinstance(res, dict) else "Account"
                    acc_id = res.get("id", "auto") if isinstance(res, dict) else "auto"
                    dlg._save_config_dict(
                        {
                            "provider": "antigravity_oauth",
                            "active_provider": "antigravity_oauth",
                            "antigravity_account_id": acc_id,
                            "active_account_id": acc_id,
                        }
                    )
                    dlg.status_label.setText(tr("ag_login_ok_status", dlg._ui_lang, email=email))
                    tooltip(tr("ag_login_ok_tip", dlg._ui_lang, email=email), parent=dlg)
                else:
                    dlg._refresh_codex_accounts_ui(silent=True)
                    acc_id = res.get("id", "auto") if isinstance(res, dict) else "auto"
                    email = res.get("email", "Codex") if isinstance(res, dict) else "Codex"
                    dlg._save_config_dict(
                        {
                            "provider": "codex_oauth",
                            "active_provider": "codex_oauth",
                            "codex_account_id": acc_id,
                            "active_account_id": acc_id,
                        }
                    )
                    dlg.status_label.setText(tr("codex_login_ok_status", dlg._ui_lang, email=email))
                    tooltip(tr("codex_login_ok_tip", dlg._ui_lang), parent=dlg)

                # Automatically fetch real live models for the newly authenticated OAuth session
                dlg._trigger_async_model_fetch(provider, force_ui_feedback=False)
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                is_current = dlg._oauth_sessions.get(provider) is session
                if is_current:
                    dlg._oauth_sessions.pop(provider, None)

                cancelled_txt = tr("err_oauth_cancelled", dlg._ui_lang).lower()
                interrupted = bool(
                    getattr(worker, "was_interrupted", False)
                    or (cancelled_txt and cancelled_txt in err.lower())
                    or "đã hủy" in err.lower()
                    or "cancel" in err.lower()
                    or "interrupted" in err.lower()
                )
                if interrupted:
                    if is_current:
                        frame.setVisible(False)
                        dlg._sync_dialog_geometry()
                    return

                if is_current:
                    frame.setVisible(False)
                    dlg._sync_dialog_geometry()
                short_err = err.splitlines()[0][:100]
                prov_disp = get_provider_display_name(provider, dlg._ui_lang, short=True)
                dlg.status_label.setText(tr("oauth_fail_status", dlg._ui_lang, err=short_err))
                focus_widget: Optional[QWidget] = None
                err_l = err.lower()
                if provider == "antigravity_oauth" and (
                    "client_secret" in err_l or "client secret" in err_l or "invalid_client" in err_l
                ):
                    dlg.ag_creds_toggle_btn.setChecked(True)
                    focus_widget = dlg.ag_client_secret_edit
                dlg.show_error_banner(
                    tr("oauth_fail_banner", dlg._ui_lang, provider=prov_disp, err=err[:200]),
                    focus_widget=focus_widget,
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _on_browser_login_antigravity(self) -> None:
        self._start_oauth_link_login("antigravity_oauth")

    def _on_browser_login_codex(self) -> None:
        self._start_oauth_link_login("codex_oauth")

    def _on_copy_oauth_url(self, provider: str) -> None:
        _frame, url_edit, _paste_edit, _btn = self._oauth_ui_widgets(provider)
        session = self._oauth_sessions.get(provider)
        url_text = str(getattr(session, "auth_url", "") or url_edit.text() or "").strip()
        if not url_text:
            return
        try:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(url_text)
        except Exception:
            pass
        url_edit.selectAll()
        url_edit.setFocus()
        msg = tr("oauth_copied_msg", self._ui_lang)
        self.status_label.setText(msg)
        tooltip(msg, parent=self)

    def _on_submit_oauth_callback(self, provider: str) -> None:
        _frame, _url_edit, paste_edit, _btn = self._oauth_ui_widgets(provider)
        session = self._oauth_sessions.get(provider)
        if session is None or not hasattr(session, "submit_callback_url_or_code"):
            self.show_error_banner(tr("oauth_no_pending_err", self._ui_lang))
            return
        raw_input = paste_edit.text().strip()
        if not raw_input:
            self.show_error_banner(
                tr("oauth_paste_required_err", self._ui_lang),
                focus_widget=paste_edit,
            )
            return
        try:
            session.submit_callback_url_or_code(raw_input)
            self.hide_error_banner()
            self.status_label.setText(tr("oauth_exchanging_status", self._ui_lang))
        except Exception as exc:
            self.show_error_banner(str(exc), focus_widget=paste_edit)

    def _on_cancel_oauth_login(self, provider: str, silent: bool = False) -> None:
        frame, _url_edit, paste_edit, _btn = self._oauth_ui_widgets(provider)
        session = self._oauth_sessions.pop(provider, None)
        if session is not None and hasattr(session, "cancel"):
            try:
                session.cancel()
            except Exception:
                pass
        frame.setVisible(False)
        paste_edit.clear()
        self.hide_error_banner()
        self._sync_dialog_geometry()
        if not silent:
            self.status_label.setText(tr("oauth_cancelled_status", self._ui_lang))

    # =========================================================================
    # Zero-Lag (0ms) Cached Model Population + Async Live Model Discovery
    # =========================================================================

    def _populate_models_from_cache_instant(
        self, provider: str, preferred_model: Optional[str] = None
    ) -> None:
        """
        0ms pure in-memory population of `self.model_combo` from cached models.
        NEVER writes config to disk, NEVER blocks on network, NEVER inserts fake models.
        """
        same_provider = self._last_populated_provider == provider
        current_typed = self.model_combo.currentText().strip() if same_provider else ""
        if is_legacy_fake_model(current_typed):
            current_typed = ""

        if preferred_model is not None:
            target_text = preferred_model.strip()
        elif current_typed:
            target_text = current_typed
        else:
            try:
                target_text = str(self.config_mgr.get_model(provider) or "").strip()
            except Exception:
                target_text = ""
        if is_legacy_fake_model(target_text):
            target_text = ""

        cached_models = get_cached_models_instant(provider, self.ai_client)

        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        if cached_models:
            self.model_combo.addItems(cached_models)

        if target_text:
            self.model_combo.setCurrentText(target_text)
        elif cached_models:
            self.model_combo.setCurrentIndex(0)
        else:
            self.model_combo.setEditText("")
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", self._ui_lang))
        self.model_combo.blockSignals(False)
        self._last_populated_provider = provider

    def _populate_models_for_current_provider(self) -> None:
        """Backwards-compatible 0ms helper for populating models of active provider."""
        provider = self._current_provider_key()
        self._populate_models_from_cache_instant(provider)

    def _trigger_async_model_fetch(
        self, provider: Optional[str] = None, force_ui_feedback: bool = False
    ) -> None:
        """
        Non-blocking background fetch of live models via `AsyncTaskWorker` + sequence guard.
        Stale tab-switch results or post-close callbacks are safely ignored.
        """
        if self._is_closing:
            return

        target_provider = provider or self._current_provider_key()
        base_url: Optional[str] = None
        api_key: Optional[str] = None

        if target_provider == "custom_base_url":
            base_url = self.base_url_combo.currentText().strip()
            api_key = self.api_key_edit.text().strip()
            parsed = urlparse(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                if force_ui_feedback:
                    self.refresh_models_btn.setEnabled(True)
                    self.show_error_banner(
                        tr("url_invalid_inline", self._ui_lang),
                        focus_widget=self.base_url_combo,
                    )
                return

        self._model_fetch_seq += 1
        req_seq = self._model_fetch_seq

        target_disp = get_provider_display_name(target_provider, self._ui_lang, short=True)
        if force_ui_feedback:
            self.hide_error_banner()
            self.refresh_models_btn.setEnabled(False)
            self.status_label.setText(tr("fetching_models_live", self._ui_lang, provider=target_disp))
        else:
            self.status_label.setText(tr("fetching_models_bg", self._ui_lang, provider=target_disp))

        ai_client = self.ai_client
        self_ref = weakref.ref(self)

        def _task() -> List[str]:
            return fetch_models_live_sync(
                target_provider,
                base_url=base_url,
                api_key=api_key,
                timeout=8,
                ai_client=ai_client,
            )

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        if force_ui_feedback:
            self._active_worker = worker

        def _done(models: List[str]) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                if force_ui_feedback:
                    dlg.refresh_models_btn.setEnabled(True)
                if req_seq != dlg._model_fetch_seq or dlg._current_provider_key() != target_provider:
                    return

                prev_text = dlg.model_combo.currentText().strip()
                if is_legacy_fake_model(prev_text):
                    prev_text = ""

                dlg.model_combo.blockSignals(True)
                dlg.model_combo.clear()
                if models:
                    dlg.model_combo.addItems(models)
                    if prev_text and prev_text in models:
                        dlg.model_combo.setCurrentText(prev_text)
                    elif prev_text and not force_ui_feedback:
                        dlg.model_combo.setCurrentText(prev_text)
                    else:
                        dlg.model_combo.setCurrentIndex(0)
                elif prev_text:
                    dlg.model_combo.setCurrentText(prev_text)
                else:
                    dlg.model_combo.setEditText("")
                dlg.model_combo.blockSignals(False)

                dlg._validate_inline_inputs()
                target_disp = get_provider_display_name(target_provider, dlg._ui_lang, short=True)
                if models:
                    dlg.status_label.setText(
                        tr("fetched_models_ok", dlg._ui_lang, count=len(models), provider=target_disp)
                    )
                    if force_ui_feedback:
                        tooltip(tr("fetched_models_tip", dlg._ui_lang, count=len(models)), parent=dlg)
                else:
                    dlg.status_label.setText(tr("fetched_models_empty", dlg._ui_lang))
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                if force_ui_feedback:
                    dlg.refresh_models_btn.setEnabled(True)
                if req_seq != dlg._model_fetch_seq or dlg._current_provider_key() != target_provider:
                    return
                first_line = (err.splitlines()[0] if err else tr("err_connection_generic", dlg._ui_lang)).strip()
                target_disp = get_provider_display_name(target_provider, dlg._ui_lang, short=True)
                if force_ui_feedback:
                    dlg.status_label.setText(tr("fetch_models_err_status", dlg._ui_lang, err=first_line[:100]))
                    dlg.show_error_banner(
                        tr("fetch_models_err_banner", dlg._ui_lang, provider=target_disp, err=first_line[:180])
                    )
                else:
                    dlg.status_label.setText(tr("fetch_models_bg_err", dlg._ui_lang, err=first_line[:85]))
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _on_refresh_models(self) -> None:
        provider = self._current_provider_key()
        self._trigger_async_model_fetch(provider, force_ui_feedback=True)

    # =========================================================================
    # Persistence & Connection Testing
    # =========================================================================

    def _collect_form_updates(self) -> Dict[str, Any]:
        provider = self._current_provider_key()
        model = self.model_combo.currentText().strip()
        if is_legacy_fake_model(model):
            model = ""
        base_url = self.base_url_combo.currentText().strip() or "http://localhost:50298/v1"
        api_key = self.api_key_edit.text().strip()
        ag_acc = str(self.ag_account_combo.currentData() or "auto")
        codex_acc = str(self.codex_account_combo.currentData() or "auto")
        active_acc = ag_acc if provider == "antigravity_oauth" else codex_acc
        lang = self.lang_combo.currentText().strip() or "English"
        ui_lang = normalize_ui_language(self.ui_lang_combo.currentData() or self._ui_lang)
        self._ui_lang = ui_lang
        temp = float(self.temp_spin.value())

        rich_checked = bool(self.default_rich_rule_chk.isChecked())
        zh_checked = bool(self.chinese_pinyin_rule_chk.isChecked())
        default_card_rules = {
            "include_image": rich_checked,
            "include_example": rich_checked,
            "include_audio": rich_checked,
            "include_example_audio": rich_checked,
            "auto_apply_on_new_deck": rich_checked,
            "chinese_auto_pinyin": zh_checked,
            "chinese_include_hanviet": zh_checked,
        }

        updates: Dict[str, Any] = {
            "provider": provider,
            "active_provider": provider,
            "custom_base_url": base_url,
            "base_url": base_url,
            "custom_api_key": api_key,
            "api_key": api_key,
            "antigravity_client_id": self.ag_client_id_edit.text().strip(),
            "antigravity_client_secret": self.ag_client_secret_edit.text().strip(),
            "antigravity_oauth_broker_url": self.ag_broker_url_edit.text().strip().rstrip("/"),
            "codex_client_id": self.codex_client_id_edit.text().strip(),
            "antigravity_account_id": ag_acc,
            "codex_account_id": codex_acc,
            "active_account_id": active_acc,
            "ui_language": ui_lang,
            "language": lang,
            "default_language": lang,
            "temperature": temp,
            "default_card_rules": default_card_rules,
        }
        if model:
            updates["model"] = model
            updates["active_model"] = model
        else:
            updates["model"] = ""
            updates["active_model"] = ""
        return updates

    def _apply_ui_to_config_in_memory(self) -> Dict[str, Any]:
        updates = self._collect_form_updates()
        set_default_card_rules_safe(updates["default_card_rules"], self.config_mgr)
        self._save_config_dict(updates)
        if updates.get("model"):
            try:
                self.config_mgr.set_model(updates["model"], updates["provider"])
            except Exception:
                pass
        return updates

    def _validate_before_action(self, require_model: bool = True) -> bool:
        provider = self._current_provider_key()
        model = self.model_combo.currentText().strip()

        if provider == "custom_base_url":
            base_url = self.base_url_combo.currentText().strip()
            parsed = urlparse(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                self.tabs.setCurrentIndex(2)
                self.show_error_banner(
                    tr("url_invalid_banner", self._ui_lang),
                    focus_widget=self.base_url_combo,
                )
                return False

        if require_model and not model:
            self.show_error_banner(
                tr("model_required_err", self._ui_lang),
                focus_widget=self.model_combo,
            )
            return False

        self.hide_error_banner()
        return True

    def _on_test_connection(self) -> None:
        if is_worker_running(self._active_worker):
            return
        if not self._validate_before_action(require_model=True):
            return
        updates = self._apply_ui_to_config_in_memory()
        provider = updates["provider"]
        prov_disp = get_provider_display_name(provider, self._ui_lang, short=True)
        model = updates["model"]

        self.test_conn_btn.setEnabled(False)
        self.status_label.setText(tr("testing_conn_status", self._ui_lang, provider=prov_disp, model=model))
        self_ref = weakref.ref(self)

        def _task() -> str:
            res = self.ai_client.test_connection()
            if isinstance(res, dict):
                if not res.get("ok", True) and res.get("error"):
                    raise RuntimeError(str(res["error"]))
                return str(res.get("message") or res.get("response") or res)
            return str(res)

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._active_worker = worker

        def _done(reply: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.test_conn_btn.setEnabled(True)
                short_reply = (reply or "OK").replace("\n", " ")[:110]
                dlg.hide_error_banner()
                dlg.status_label.setText(f"✓ {short_reply}")
                tooltip(tr("test_conn_ok_tip", dlg._ui_lang, model=model), parent=dlg)
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.test_conn_btn.setEnabled(True)
                err_prov_disp = get_provider_display_name(provider, dlg._ui_lang, short=True)
                dlg.status_label.setText(tr("test_conn_err_status", dlg._ui_lang, err=err[:100]))
                dlg.show_error_banner(
                    tr("test_conn_err_banner", dlg._ui_lang, provider=err_prov_disp, model=model, err=err[:200])
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _on_save_clicked(self) -> None:
        if not self._validate_before_action(require_model=False):
            return
        updates = self._apply_ui_to_config_in_memory()
        notify_ui_language_changed(updates["ui_language"])
        self.settings_saved.emit()
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass
        shown_model = updates.get("model") or tr("model_auto_label", self._ui_lang)
        prov_disp = get_provider_display_name(updates["provider"], self._ui_lang, short=True)
        tooltip(
            tr("saved_tip", self._ui_lang, provider=prov_disp, model=shown_model),
            parent=self.parent() or self,
        )
        self._cleanup_on_close()
        self.accept()


def open_settings_dialog(parent: Optional[QWidget] = None) -> SettingsDialog:
    dlg = SettingsDialog(parent or mw)
    dlg.exec()
    return dlg
