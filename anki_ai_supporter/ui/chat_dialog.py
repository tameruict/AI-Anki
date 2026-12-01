# -*- coding: utf-8 -*-
"""
Dedicated Modeless Vocabulary Chat & Flashcard Command Box (`ChatBoxDialog`).
Opens as a roomy non-modal window (`480x600`, `Ctrl+Shift+C` or Pill Bar Chat button)
so users can ask vocabulary meanings AND command flashcard creation directly in chat
without blocking Anki's Deck Browser or Reviewer.
"""

from __future__ import annotations

import weakref
from typing import Any, Dict, List, Optional, Tuple

try:
    from aqt import mw
    from aqt.qt import *
    from aqt.utils import tooltip
except ImportError:
    mw = None
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
    except ImportError:
        from .settings_dialog import _HeadlessQtStub as _HeadlessStub

        QThread = _HeadlessStub  # type: ignore
        QWidget = _HeadlessStub  # type: ignore
        QDialog = _HeadlessStub  # type: ignore
        QFrame = _HeadlessStub  # type: ignore
        QLabel = _HeadlessStub  # type: ignore
        QPushButton = _HeadlessStub  # type: ignore
        QComboBox = _HeadlessStub  # type: ignore
        QHBoxLayout = _HeadlessStub  # type: ignore
        QVBoxLayout = _HeadlessStub  # type: ignore
        QGridLayout = _HeadlessStub  # type: ignore
        QSizePolicy = _HeadlessStub  # type: ignore
        Qt = _HeadlessStub()  # type: ignore

    def tooltip(msg: str, parent: Any = None) -> None:
        print(f"[Tooltip] {msg}")


from ..ai_client import AIClient
from ..config_manager import ConfigManager
from ..i18n import (
    CARD_LANGUAGE_PRESETS,
    get_provider_display_name,
    get_short_provider_labels,
    get_ui_language,
    normalize_ui_language,
    qt_escape_amp,
    register_ui_language_listener,
    tr,
)
from ..oauth_providers import OAuthManager
from .chat_pane import MeaningChatPane
from .settings_dialog import (
    AsyncTaskWorker,
    SettingsDialog,
    fetch_models_live_sync,
    get_cached_models_instant,
    is_legacy_fake_model,
    register_bg_worker,
)
from .theme import (
    apply_pointing_hand_cursors,
    apply_pro_max_stylesheet,
    get_palette,
    get_svg_icon,
)

_chat_box_instance: Optional["ChatBoxDialog"] = None


def _reset_combo_line_edit_cursor(combo: Any) -> None:
    """Keep editable QComboBox text left-aligned (cursor at start) so long names aren't left-clipped."""
    try:
        le = combo.lineEdit()
        if le is not None and not le.hasFocus():
            le.setCursorPosition(0)
    except Exception:
        pass


def _configure_compact_combo(
    combo: Any, min_chars: int = 10, popup_min_width: int = 250
) -> None:
    try:
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        combo.setMinimumContentsLength(min_chars)
        combo.setMinimumHeight(28)
        combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        view = combo.view()
        if view is not None:
            view.setMinimumWidth(popup_min_width)
    except Exception:
        pass


class ChatBoxDialog(QDialog):
    """
    Modeless Vocabulary Chat & In-Chat Flashcard Command Window (`480x600`).
    Hides rather than destroying state on close so multi-turn conversations stay alive.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config_mgr = ConfigManager()
        self._ui_lang = get_ui_language(self.config_mgr)

        try:
            self.setWindowFlag(Qt.WindowType.Window, True)
            self.setWindowModality(Qt.WindowModality.NonModal)
        except Exception:
            pass

        self.setObjectName("AnkiAIChatBoxDialog")
        self.setWindowTitle(tr("chat_box_title", self._ui_lang))
        self.setMinimumSize(440, 480)
        self.resize(520, 640)

        self.oauth_mgr = OAuthManager(self.config_mgr)
        self.ai_client = AIClient(self.config_mgr, self.oauth_mgr)

        self._bg_workers: List[QThread] = []
        self._model_fetch_seq: int = 0
        self._is_closing: bool = False
        self._current_deck_name: str = "TOEIC"
        self._current_notetype_name: str = "Basic"
        self._current_fields: List[str] = ["Front", "Back"]
        self._current_deck_context: Dict[str, Any] = {}

        self._build_ui()
        apply_pro_max_stylesheet(self)
        self.sync_from_config()
        self.reload_decks()

        self_ref = weakref.ref(self)

        def _on_lang_changed(new_lang: str) -> None:
            dlg = self_ref()
            if dlg is not None:
                dlg.retranslate_ui(new_lang)

        register_ui_language_listener(_on_lang_changed)

    def showEvent(self, event: Any) -> None:
        self._is_closing = False
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.prepare_for_reopen()
        super().showEvent(event)

    def closeEvent(self, event: Any) -> None:
        self._model_fetch_seq += 1
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.stop_lookup()
            self.chat_pane.cancel_card_generation()
        self.hide()
        try:
            event.ignore()
        except Exception:
            pass

    def reject(self) -> None:
        self._model_fetch_seq += 1
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.stop_lookup()
            self.chat_pane.cancel_card_generation()
        self.hide()

    def _build_ui(self) -> None:
        p = get_palette()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)

        # Compact Top Status Banner
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("statusBanner")
        banner_layout = QHBoxLayout(self.banner_frame)
        banner_layout.setContentsMargins(8, 4, 8, 4)
        banner_layout.setSpacing(6)

        self.banner_icon_label = QLabel()
        self.banner_icon_label.setPixmap(get_svg_icon("message", p["primary"], 14).pixmap(14, 14))
        banner_layout.addWidget(self.banner_icon_label)

        self.banner_label = QLabel(tr("chat_box_ready_banner", self._ui_lang))
        self.banner_label.setWordWrap(True)
        banner_layout.addWidget(self.banner_label, 1)
        root.addWidget(self.banner_frame)

        # Compact Header: Deck + Card Lang + Provider + Model + Refresh + Settings
        header_frame = QFrame()
        header_frame.setObjectName("quickBar")
        grid = QGridLayout(header_frame)
        grid.setContentsMargins(8, 6, 8, 6)
        grid.setSpacing(6)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(3, 2)

        self.deck_label = QLabel(tr("dock_deck_label", self._ui_lang))
        grid.addWidget(self.deck_label, 0, 0)
        self.deck_combo = QComboBox()
        _configure_compact_combo(self.deck_combo, min_chars=7, popup_min_width=260)
        self.deck_combo.currentIndexChanged.connect(self._on_deck_changed)
        grid.addWidget(self.deck_combo, 0, 1)

        self.lang_label = QLabel(tr("studio_lang_label", self._ui_lang))
        grid.addWidget(self.lang_label, 0, 2)
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        _configure_compact_combo(self.lang_combo, min_chars=7, popup_min_width=220)
        self.lang_combo.addItems(list(CARD_LANGUAGE_PRESETS))
        self.lang_combo.currentTextChanged.connect(self._on_card_lang_changed)
        grid.addWidget(self.lang_combo, 0, 3)

        self.refresh_decks_btn = QPushButton()
        self.refresh_decks_btn.setMinimumHeight(28)
        self.refresh_decks_btn.setFixedWidth(30)
        self.refresh_decks_btn.setIcon(get_svg_icon("refresh", p["primary"], 14))
        self.refresh_decks_btn.setToolTip(tr("dock_refresh_decks_tip", self._ui_lang))
        self.refresh_decks_btn.clicked.connect(self.reload_decks)
        grid.addWidget(self.refresh_decks_btn, 0, 4)

        self.source_label = QLabel(tr("dock_source_label", self._ui_lang))
        grid.addWidget(self.source_label, 1, 0)
        self.provider_combo = QComboBox()
        _configure_compact_combo(self.provider_combo, min_chars=7, popup_min_width=220)
        for key, label in get_short_provider_labels(self._ui_lang):
            self.provider_combo.addItem(label, key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        grid.addWidget(self.provider_combo, 1, 1)

        self.model_label = QLabel(tr("dock_model_label", self._ui_lang))
        grid.addWidget(self.model_label, 1, 2)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        _configure_compact_combo(self.model_combo, min_chars=7, popup_min_width=280)
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(
                tr("model_input_placeholder", self._ui_lang)
            )
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        grid.addWidget(self.model_combo, 1, 3)

        btn_box = QHBoxLayout()
        btn_box.setSpacing(4)
        self.refresh_models_btn = QPushButton()
        self.refresh_models_btn.setMinimumHeight(28)
        self.refresh_models_btn.setFixedWidth(30)
        self.refresh_models_btn.setIcon(get_svg_icon("refresh", p["primary"], 14))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", self._ui_lang))
        self.refresh_models_btn.clicked.connect(self._on_refresh_models)
        btn_box.addWidget(self.refresh_models_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setMinimumHeight(28)
        self.settings_btn.setFixedWidth(30)
        self.settings_btn.setIcon(get_svg_icon("settings", p["primary"], 14))
        self.settings_btn.setToolTip(tr("quick_settings_tip", self._ui_lang))
        self.settings_btn.clicked.connect(self._on_open_settings)
        btn_box.addWidget(self.settings_btn)
        grid.addLayout(btn_box, 1, 4)

        root.addWidget(header_frame)

        # Shared Meaning Lookup + In-Chat Flashcard Command Pane
        self.chat_pane = MeaningChatPane(
            ai_client=self.ai_client,
            config_mgr=self.config_mgr,
            bg_workers=self._bg_workers,
            get_context_fn=self._get_chat_context,
            on_save_card_fn=lambda _t, _c, _a: None,
            on_status_fn=self.set_banner,
            allow_draft=False,
            on_cards_saved_fn=self._on_cards_saved,
            parent=self,
        )
        root.addWidget(self.chat_pane, 1)

        # Subtle command hint bar
        self.cmd_hint_label = QLabel(tr("chat_box_cmd_hint", self._ui_lang))
        self.cmd_hint_label.setObjectName("mutedLabel")
        self.cmd_hint_label.setWordWrap(True)
        root.addWidget(self.cmd_hint_label)

        # Expose direct references for inspection/testing
        self.chat_history_view = self.chat_pane.chat_history_view
        self.chat_input = self.chat_pane.chat_input
        self.chat_send_btn = self.chat_pane.chat_send_btn
        self.chat_save_card_btn = self.chat_pane.chat_save_card_btn
        self.chat_clear_btn = self.chat_pane.chat_clear_btn

        apply_pointing_hand_cursors(self)

    def set_banner(self, text: str, is_error: bool = False) -> None:
        self.banner_frame.setObjectName("errorBanner" if is_error else "statusBanner")
        p = get_palette()
        icon_name = "alert" if is_error else "message"
        icon_color = p["destructive"] if is_error else p["primary"]
        self.banner_icon_label.setPixmap(get_svg_icon(icon_name, icon_color, 14).pixmap(14, 14))
        self.banner_label.setText(text)
        try:
            st = self.banner_frame.style()
            if st is not None:
                st.unpolish(self.banner_frame)
                st.polish(self.banner_frame)
            self.banner_frame.update()
        except Exception:
            pass

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        code = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self._ui_lang = code
        self.setWindowTitle(tr("chat_box_title", code))
        self.banner_label.setText(tr("chat_box_ready_banner", code))
        self.deck_label.setText(tr("dock_deck_label", code))
        self.lang_label.setText(tr("studio_lang_label", code))
        self.source_label.setText(tr("dock_source_label", code))
        self.model_label.setText(tr("dock_model_label", code))
        self.refresh_decks_btn.setToolTip(tr("dock_refresh_decks_tip", code))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", code))
        self.settings_btn.setToolTip(tr("quick_settings_tip", code))
        self.cmd_hint_label.setText(tr("chat_box_cmd_hint", code))
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", code))

        cur_prov = str(self.provider_combo.currentData() or ConfigManager.get_provider())
        self.provider_combo.blockSignals(True)
        for idx, (k, label) in enumerate(get_short_provider_labels(code)):
            if idx < self.provider_combo.count():
                self.provider_combo.setItemText(idx, label)
                self.provider_combo.setItemData(idx, k)
            if k == cur_prov:
                self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.blockSignals(False)

        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.retranslate_ui(code)

    def sync_from_config(self) -> None:
        self._ui_lang = get_ui_language(self.config_mgr)
        self.retranslate_ui(self._ui_lang)
        provider = ConfigManager.get_provider()
        model = ConfigManager.get_model(provider)
        if is_legacy_fake_model(model):
            model = ""
        card_lang = ConfigManager.get_card_language()

        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentText(str(card_lang or "English"))
        _reset_combo_line_edit_cursor(self.lang_combo)
        self.lang_combo.blockSignals(False)

        self.provider_combo.blockSignals(True)
        for idx, (k, _) in enumerate(get_short_provider_labels(self._ui_lang)):
            if k == provider:
                self.provider_combo.setCurrentIndex(idx)
                break
        self.provider_combo.blockSignals(False)

        self._populate_models(provider, preferred_model=model, trigger_live=False)
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.refresh_context_badges()

    def _populate_models(
        self, provider: str, preferred_model: str = "", trigger_live: bool = False
    ) -> None:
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
        _reset_combo_line_edit_cursor(self.model_combo)
        self.model_combo.blockSignals(False)

        if trigger_live or not models:
            self._trigger_async_model_fetch(provider, manual=False)

    def _trigger_async_model_fetch(self, provider: str, manual: bool = False) -> None:
        self._model_fetch_seq += 1
        req_seq = self._model_fetch_seq
        if manual:
            self.refresh_models_btn.setEnabled(False)
            prov_disp = get_provider_display_name(provider, self._ui_lang, short=True)
            self.set_banner(tr("fetching_models_live", self._ui_lang, provider=prov_disp))

        ai_client = self.ai_client
        self_ref = weakref.ref(self)

        def _task() -> List[str]:
            return fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)

        def _done(models: List[str]) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                if manual:
                    dlg.refresh_models_btn.setEnabled(True)
                cur_prov = str(dlg.provider_combo.currentData() or "antigravity_oauth")
                if req_seq != dlg._model_fetch_seq or cur_prov != provider:
                    return
                prev_text = dlg.model_combo.currentText().strip()
                if is_legacy_fake_model(prev_text):
                    prev_text = ""
                dlg.model_combo.blockSignals(True)
                dlg.model_combo.clear()
                if models:
                    dlg.model_combo.addItems(models)
                    if prev_text and (prev_text in models or not manual):
                        dlg.model_combo.setCurrentText(prev_text)
                    else:
                        dlg.model_combo.setCurrentIndex(0)
                elif prev_text:
                    dlg.model_combo.setCurrentText(prev_text)
                _reset_combo_line_edit_cursor(dlg.model_combo)
                dlg.model_combo.blockSignals(False)
                dlg._persist_provider_and_model()
                if manual:
                    prov_disp = get_provider_display_name(provider, dlg._ui_lang, short=True)
                    dlg.set_banner(
                        tr("fetched_models_ok", dlg._ui_lang, count=len(models), provider=prov_disp)
                    )
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                if manual:
                    dlg.refresh_models_btn.setEnabled(True)
                if req_seq != dlg._model_fetch_seq:
                    return
                if manual:
                    first_line = (err.splitlines()[0] if err else tr("err_connection_generic", dlg._ui_lang)).strip()
                    dlg.set_banner(
                        tr("fetch_models_err_status", dlg._ui_lang, err=first_line[:110]),
                        is_error=True,
                    )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _persist_provider_and_model(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        model = self.model_combo.currentText().strip()
        ConfigManager.set_provider(provider)
        if model and not is_legacy_fake_model(model):
            ConfigManager.set_model(model, provider)

    def _on_provider_changed(self, _index: int) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._populate_models(
            provider, preferred_model=ConfigManager.get_model(provider), trigger_live=True
        )
        self._persist_provider_and_model()

    def _on_model_changed(self, _text: str) -> None:
        _reset_combo_line_edit_cursor(self.model_combo)
        self._persist_provider_and_model()

    def _on_card_lang_changed(self, text: str) -> None:
        _reset_combo_line_edit_cursor(self.lang_combo)
        clean = str(text or "").strip()
        if clean:
            ConfigManager.set("language", clean)
            ConfigManager.set("default_language", clean)
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.refresh_context_badges()

    def _on_refresh_models(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._trigger_async_model_fetch(provider, manual=True)

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self)
        dlg.settings_saved.connect(self.sync_from_config)
        dlg.exec()

    def reload_decks(self) -> None:
        from .quick_box import list_available_decks

        decks = list_available_decks()
        prev_deck = self.deck_combo.currentText().strip() or self._current_deck_name or "TOEIC"
        self.deck_combo.blockSignals(True)
        self.deck_combo.clear()
        sel_idx = 0
        for idx, (d_name, d_id) in enumerate(decks):
            self.deck_combo.addItem(d_name, d_id)
            if d_name == prev_deck:
                sel_idx = idx
        self.deck_combo.setCurrentIndex(sel_idx)
        self.deck_combo.blockSignals(False)
        self._on_deck_changed(sel_idx)

    def select_deck(self, deck_name: str) -> None:
        clean = str(deck_name or "").strip()
        if not clean:
            return
        for i in range(self.deck_combo.count()):
            if self.deck_combo.itemText(i) == clean:
                if self.deck_combo.currentIndex() != i:
                    self.deck_combo.setCurrentIndex(i)
                self._on_deck_changed(i)
                return
        self.deck_combo.addItem(clean, 1)
        self.deck_combo.setCurrentText(clean)
        self._on_deck_changed(self.deck_combo.count() - 1)

    def _on_deck_changed(self, _index: int) -> None:
        from .quick_box import resolve_deck_notetype_and_fields

        deck_name = self.deck_combo.currentText().strip() or "TOEIC"
        self._current_deck_name = deck_name
        nt_name, field_names, ctx = resolve_deck_notetype_and_fields(deck_name)
        self._current_notetype_name = nt_name
        self._current_fields = field_names
        self._current_deck_context = ctx
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.refresh_context_badges()

    def _get_chat_context(self) -> Tuple[str, str, List[str], List[str], str, str, str]:
        provider = str(self.provider_combo.currentData() or ConfigManager.get_provider()).strip()
        model = self.model_combo.currentText().strip() or ConfigManager.get_model(provider)
        if is_legacy_fake_model(model):
            model = ""
        card_lang = self.lang_combo.currentText().strip() or ConfigManager.get_card_language()
        existing_words = list(self._current_deck_context.get("existing_words") or [])
        return (
            self._current_deck_name or "TOEIC",
            self._current_notetype_name or "Basic",
            list(self._current_fields or ["Front", "Back"]),
            existing_words,
            provider,
            model,
            card_lang,
        )

    def _on_cards_saved(self, deck_name: str) -> None:
        if deck_name == self._current_deck_name:
            self._on_deck_changed(self.deck_combo.currentIndex())
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass
        tooltip(tr("quick_added_tip", self._ui_lang, deck=deck_name), parent=self)

    def submit_query(self, query: str) -> None:
        self.chat_pane.submit_query(query)


def get_or_create_chat_box(parent_mw: Any = None) -> Optional[ChatBoxDialog]:
    global _chat_box_instance
    target_mw = parent_mw if parent_mw is not None else mw
    if _chat_box_instance is not None:
        return _chat_box_instance
    try:
        dlg = ChatBoxDialog(target_mw)
        _chat_box_instance = dlg
        return dlg
    except Exception:
        return None


def open_chat_box(
    parent_mw: Any = None,
    initial_query: str = "",
    deck_name: str = "",
) -> Optional[ChatBoxDialog]:
    """Open (or raise) the modeless `ChatBoxDialog`, optionally selecting a deck and sending a query."""
    dlg = get_or_create_chat_box(parent_mw)
    if dlg is None:
        return None
    dlg.sync_from_config()
    if deck_name:
        dlg.select_deck(deck_name)
    dlg.show()
    dlg.raise_()
    try:
        dlg.activateWindow()
    except Exception:
        pass
    if initial_query and initial_query.strip():
        dlg.submit_query(initial_query.strip())
    else:
        dlg.chat_input.setFocus()
    return dlg
