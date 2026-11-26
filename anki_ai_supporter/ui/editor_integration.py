"""
Slim 1-Row Editor and Browser Integration for Anki AI Supporter (EGM v2.1).
1. Hooks `gui_hooks.editor_did_init` to mount an ultra-compact 1-row toolbar strip
   (`EditorAIBoxWidget` — `QFrame`, height ~34px) at the top of Anki's Add / Edit window:
   - `[⚡ AI Fill (Ctrl+Shift+G)]` | `[+1 Từ Mới]` | `[Nguồn ▾]` | `[Model ▾ (editable)]` | `[🔄]` | `[⚙]` | `<compact status>`
   - Zero duplicate `word_input` box: reads headword directly from Anki's first field or generates 1 new non-duplicate word.
   - Zero-lag (0ms) cached model population + non-blocking live model fetch via `AsyncTaskWorker`.
2. Hooks `gui_hooks.editor_did_init_buttons` to register `Ctrl+Shift+G` shortcut cleanly.
3. Hooks `gui_hooks.browser_menus_did_init` to add `AI Batch Fill Empty Fields` in Anki Browser.
"""

from __future__ import annotations

import html
import weakref
from typing import Any, Dict, List, Optional

try:
    from aqt import gui_hooks, mw
    from aqt.editor import Editor
    from aqt.qt import *
    from aqt.utils import showInfo, showWarning, tooltip
except ImportError:
    gui_hooks = None
    mw = None
    Editor = Any
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
    except ImportError:
        from .settings_dialog import _HeadlessQtStub as _HeadlessStub

        QThread = _HeadlessStub  # type: ignore
        QTimer = _HeadlessStub  # type: ignore
        QWidget = _HeadlessStub  # type: ignore
        QFrame = _HeadlessStub  # type: ignore
        QLabel = _HeadlessStub  # type: ignore
        QPushButton = _HeadlessStub  # type: ignore
        QCheckBox = _HeadlessStub  # type: ignore
        QComboBox = _HeadlessStub  # type: ignore
        QLineEdit = _HeadlessStub  # type: ignore
        QVBoxLayout = _HeadlessStub  # type: ignore
        QHBoxLayout = _HeadlessStub  # type: ignore
        QSizePolicy = _HeadlessStub  # type: ignore
        QMenu = _HeadlessStub  # type: ignore
        QAction = _HeadlessStub  # type: ignore
        QCursor = _HeadlessStub()  # type: ignore
        QInputDialog = _HeadlessStub()  # type: ignore
        QMessageBox = _HeadlessStub()  # type: ignore
        Qt = _HeadlessStub()  # type: ignore

    def tooltip(msg: str, parent: Any = None) -> None:
        print(f"[Tooltip] {msg}")

    def showInfo(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Info] {title}: {msg}")

    def showWarning(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Warning] {title}: {msg}")


from ..ai_client import AIClient
from ..card_generator import CardGenerator, inspect_deck_context
from ..config_manager import ConfigManager
from ..i18n import (
    get_provider_display_name,
    get_short_provider_labels,
    get_ui_language,
    normalize_ui_language,
    qt_escape_amp,
    register_ui_language_listener,
    tr,
)
from ..oauth_providers import OAuthManager
from .settings_dialog import (
    MODEL_INPUT_PLACEHOLDER,
    PROVIDER_LABELS,
    AsyncTaskWorker,
    apply_pointing_hand_cursors,
    fetch_models_live_sync,
    get_cached_models_instant,
    get_palette_tokens,
    get_svg_icon,
    is_legacy_fake_model,
    open_settings_dialog,
    register_bg_worker,
)
from .studio_dialog import open_studio_dialog

_active_editor_workers: List[QThread] = []
_live_editor_boxes: "weakref.WeakSet[Any]" = weakref.WeakSet()
_editor_lang_listener_registered: bool = False


def _on_ui_language_changed_editor(lang: str) -> None:
    for box in list(_live_editor_boxes):
        try:
            if not getattr(box, "_is_closing", False):
                box.retranslate_ui(lang)
        except RuntimeError:
            pass


def _get_managers() -> tuple[ConfigManager, OAuthManager, AIClient, CardGenerator]:
    cfg_mgr = ConfigManager()
    oauth_mgr = OAuthManager(cfg_mgr)
    ai_client = AIClient(cfg_mgr, oauth_mgr)
    card_gen = CardGenerator(ai_client)
    return cfg_mgr, oauth_mgr, ai_client, card_gen


def _extract_note_fields_dict(note: Any) -> Dict[str, str]:
    fields_dict: Dict[str, str] = {}
    try:
        for k in note.keys():
            fields_dict[str(k)] = str(note[k] or "")
    except Exception:
        model = note.model() if hasattr(note, "model") else {}
        flds = model.get("flds", []) if isinstance(model, dict) else []
        for idx, f in enumerate(flds):
            name = str(f.get("name", f"Field_{idx}"))
            val = note.fields[idx] if idx < len(getattr(note, "fields", [])) else ""
            fields_dict[name] = str(val or "")
    return fields_dict


def _extract_notetype_name(note: Any) -> str:
    try:
        nt = note.note_type() if hasattr(note, "note_type") else note.model()
        if isinstance(nt, dict):
            return str(nt.get("name") or "Basic")
    except Exception:
        pass
    return "Basic"


def _detect_editor_deck_name(editor: Any) -> str:
    deck_name = ""
    try:
        parent_win = getattr(editor, "parentWindow", None)
        if parent_win is not None and hasattr(parent_win, "deckChooser"):
            deck_name = str(parent_win.deckChooser.deckName() or "")
        elif mw is not None and getattr(mw, "col", None) is not None:
            cur_deck = mw.col.decks.current()
            if isinstance(cur_deck, dict):
                deck_name = str(cur_deck.get("name") or "")
    except Exception:
        pass
    return deck_name


def _find_headword_field_key(fields_dict: Dict[str, str]) -> str:
    return next(
        (
            k
            for k in fields_dict.keys()
            if k.strip().lower() in ("target word", "word", "front", "term", "vocabulary", "text")
        ),
        next(iter(fields_dict.keys()), ""),
    )


class EditorAIBoxWidget(QFrame):
    """
    Ultra-compact 1-Row Toolbar Strip mounted at the top of Anki's Add / Edit Card window.
    - Single horizontal row (`height: ~34px`, subtle `1px solid` border, zero bloat):
      `[⚡ AI Fill]` `[+1 Từ Mới]` `[Nguồn ▾]` `[Model ▾]` `[🔄]` `[⚙]` `<status>`
    - Zero duplicate input boxes: reads directly from the note's first field (or generates 1 new word if empty).
    """

    def __init__(self, editor: Editor, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.editor = editor
        self.setObjectName("editorAIBox")

        self.cfg_mgr, self.oauth_mgr, self.ai_client, self.card_gen = _get_managers()
        self._ui_lang = get_ui_language(self.cfg_mgr)
        self._bg_workers: List[QThread] = []
        self._model_fetch_seq: int = 0
        self._is_closing: bool = False
        self._tokens = get_palette_tokens()

        self._apply_box_styles()
        self._build_ui()
        apply_pointing_hand_cursors(self)
        self._load_state_from_config()

        global _editor_lang_listener_registered
        try:
            _live_editor_boxes.add(self)
        except Exception:
            pass
        if not _editor_lang_listener_registered:
            _editor_lang_listener_registered = True
            register_ui_language_listener(_on_ui_language_changed_editor)

    def closeEvent(self, event: Any) -> None:
        self._is_closing = True
        self._model_fetch_seq += 1
        super().closeEvent(event)

    def _apply_box_styles(self) -> None:
        t = get_palette_tokens()
        self._tokens = t
        self.setStyleSheet(
            f"""
            QFrame#editorAIBox {{
                background-color: {t['card']};
                border: 1px solid {t['border']};
                border-radius: 8px;
                padding: 0px;
                margin-bottom: 4px;
                font-family: 'Inter', 'Segoe UI', -apple-system, sans-serif;
                font-size: 12px;
            }}
            QFrame#editorAIBox QLabel {{
                color: {t['foreground']};
                font-size: 11.5px;
            }}
            QFrame#editorAIBox QComboBox {{
                background-color: {t['background']};
                color: {t['foreground']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 2px 6px;
                min-height: 24px;
                max-height: 30px;
                font-size: 11.5px;
            }}
            QFrame#editorAIBox QComboBox QLineEdit {{
                background: transparent;
                border: none;
                padding: 0px;
                margin: 0px;
                min-height: 0px;
            }}
            QFrame#editorAIBox QComboBox QAbstractItemView {{
                background-color: {t['card']};
                color: {t['card_foreground']};
                border: 1px solid {t['border']};
                selection-background-color: {t['primary']};
                selection-color: {t['on_primary']};
                outline: none;
                padding: 4px;
            }}
            QFrame#editorAIBox QComboBox:focus {{
                border: 1.5px solid {t['ring']};
            }}
            QFrame#editorAIBox QPushButton {{
                background-color: {t['background']};
                color: {t['foreground']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 2px 6px;
                min-height: 24px;
                max-height: 30px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QFrame#editorAIBox QPushButton:hover {{
                border-color: {t['primary']};
                color: {t['primary']};
            }}
            QFrame#editorAIBox QPushButton#aiFillCtaBtn {{
                background-color: {t['accent']};
                color: {t.get('on_accent', '#FFFFFF')};
                border: 1px solid {t['accent']};
                font-weight: 700;
            }}
            QFrame#editorAIBox QPushButton#aiFillCtaBtn:hover {{
                background-color: {t.get('accent_hover', '#C2410C')};
                border-color: {t.get('accent_hover', '#C2410C')};
            }}
            QFrame#editorAIBox QPushButton#aiNewWordBtn {{
                background-color: {t['primary']};
                color: {t.get('on_primary', '#FFFFFF')};
                border: 1px solid {t['primary']};
                font-weight: 700;
            }}
            QFrame#editorAIBox QPushButton#aiNewWordBtn:hover {{
                background-color: {t.get('primary_hover', '#0F766E')};
                border-color: {t.get('primary_hover', '#0F766E')};
            }}
            """
        )

    def _build_ui(self) -> None:
        t = self._tokens
        on_accent = t.get("on_accent", "#FFFFFF")
        on_primary = t.get("on_primary", "#FFFFFF")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 3, 4, 3)
        row.setSpacing(3)

        self.fill_all_btn = QPushButton(qt_escape_amp(tr("editor_ai_fill", self._ui_lang)))
        self.fill_all_btn.setObjectName("aiFillCtaBtn")
        self.fill_all_btn.setMinimumHeight(28)
        self.fill_all_btn.setIcon(get_svg_icon("bolt", on_accent, 14))
        self.fill_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fill_all_btn.setToolTip(tr("editor_fill_tip", self._ui_lang))
        self.fill_all_btn.clicked.connect(lambda: self.trigger_ai_fill(force_new_word=False))
        row.addWidget(self.fill_all_btn)

        self.new_word_btn = QPushButton(qt_escape_amp(tr("editor_one_new_word", self._ui_lang)))
        self.new_word_btn.setObjectName("aiNewWordBtn")
        self.new_word_btn.setMinimumHeight(28)
        self.new_word_btn.setIcon(get_svg_icon("sparkles", on_primary, 14))
        self.new_word_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_word_btn.setToolTip(tr("editor_new_word_tip", self._ui_lang))
        self.new_word_btn.clicked.connect(lambda: self.trigger_ai_fill(force_new_word=True))
        row.addWidget(self.new_word_btn)

        self.provider_combo = QComboBox()
        self.provider_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.provider_combo.setMinimumHeight(28)
        try:
            self.provider_combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            self.provider_combo.setMinimumContentsLength(9)
            self.provider_combo.setMaximumWidth(120)
            self.provider_combo.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            if self.provider_combo.view() is not None:
                self.provider_combo.view().setMinimumWidth(210)
        except Exception:
            pass
        provider_icons = ["sparkles", "cpu", "globe"]
        for idx, (key, short_lbl) in enumerate(get_short_provider_labels(self._ui_lang)):
            ic = provider_icons[idx] if idx < len(provider_icons) else "cpu"
            self.provider_combo.addItem(get_svg_icon(ic, t["primary"], 13), short_lbl, key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        row.addWidget(self.provider_combo)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model_combo.setMinimumHeight(28)
        try:
            self.model_combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            self.model_combo.setMinimumContentsLength(12)
            self.model_combo.setMinimumWidth(125)
            self.model_combo.setMaximumWidth(200)
            self.model_combo.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            if self.model_combo.view() is not None:
                self.model_combo.view().setMinimumWidth(280)
        except Exception:
            pass
        self.model_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(
                tr("model_input_placeholder", self._ui_lang)
            )
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        row.addWidget(self.model_combo)

        self.refresh_btn = QPushButton("")
        self.refresh_btn.setMinimumHeight(28)
        try:
            self.refresh_btn.setFixedWidth(30)
        except Exception:
            pass
        self.refresh_btn.setIcon(get_svg_icon("refresh", t["primary"], 13))
        self.refresh_btn.setToolTip(tr("refresh_models_tip", self._ui_lang))
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self._on_refresh_models)
        row.addWidget(self.refresh_btn)

        self.settings_btn = QPushButton("")
        self.settings_btn.setMinimumHeight(28)
        try:
            self.settings_btn.setFixedWidth(30)
        except Exception:
            pass
        self.settings_btn.setIcon(get_svg_icon("settings", t["primary"], 13))
        self.settings_btn.setToolTip(tr("quick_settings_tip", self._ui_lang))
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self._on_open_settings)
        row.addWidget(self.settings_btn)

        self.status_label = QLabel(
            f"<span style='color:{t['muted_foreground']};'>{tr('editor_status_hint', self._ui_lang)}</span>"
        )
        self.status_label.setWordWrap(False)
        try:
            self.status_label.setMinimumWidth(60)
            self.status_label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
        except Exception:
            pass
        row.addWidget(self.status_label, 1)

    def show_inline_error(self, msg: str) -> None:
        t = self._tokens
        self.status_label.setText(
            f"<span style='color:{t['destructive']};font-weight:600;'>⚠ {msg[:95]}</span>"
        )
        tooltip(f"⚠ {msg}", parent=getattr(self.editor, "parentWindow", None) or self)

    def hide_inline_error(self) -> None:
        pass

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-translate editor strip buttons, tooltips, placeholders, provider labels, and hint."""
        code = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self._ui_lang = code
        t = self._tokens
        self.fill_all_btn.setText(qt_escape_amp(tr("editor_ai_fill", code)))
        self.fill_all_btn.setToolTip(tr("editor_fill_tip", code))
        self.new_word_btn.setText(qt_escape_amp(tr("editor_one_new_word", code)))
        self.new_word_btn.setToolTip(tr("editor_new_word_tip", code))
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", code))
        self.refresh_btn.setToolTip(tr("refresh_models_tip", code))
        self.settings_btn.setToolTip(tr("quick_settings_tip", code))
        self.status_label.setText(
            f"<span style='color:{t['muted_foreground']};'>{tr('editor_status_hint', code)}</span>"
        )

        cur_prov = str(self.provider_combo.currentData() or "antigravity_oauth")
        self.provider_combo.blockSignals(True)
        for idx, (key, short_lbl) in enumerate(get_short_provider_labels(code)):
            if idx < self.provider_combo.count():
                self.provider_combo.setItemText(idx, short_lbl)
                self.provider_combo.setItemData(idx, key)
            if key == cur_prov:
                self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.blockSignals(False)

    def _load_state_from_config(self) -> None:
        self._ui_lang = get_ui_language(self.cfg_mgr)
        self.retranslate_ui(self._ui_lang)
        cfg = self.cfg_mgr.get_config() if hasattr(self.cfg_mgr, "get_config") else {}
        provider = str(cfg.get("provider") or cfg.get("active_provider") or "antigravity_oauth")
        try:
            model = str(self.cfg_mgr.get_model(provider) or "")
        except Exception:
            model = str(cfg.get("model") or cfg.get("active_model") or "")
        if is_legacy_fake_model(model):
            model = ""

        self.provider_combo.blockSignals(True)
        for idx, (key, _) in enumerate(get_short_provider_labels(self._ui_lang)):
            if key == provider:
                self.provider_combo.setCurrentIndex(idx)
                break
        self.provider_combo.blockSignals(False)

        self._populate_models(provider, preferred_model=model, trigger_live=False)

    def _populate_models(
        self, provider: str, preferred_model: str = "", trigger_live: bool = False
    ) -> None:
        """0ms instant model population from cache; auto-fetches live models in background if empty."""
        models = get_cached_models_instant(provider, self.ai_client)
        clean_pref = preferred_model.strip() if not is_legacy_fake_model(preferred_model) else ""

        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        if models:
            self.model_combo.addItems(models)
        if clean_pref:
            self.model_combo.setCurrentText(clean_pref)
        elif models:
            self.model_combo.setCurrentIndex(0)
        else:
            self.model_combo.setEditText("")
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(
                tr("model_input_placeholder", self._ui_lang)
            )
        self.model_combo.blockSignals(False)

        if trigger_live or not models:
            self._trigger_async_model_fetch(provider, manual=False)

    def _trigger_async_model_fetch(self, provider: str, manual: bool = False) -> None:
        if self._is_closing:
            return
        self._model_fetch_seq += 1
        req_seq = self._model_fetch_seq
        if manual:
            self.refresh_btn.setEnabled(False)
            prov_disp = get_provider_display_name(provider, self._ui_lang, short=True)
            self.status_label.setText(
                f"<span style='color:{self._tokens['primary']};'>"
                f"{html.escape(tr('editor_fetching_models', self._ui_lang, provider=prov_disp))}</span>"
            )

        ai_client = self.ai_client
        self_ref = weakref.ref(self)

        def _task() -> List[str]:
            return fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        _active_editor_workers.append(worker)

        def _done(models: List[str]) -> None:
            if worker in _active_editor_workers:
                _active_editor_workers.remove(worker)
            box = self_ref()
            if box is None or box._is_closing:
                return
            try:
                if manual:
                    box.refresh_btn.setEnabled(True)
                cur_prov = str(box.provider_combo.currentData() or "antigravity_oauth")
                if req_seq != box._model_fetch_seq or cur_prov != provider:
                    return

                prev_text = box.model_combo.currentText().strip()
                if is_legacy_fake_model(prev_text):
                    prev_text = ""

                box.model_combo.blockSignals(True)
                box.model_combo.clear()
                if models:
                    box.model_combo.addItems(models)
                    if prev_text and prev_text in models:
                        box.model_combo.setCurrentText(prev_text)
                    elif prev_text and not manual:
                        box.model_combo.setCurrentText(prev_text)
                    else:
                        box.model_combo.setCurrentIndex(0)
                elif prev_text:
                    box.model_combo.setCurrentText(prev_text)
                else:
                    box.model_combo.setEditText("")
                box.model_combo.blockSignals(False)
                box._persist_selection()

                if manual:
                    box.status_label.setText(
                        f"<span style='color:{box._tokens['primary']};font-weight:600;'>"
                        f"{html.escape(tr('editor_models_loaded', box._ui_lang, count=len(models)))}</span>"
                    )
                    tooltip(
                        tr("fetched_models_tip", box._ui_lang, count=len(models)),
                        parent=getattr(box.editor, "parentWindow", None),
                    )
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            if worker in _active_editor_workers:
                _active_editor_workers.remove(worker)
            box = self_ref()
            if box is None or box._is_closing:
                return
            try:
                if manual:
                    box.refresh_btn.setEnabled(True)
                if req_seq != box._model_fetch_seq:
                    return
                if manual:
                    first_line = (err.splitlines()[0] if err else tr("err_connection_generic", box._ui_lang)).strip()
                    box.show_inline_error(first_line[:90])
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _persist_selection(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        model = self.model_combo.currentText().strip()
        updates: Dict[str, Any] = {
            "provider": provider,
            "active_provider": provider,
        }
        if model and not is_legacy_fake_model(model):
            updates["model"] = model
            updates["active_model"] = model
            try:
                self.cfg_mgr.set_model(model, provider)
            except Exception:
                pass
        if hasattr(self.cfg_mgr, "update_config"):
            self.cfg_mgr.update_config(updates)
        elif hasattr(self.cfg_mgr, "save_config"):
            cfg = self.cfg_mgr.get_config() if hasattr(self.cfg_mgr, "get_config") else {}
            cfg.update(updates)
            self.cfg_mgr.save_config(cfg)

    def _on_provider_changed(self, _index: int) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        saved_m = ""
        try:
            saved_m = str(self.cfg_mgr.get_model(provider) or "")
        except Exception:
            saved_m = ""
        self._populate_models(provider, preferred_model=saved_m, trigger_live=True)
        self._persist_selection()

    def _on_model_changed(self, _text: str) -> None:
        self._persist_selection()

    def _on_refresh_models(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._trigger_async_model_fetch(provider, manual=True)

    def _on_open_settings(self) -> None:
        dlg = open_settings_dialog(getattr(self.editor, "parentWindow", None) or self)
        if dlg is not None:
            self._load_state_from_config()

    def trigger_ai_fill(self, force_new_word: bool = False) -> None:
        """Run 1-Click AI Fill or Generate 1 New Word for the current Editor Note asynchronously."""
        editor = self.editor
        if editor is None or getattr(editor, "note", None) is None:
            return

        model_name = self.model_combo.currentText().strip()
        if is_legacy_fake_model(model_name):
            model_name = ""
        if not model_name:
            self.show_inline_error(tr("editor_model_required", self._ui_lang))
            return

        self._persist_selection()
        self_ref = weakref.ref(self)

        def _after_flush() -> None:
            note = getattr(editor, "note", None)
            if note is None:
                return

            current_fields = _extract_note_fields_dict(note)
            if not current_fields:
                self.show_inline_error(tr("editor_no_fields_err", self._ui_lang))
                return

            deck_name = _detect_editor_deck_name(editor)
            notetype_name = _extract_notetype_name(note)
            headword_key = _find_headword_field_key(current_fields)

            overwrite_all = force_new_word
            if force_new_word:
                for k in list(current_fields.keys()):
                    current_fields[k] = ""

            non_empty = {k: v.strip() for k, v in current_fields.items() if v and v.strip()}
            empty_keys = [k for k, v in current_fields.items() if not (v and v.strip())]
            target_keys = (
                list(current_fields.keys())
                if (overwrite_all or not non_empty or not empty_keys)
                else empty_keys
            )

            cfg = self.cfg_mgr.get_config() if hasattr(self.cfg_mgr, "get_config") else {}
            language = str(cfg.get("language") or cfg.get("default_language") or "English")
            provider = str(
                self.provider_combo.currentData() or cfg.get("provider") or "antigravity_oauth"
            )
            deck_ctx = inspect_deck_context(deck_name) if deck_name else {}
            sample_notes = deck_ctx.get("sample_notes") or []
            existing_words = deck_ctx.get("existing_words") or []

            self.fill_all_btn.setEnabled(False)
            self.new_word_btn.setEnabled(False)
            self.status_label.setText(
                f"<span style='color:{self._tokens['primary']};font-weight:600;'>"
                f"{html.escape(tr('editor_filling_status', self._ui_lang, model=model_name))}</span>"
            )

            def _task() -> Dict[str, str]:
                return self.card_gen.autofill_note_fields(
                    note_type_name=notetype_name,
                    current_fields_dict=current_fields,
                    language=language,
                    provider=provider,
                    model=model_name,
                    overwrite_existing=overwrite_all or not empty_keys,
                    deck_name=deck_name,
                    sample_notes=sample_notes,
                    existing_words=existing_words,
                )

            worker = AsyncTaskWorker(_task, None)
            register_bg_worker(worker, self._bg_workers)
            _active_editor_workers.append(worker)

            def _done(filled: Dict[str, str]) -> None:
                if worker in _active_editor_workers:
                    _active_editor_workers.remove(worker)
                box = self_ref()
                if box is None or box._is_closing:
                    return
                try:
                    box.fill_all_btn.setEnabled(True)
                    box.new_word_btn.setEnabled(True)

                    if not filled or getattr(editor, "note", None) is None:
                        box.show_inline_error(tr("editor_empty_result", box._ui_lang))
                        return

                    updated_count = 0
                    for f_name in target_keys:
                        val = filled.get(f_name)
                        if val is None:
                            for k, v in filled.items():
                                if str(k).strip().lower() == f_name.strip().lower():
                                    val = v
                                    break
                        if val is not None and str(val).strip():
                            try:
                                editor.note[f_name] = str(val).strip()
                                updated_count += 1
                            except Exception:
                                pass

                    try:
                        if hasattr(editor, "loadNoteKeepingFocus"):
                            editor.loadNoteKeepingFocus()
                        else:
                            editor.loadNote()
                    except Exception:
                        pass

                    head_val = ""
                    if headword_key and headword_key in editor.note:
                        head_val = str(editor.note[headword_key] or "").strip()
                    box.status_label.setText(
                        f"<span style='color:{box._tokens['primary']};font-weight:700;'>"
                        f"{html.escape(tr('editor_filled_status', box._ui_lang, count=updated_count))}"
                        + (f" ({html.escape(head_val)})" if head_val else "")
                        + "</span>"
                    )
                    tooltip(
                        tr("editor_filled_tip", box._ui_lang, count=updated_count),
                        parent=getattr(editor, "parentWindow", None),
                    )
                except RuntimeError:
                    pass

            def _err(err: str) -> None:
                if worker in _active_editor_workers:
                    _active_editor_workers.remove(worker)
                box = self_ref()
                if box is None or box._is_closing:
                    return
                try:
                    box.fill_all_btn.setEnabled(True)
                    box.new_word_btn.setEnabled(True)
                    box.show_inline_error(err[:120])
                except RuntimeError:
                    pass

            worker.succeeded.connect(_done)
            worker.failed.connect(_err)
            worker.start()

        if hasattr(editor, "call_after_note_saved"):
            editor.call_after_note_saved(_after_flush, keepFocus=True)
        else:
            _after_flush()


def on_editor_ai_fill_clicked(editor: Editor) -> None:
    """Triggered via toolbar shortcut `Ctrl+Shift+G`."""
    if editor is None or getattr(editor, "note", None) is None:
        return
    box: Optional[EditorAIBoxWidget] = getattr(editor, "_anki_ai_box_widget", None)
    if box is not None:
        box.trigger_ai_fill(force_new_word=False)
        return
    temp_box = EditorAIBoxWidget(editor)
    temp_box.trigger_ai_fill(force_new_word=False)


def _on_editor_did_init(editor: Editor) -> None:
    """Mount the slim 1-row `EditorAIBoxWidget` strip at the top of Anki's Add / Edit window."""
    if editor is None or getattr(editor, "_anki_ai_box_widget", None) is not None:
        return
    try:
        parent_widget = getattr(editor, "widget", None) or getattr(editor, "parentWindow", None)
        box = EditorAIBoxWidget(editor, parent=parent_widget)
        editor._anki_ai_box_widget = box
        outer_layout = getattr(editor, "outerLayout", None)
        if outer_layout is not None and hasattr(outer_layout, "insertWidget"):
            outer_layout.insertWidget(0, box)
        elif (
            parent_widget is not None
            and hasattr(parent_widget, "layout")
            and parent_widget.layout() is not None
        ):
            parent_widget.layout().insertWidget(0, box)
    except Exception:
        pass


def _on_editor_did_init_buttons(buttons: List[str], editor: Editor) -> None:
    ui_lang = get_ui_language()
    ai_fill_btn = editor.addButton(
        icon=None,
        cmd="anki_ai_supporter_fill",
        func=on_editor_ai_fill_clicked,
        tip=tr("editor_btn_tip", ui_lang),
        label=f"⚡ {tr('editor_ai_fill', ui_lang)}",
        keys="Ctrl+Shift+G",
    )
    buttons.append(ai_fill_btn)


def _on_browser_batch_fill(browser: Any) -> None:
    ui_lang = get_ui_language()
    note_ids = list(browser.selectedNotes()) if hasattr(browser, "selectedNotes") else []
    if not note_ids:
        showWarning(tr("browser_select_note_warn", ui_lang), parent=browser)
        return

    cfg_mgr, _oauth_mgr, _ai_client, card_gen = _get_managers()
    cfg = cfg_mgr.get_config() if hasattr(cfg_mgr, "get_config") else {}
    language = cfg.get("language") or cfg.get("default_language") or "English"
    provider = str(cfg.get("provider") or cfg.get("active_provider") or "antigravity_oauth")
    model_name = str(cfg_mgr.get_model(provider) or "AI")

    work_items: List[tuple[Any, str, Dict[str, str], List[str]]] = []
    for nid in note_ids:
        try:
            note = mw.col.get_note(nid) if hasattr(mw.col, "get_note") else mw.col.getNote(nid)
            fields_dict = _extract_note_fields_dict(note)
            non_empty = {k: v.strip() for k, v in fields_dict.items() if v and v.strip()}
            empty_keys = [k for k, v in fields_dict.items() if not (v and v.strip())]
            if non_empty and empty_keys:
                work_items.append((note, _extract_notetype_name(note), fields_dict, empty_keys))
        except Exception:
            pass

    if not work_items:
        showInfo(tr("browser_no_empty_fields", ui_lang), parent=browser)
        return

    tooltip(
        tr("browser_batch_running", ui_lang, count=len(work_items), model=model_name),
        parent=browser,
    )

    def _task() -> List[tuple[Any, List[str], Dict[str, str]]]:
        results: List[tuple[Any, List[str], Dict[str, str]]] = []
        for note, nt_name, fields_dict, empty_keys in work_items:
            filled = card_gen.autofill_note_fields(
                note_type_name=nt_name,
                current_fields_dict=fields_dict,
                language=language,
            )
            results.append((note, empty_keys, filled or {}))
        return results

    worker = AsyncTaskWorker(_task, None)
    register_bg_worker(worker)
    _active_editor_workers.append(worker)

    def _done(results: List[tuple[Any, List[str], Dict[str, str]]]) -> None:
        if worker in _active_editor_workers:
            _active_editor_workers.remove(worker)

        updated_notes = 0
        for note, empty_keys, filled in results:
            changed = False
            for f_name in empty_keys:
                val = filled.get(f_name)
                if val is None:
                    for k, v in filled.items():
                        if str(k).strip().lower() == f_name.strip().lower():
                            val = v
                            break
                if val and str(val).strip():
                    note[f_name] = str(val).strip()
                    changed = True
            if changed:
                try:
                    if hasattr(mw.col, "update_note"):
                        mw.col.update_note(note)
                    else:
                        note.flush()
                    updated_notes += 1
                except Exception:
                    pass

        try:
            if hasattr(browser, "model") and hasattr(browser.model, "reset"):
                browser.model.reset()
            mw.reset()
        except Exception:
            pass

        tooltip(
            tr("browser_batch_done", ui_lang, updated=updated_notes, total=len(work_items)),
            parent=browser,
        )

    def _err(err: str) -> None:
        if worker in _active_editor_workers:
            _active_editor_workers.remove(worker)
        showWarning(tr("browser_batch_err", ui_lang, err=err), parent=browser)

    worker.succeeded.connect(_done)
    worker.failed.connect(_err)
    worker.start()


def _on_browser_menus_did_init(browser: Any) -> None:
    t = get_palette_tokens()
    ui_lang = get_ui_language()
    action = QAction(
        get_svg_icon("bolt", t["primary"], 16),
        qt_escape_amp(tr("browser_batch_action", ui_lang)),
        browser,
    )
    action.triggered.connect(lambda: _on_browser_batch_fill(browser))

    form = getattr(browser, "form", None)
    if form is not None:
        target_menu = getattr(form, "menu_Notes", None) or getattr(form, "menuEdit", None)
        if target_menu is not None:
            target_menu.addSeparator()
            target_menu.addAction(action)


def setup_editor_and_browser_hooks() -> None:
    if gui_hooks is None:
        return
    if getattr(gui_hooks, "_anki_ai_supporter_hooks_installed", False):
        return
    gui_hooks._anki_ai_supporter_hooks_installed = True

    try:
        if hasattr(gui_hooks, "editor_did_init"):
            gui_hooks.editor_did_init.append(_on_editor_did_init)
    except Exception:
        pass

    try:
        gui_hooks.editor_did_init_buttons.append(_on_editor_did_init_buttons)
    except Exception:
        pass

    try:
        gui_hooks.browser_menus_did_init.append(_on_browser_menus_did_init)
    except Exception:
        pass
