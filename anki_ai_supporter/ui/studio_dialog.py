"""
Compact AI Deck Studio Dialog for Anki AI Supporter (EGM v2.1).
- Compact 820x550 layout with 0ms cached model loading + non-blocking live model fetch.
- Automatic Rich 12-Field Note Type provisioning (`Ảnh minh họa + Ví dụ + Voice phát âm`) when creating new decks.
- Supports both 1-Click Direct Batch Save (`Tạo & Lưu thẳng`) and Editable Preview Table (`Tạo bản nháp`).
"""

from __future__ import annotations

import html
import json
import urllib.request
import weakref
from typing import Any, Dict, List, Optional, Tuple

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
        from .settings_dialog import _HeadlessQtStub as _HeadlessStub

        QThread = _HeadlessStub  # type: ignore
        QTimer = _HeadlessStub  # type: ignore
        QWidget = _HeadlessStub  # type: ignore
        QDialog = _HeadlessStub  # type: ignore
        QFrame = _HeadlessStub  # type: ignore
        QLabel = _HeadlessStub  # type: ignore
        QPushButton = _HeadlessStub  # type: ignore
        QButtonGroup = _HeadlessStub  # type: ignore
        QCheckBox = _HeadlessStub  # type: ignore
        QComboBox = _HeadlessStub  # type: ignore
        QLineEdit = _HeadlessStub  # type: ignore
        QSpinBox = _HeadlessStub  # type: ignore
        QPlainTextEdit = _HeadlessStub  # type: ignore
        QTextBrowser = _HeadlessStub  # type: ignore
        QStackedWidget = _HeadlessStub  # type: ignore
        QGroupBox = _HeadlessStub  # type: ignore
        QTableWidget = _HeadlessStub  # type: ignore
        QTableWidgetItem = _HeadlessStub  # type: ignore
        QVBoxLayout = _HeadlessStub  # type: ignore
        QHBoxLayout = _HeadlessStub  # type: ignore
        QGridLayout = _HeadlessStub  # type: ignore
        QSizePolicy = _HeadlessStub  # type: ignore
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
from ..oauth_providers import OAuthManager

try:
    from ..media_enrichment import apply_default_rules_to_new_deck, ensure_default_rich_notetype
except Exception:
    apply_default_rules_to_new_deck = None  # type: ignore
    ensure_default_rich_notetype = None  # type: ignore

from ..i18n import (
    CARD_LANGUAGE_PRESETS,
    get_provider_display_name,
    get_short_provider_labels,
    get_ui_language,
    normalize_ui_language,
    qt_escape_amp,
    tr,
)
from .chat_pane import MeaningChatPane
from .settings_dialog import (
    MODEL_INPUT_PLACEHOLDER,
    PROVIDER_LABELS,
    AsyncTaskWorker,
    SettingsDialog,
    apply_pointing_hand_cursors,
    build_pro_max_dialog_qss,
    fetch_models_live_sync,
    get_cached_models_instant,
    get_default_card_rules_safe,
    get_palette_tokens,
    get_svg_icon,
    is_legacy_fake_model,
    register_bg_worker,
)


def _resolve_apply_default_rules_fn() -> Any:
    global apply_default_rules_to_new_deck
    if apply_default_rules_to_new_deck is not None:
        return apply_default_rules_to_new_deck
    try:
        from ..media_enrichment import apply_default_rules_to_new_deck as _fn

        apply_default_rules_to_new_deck = _fn
        return _fn
    except Exception:
        return None


def _resolve_ensure_rich_notetype_fn() -> Any:
    global ensure_default_rich_notetype
    if ensure_default_rich_notetype is not None:
        return ensure_default_rich_notetype
    try:
        from ..media_enrichment import ensure_default_rich_notetype as _fn

        ensure_default_rich_notetype = _fn
        return _fn
    except Exception:
        return None


def _configure_compact_combo(
    combo: Any, min_chars: int = 12, popup_min_width: int = 280
) -> None:
    """Prevent long Anki deck/model names from inflating QComboBox minimumSizeHint."""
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


class StudioDialog(QDialog):
    """Compact AI Deck Studio window for generating and importing flashcards in bulk."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config_mgr = ConfigManager()
        self._ui_lang = get_ui_language(self.config_mgr)
        self.setWindowTitle(tr("studio_title", self._ui_lang))
        self.setMinimumSize(860, 560)
        self.resize(900, 590)

        self.oauth_mgr = OAuthManager(self.config_mgr)
        self.ai_client = AIClient(self.config_mgr, self.oauth_mgr)
        self.card_gen = CardGenerator(self.ai_client, self.config_mgr)

        self._active_worker: Optional[AsyncTaskWorker] = None
        self._save_lookup_worker: Optional[AsyncTaskWorker] = None
        self._bg_workers: List[QThread] = []
        self._model_fetch_seq: int = 0
        self._is_closing: bool = False
        self._mode: str = "batch"
        self._notetypes_cache: List[Dict[str, Any]] = []
        self._current_fields: List[str] = ["Front", "Back"]
        self._deck_context: Dict[str, Any] = {}
        self._tokens = get_palette_tokens()

        self._setup_styles()
        self._build_ui()
        apply_pointing_hand_cursors(self)
        self._load_quick_switcher_state()
        self._load_anki_decks_and_notetypes()

    def closeEvent(self, event: Any) -> None:
        self._is_closing = True
        self._model_fetch_seq += 1
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.mark_closing()
        super().closeEvent(event)

    def reject(self) -> None:
        self._is_closing = True
        self._model_fetch_seq += 1
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.mark_closing()
        super().reject()

    def _setup_styles(self) -> None:
        self._tokens = get_palette_tokens()
        t = self._tokens
        self.setStyleSheet(
            build_pro_max_dialog_qss(t)
            + f"""
            QPushButton#tealPrimaryBtn, QPushButton#generateBtn, QPushButton#importBtn {{
                padding: 4px 8px;
            }}
            QTableWidget {{
                background-color: {t['card']};
                alternate-background-color: {t.get('card_alt', t['background'])};
                color: {t['card_foreground']};
                gridline-color: {t['border']};
            }}
            QHeaderView::section {{
                background-color: {t['muted']};
                color: {t['foreground']};
                border: 1px solid {t['border']};
                padding: 4px 6px;
                font-weight: 600;
            }}
            QTableCornerButton::section {{
                background-color: {t['muted']};
                border: 1px solid {t['border']};
            }}
            """
        )

    def _build_ui(self) -> None:
        t = self._tokens
        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.setContentsMargins(10, 10, 10, 10)

        # 0. Focusable Top Error Banner
        self.error_banner = QFrame()
        self.error_banner.setObjectName("errorBanner")
        self.error_banner.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        try:
            self.error_banner.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
        except Exception:
            pass
        err_layout = QHBoxLayout(self.error_banner)
        err_layout.setContentsMargins(8, 4, 8, 4)
        err_layout.setSpacing(6)

        self.error_banner_label = QLabel("")
        self.error_banner_label.setWordWrap(True)
        err_layout.addWidget(self.error_banner_label, 1)

        self.error_dismiss_btn = QPushButton(qt_escape_amp(tr("close_btn", self._ui_lang)))
        self.error_dismiss_btn.setObjectName("destructiveBtn")
        self.error_dismiss_btn.setMinimumHeight(28)
        self.error_dismiss_btn.clicked.connect(self.hide_error_banner)
        err_layout.addWidget(self.error_dismiss_btn)
        self.error_banner.setVisible(False)
        root.addWidget(self.error_banner)

        # 1. Unified Compact Header Frame (Row 1: Provider + Model + Settings | Row 2: Deck + NoteType)
        header_frame = QFrame()
        header_frame.setObjectName("quickBar")
        header_grid = QGridLayout(header_frame)
        header_grid.setContentsMargins(8, 6, 8, 6)
        header_grid.setSpacing(6)
        header_grid.setColumnStretch(1, 2)
        header_grid.setColumnStretch(3, 3)

        self.source_label = QLabel(tr("studio_source_label", self._ui_lang))
        header_grid.addWidget(self.source_label, 0, 0)
        self.provider_combo = QComboBox()
        _configure_compact_combo(self.provider_combo, min_chars=12, popup_min_width=240)
        for key, label in get_short_provider_labels(self._ui_lang):
            self.provider_combo.addItem(label, key)
        self.provider_combo.currentIndexChanged.connect(self._on_quick_provider_changed)
        header_grid.addWidget(self.provider_combo, 0, 1)

        self.model_label = QLabel(tr("studio_model_label", self._ui_lang))
        header_grid.addWidget(self.model_label, 0, 2)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        _configure_compact_combo(self.model_combo, min_chars=14, popup_min_width=320)
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(
                tr("model_input_placeholder", self._ui_lang)
            )
        self.model_combo.currentTextChanged.connect(self._on_quick_model_changed)
        header_grid.addWidget(self.model_combo, 0, 3)

        top_btns = QHBoxLayout()
        top_btns.setSpacing(4)
        self.refresh_models_btn = QPushButton("")
        self.refresh_models_btn.setMinimumWidth(34)
        self.refresh_models_btn.setMinimumHeight(28)
        self.refresh_models_btn.setIcon(get_svg_icon("refresh", t["primary"], 14))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", self._ui_lang))
        self.refresh_models_btn.clicked.connect(self._on_refresh_models_clicked)
        top_btns.addWidget(self.refresh_models_btn)

        self.settings_btn = QPushButton(qt_escape_amp(tr("studio_settings_btn", self._ui_lang)))
        self.settings_btn.setMinimumHeight(28)
        self.settings_btn.setIcon(get_svg_icon("settings", t["primary"], 14))
        self.settings_btn.clicked.connect(self._on_open_settings)
        top_btns.addWidget(self.settings_btn)
        header_grid.addLayout(top_btns, 0, 4)

        # Hidden widgets kept for test/attribute compatibility
        self.account_combo = QComboBox()
        self.account_combo.setVisible(False)
        self.conn_badge = QLabel("")
        self.conn_badge.setVisible(False)

        self.deck_label = QLabel(tr("studio_deck_label", self._ui_lang))
        header_grid.addWidget(self.deck_label, 1, 0)
        deck_box = QHBoxLayout()
        deck_box.setSpacing(4)
        self.deck_combo = QComboBox()
        _configure_compact_combo(self.deck_combo, min_chars=12, popup_min_width=320)
        self.deck_combo.currentIndexChanged.connect(self._on_deck_changed)
        deck_box.addWidget(self.deck_combo, 1)

        self.new_deck_btn = QPushButton("+")
        self.new_deck_btn.setMinimumWidth(34)
        self.new_deck_btn.setMinimumHeight(28)
        self.new_deck_btn.setToolTip(tr("studio_new_deck_tip", self._ui_lang))
        self.new_deck_btn.clicked.connect(self._on_create_new_deck)
        deck_box.addWidget(self.new_deck_btn)
        header_grid.addLayout(deck_box, 1, 1)

        self.notetype_label = QLabel(tr("studio_notetype_label", self._ui_lang))
        header_grid.addWidget(self.notetype_label, 1, 2)
        self.notetype_combo = QComboBox()
        _configure_compact_combo(self.notetype_combo, min_chars=14, popup_min_width=320)
        self.notetype_combo.currentIndexChanged.connect(self._on_notetype_changed)
        header_grid.addWidget(self.notetype_combo, 1, 3, 1, 2)

        self.deck_context_label = QLabel("")
        self.deck_context_label.setWordWrap(True)
        header_grid.addWidget(self.deck_context_label, 2, 0, 1, 5)
        self.fields_pills_label = QLabel("")
        self.fields_pills_label.setVisible(False)

        root.addWidget(header_frame)

        # 1b. Mode Switcher Row: Batch Cards (index 0, default) | Meaning Chat (index 1)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.mode_batch_btn = QPushButton(qt_escape_amp(tr("studio_mode_batch", self._ui_lang)))
        self.mode_batch_btn.setObjectName("modeTabBtn")
        self.mode_batch_btn.setCheckable(True)
        self.mode_batch_btn.setChecked(True)
        self.mode_batch_btn.setMinimumHeight(28)
        self.mode_batch_btn.setIcon(get_svg_icon("layers", t.get("on_primary", "#FFFFFF"), 14))
        self.mode_batch_btn.clicked.connect(lambda: self.set_mode("batch"))
        self.mode_group.addButton(self.mode_batch_btn)
        mode_row.addWidget(self.mode_batch_btn)

        self.mode_chat_btn = QPushButton(qt_escape_amp(tr("studio_mode_chat", self._ui_lang)))
        self.mode_chat_btn.setObjectName("modeTabBtn")
        self.mode_chat_btn.setCheckable(True)
        self.mode_chat_btn.setChecked(False)
        self.mode_chat_btn.setMinimumHeight(28)
        self.mode_chat_btn.setIcon(get_svg_icon("message", t["muted_foreground"], 14))
        self.mode_chat_btn.clicked.connect(lambda: self.set_mode("chat"))
        self.mode_group.addButton(self.mode_chat_btn)
        mode_row.addWidget(self.mode_chat_btn)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        self.mode_stack = QStackedWidget()
        self.batch_mode_page = QWidget()
        batch_layout = QVBoxLayout(self.batch_mode_page)
        batch_layout.setContentsMargins(0, 0, 0, 0)
        batch_layout.setSpacing(6)

        # 2. Compact Prompt Input & 1-Click Controls
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(tr("studio_prompt_ph", self._ui_lang))
        self.prompt_edit.setMinimumHeight(64)
        self.prompt_edit.setMaximumHeight(90)
        batch_layout.addWidget(self.prompt_edit)

        options_row = QHBoxLayout()
        options_row.setSpacing(6)
        self.count_label = QLabel(tr("studio_count_label", self._ui_lang))
        options_row.addWidget(self.count_label)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 100)
        self.count_spin.setValue(5)
        self.count_spin.setMinimumHeight(28)
        try:
            self.count_spin.setFixedWidth(58)
        except Exception:
            pass
        options_row.addWidget(self.count_spin)

        self.lang_label = QLabel(tr("studio_lang_label", self._ui_lang))
        options_row.addWidget(self.lang_label)
        self.lang_combo = QComboBox()
        self.lang_combo.setEditable(True)
        _configure_compact_combo(self.lang_combo, min_chars=12, popup_min_width=240)
        self.lang_combo.setMinimumWidth(150)
        self.lang_combo.addItems(list(CARD_LANGUAGE_PRESETS))
        self.lang_combo.currentTextChanged.connect(lambda _t: self._refresh_chat_context_badges())
        options_row.addWidget(self.lang_combo, 2)

        self.tags_label = QLabel(tr("studio_tags_label", self._ui_lang))
        options_row.addWidget(self.tags_label)
        self.tags_edit = QLineEdit("ai_generated")
        self.tags_edit.setMinimumWidth(115)
        self.tags_edit.setMinimumHeight(28)
        options_row.addWidget(self.tags_edit, 1)
        batch_layout.addLayout(options_row)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(6)
        self.rule_hint_label = QLabel(
            f"<span style='color:{t['muted_foreground']};font-size:11.5px;'>"
            f"{html.escape(tr('studio_rule_hint', self._ui_lang))}</span>"
        )
        controls_row.addWidget(self.rule_hint_label)
        controls_row.addStretch(1)

        on_primary = t.get("on_primary", "#FFFFFF")
        on_accent = t.get("on_accent", "#FFFFFF")

        self.quick_one_word_btn = QPushButton(qt_escape_amp(tr("studio_btn_one_word", self._ui_lang)))
        self.quick_one_word_btn.setObjectName("tealPrimaryBtn")
        self.quick_one_word_btn.setMinimumHeight(30)
        self.quick_one_word_btn.setIcon(get_svg_icon("bolt", on_primary, 14))
        self.quick_one_word_btn.clicked.connect(self._on_generate_one_new_word_for_deck)
        controls_row.addWidget(self.quick_one_word_btn)

        self.generate_btn = QPushButton(qt_escape_amp(tr("studio_btn_preview", self._ui_lang)))
        self.generate_btn.setObjectName("generateBtn")
        self.generate_btn.setMinimumHeight(30)
        self.generate_btn.setIcon(get_svg_icon("sparkles", on_accent, 14))
        self.generate_btn.clicked.connect(lambda: self._on_generate_preview(auto_import=False))
        controls_row.addWidget(self.generate_btn)

        self.direct_save_btn = QPushButton(
            qt_escape_amp(tr("studio_btn_direct_save", self._ui_lang))
        )
        self.direct_save_btn.setObjectName("importBtn")
        self.direct_save_btn.setMinimumHeight(30)
        self.direct_save_btn.setIcon(get_svg_icon("send", on_primary, 14))
        self.direct_save_btn.clicked.connect(lambda: self._on_generate_preview(auto_import=True))
        controls_row.addWidget(self.direct_save_btn)

        for _btn in (self.quick_one_word_btn, self.generate_btn, self.direct_save_btn):
            try:
                _btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            except Exception:
                pass

        batch_layout.addLayout(controls_row)

        # 3. Preview Table Area
        self.table = QTableWidget(0, 3)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setDefaultSectionSize(30)
        batch_layout.addWidget(self.table, 1)

        self.mode_stack.addWidget(self.batch_mode_page)

        # Page 1: Meaning Lookup Chat Mode
        self.chat_mode_page = QWidget()
        chat_page_layout = QVBoxLayout(self.chat_mode_page)
        chat_page_layout.setContentsMargins(0, 0, 0, 0)
        chat_page_layout.setSpacing(6)
        self.chat_pane = MeaningChatPane(
            ai_client=self.ai_client,
            config_mgr=self.config_mgr,
            bg_workers=self._bg_workers,
            get_context_fn=self._get_chat_context,
            on_save_card_fn=self._on_save_card_from_chat,
            on_status_fn=self._on_chat_status,
            allow_draft=False,
            on_cards_saved_fn=lambda deck: (
                self._on_deck_changed(self.deck_combo.currentIndex())
                if deck == self.deck_combo.currentText().strip()
                else None
            ),
            parent=self.chat_mode_page,
        )
        chat_page_layout.addWidget(self.chat_pane, 1)
        self.mode_stack.addWidget(self.chat_mode_page)
        self.mode_stack.setCurrentIndex(0)

        root.addWidget(self.mode_stack, 1)

        # 4. Compact Footer Bar
        footer_row = QHBoxLayout()
        footer_row.setSpacing(6)

        self.select_all_btn = QPushButton(qt_escape_amp(tr("studio_btn_select_all", self._ui_lang)))
        self.select_all_btn.setMinimumHeight(30)
        self.select_all_btn.clicked.connect(lambda: self._set_all_rows_checked(True))
        footer_row.addWidget(self.select_all_btn)

        self.remove_btn = QPushButton(qt_escape_amp(tr("studio_btn_remove", self._ui_lang)))
        self.remove_btn.setObjectName("destructiveBtn")
        self.remove_btn.setMinimumHeight(30)
        self.remove_btn.clicked.connect(self._remove_checked_rows)
        footer_row.addWidget(self.remove_btn)

        self.status_label = QLabel(tr("studio_ready", self._ui_lang))
        self.status_label.setWordWrap(True)
        footer_row.addWidget(self.status_label, 1)

        self.close_btn = QPushButton(qt_escape_amp(tr("close_btn", self._ui_lang)))
        self.close_btn.setMinimumHeight(30)
        self.close_btn.clicked.connect(self.reject)
        footer_row.addWidget(self.close_btn)

        self.import_btn = QPushButton(qt_escape_amp(tr("studio_btn_import", self._ui_lang)))
        self.import_btn.setObjectName("importBtn")
        self.import_btn.setMinimumHeight(30)
        self.import_btn.setIcon(get_svg_icon("check", on_primary, 14))
        self.import_btn.clicked.connect(self._on_add_to_anki)
        footer_row.addWidget(self.import_btn)

        root.addLayout(footer_row)

    def _sync_dialog_geometry(self) -> None:
        try:
            if self.layout() is not None:
                self.layout().activate()
            needed_h = int(self.sizeHint().height())
            if needed_h > self.height():
                self.resize(max(self.width(), 860), min(760, needed_h + 8))
        except Exception:
            pass

    def show_error_banner(self, message: str, focus_widget: Optional[QWidget] = None) -> None:
        self.error_banner_label.setText(f"⚠ {message}")
        self.error_banner.setVisible(True)
        self._sync_dialog_geometry()
        if focus_widget is not None:
            focus_widget.setFocus()
        else:
            self.error_banner.setFocus()

    def hide_error_banner(self) -> None:
        self.error_banner.setVisible(False)
        self.error_banner_label.setText("")
        self._sync_dialog_geometry()

    def _get_config(self) -> Dict[str, Any]:
        if hasattr(self.config_mgr, "get_config"):
            return dict(self.config_mgr.get_config() or {})
        return {}

    def _update_config(self, updates: Dict[str, Any]) -> None:
        if hasattr(self.config_mgr, "update_config"):
            self.config_mgr.update_config(updates)

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-translate StudioDialog controls live when UI language changes."""
        code = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self._ui_lang = code
        t = self._tokens
        self.setWindowTitle(tr("studio_title", code))
        self.error_dismiss_btn.setText(qt_escape_amp(tr("close_btn", code)))
        self.source_label.setText(tr("studio_source_label", code))
        self.model_label.setText(tr("studio_model_label", code))
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", code))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", code))
        self.settings_btn.setText(qt_escape_amp(tr("studio_settings_btn", code)))
        self.deck_label.setText(tr("studio_deck_label", code))
        self.new_deck_btn.setToolTip(tr("studio_new_deck_tip", code))
        self.notetype_label.setText(tr("studio_notetype_label", code))
        self.prompt_edit.setPlaceholderText(tr("studio_prompt_ph", code))
        self.count_label.setText(tr("studio_count_label", code))
        self.lang_label.setText(tr("studio_lang_label", code))
        self.tags_label.setText(tr("studio_tags_label", code))
        self.rule_hint_label.setText(
            f"<span style='color:{t['muted_foreground']};font-size:11.5px;'>"
            f"{html.escape(tr('studio_rule_hint', code))}</span>"
        )
        self.quick_one_word_btn.setText(qt_escape_amp(tr("studio_btn_one_word", code)))
        self.generate_btn.setText(qt_escape_amp(tr("studio_btn_preview", code)))
        self.direct_save_btn.setText(qt_escape_amp(tr("studio_btn_direct_save", code)))
        self.select_all_btn.setText(qt_escape_amp(tr("studio_btn_select_all", code)))
        self.remove_btn.setText(qt_escape_amp(tr("studio_btn_remove", code)))
        self.close_btn.setText(qt_escape_amp(tr("close_btn", code)))
        self.import_btn.setText(qt_escape_amp(tr("studio_btn_import", code)))
        self.mode_batch_btn.setText(qt_escape_amp(tr("studio_mode_batch", code)))
        self.mode_chat_btn.setText(qt_escape_amp(tr("studio_mode_chat", code)))
        self._sync_mode_button_icons()
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.retranslate_ui(code)
        self.status_label.setText(tr("studio_ready", code))

        cur_prov = str(self.provider_combo.currentData() or "antigravity_oauth")
        self.provider_combo.blockSignals(True)
        for i, (key, label) in enumerate(get_short_provider_labels(code)):
            if i < self.provider_combo.count():
                self.provider_combo.setItemText(i, label)
                self.provider_combo.setItemData(i, key)
            if key == cur_prov:
                self.provider_combo.setCurrentIndex(i)
        self.provider_combo.blockSignals(False)

        if self.deck_combo.count() > 0:
            self._on_deck_changed(self.deck_combo.currentIndex())

    def _sync_mode_button_icons(self) -> None:
        t = self._tokens
        on_primary = t.get("on_primary", "#FFFFFF")
        is_chat = self._mode == "chat"
        self.mode_batch_btn.setIcon(
            get_svg_icon("layers", t["muted_foreground"] if is_chat else on_primary, 14)
        )
        self.mode_chat_btn.setIcon(
            get_svg_icon("message", on_primary if is_chat else t["muted_foreground"], 14)
        )

    def set_mode(self, mode: str) -> None:
        target = "chat" if str(mode or "").strip().lower() == "chat" else "batch"
        self._mode = target
        is_chat = target == "chat"
        if is_chat:
            self.mode_chat_btn.setChecked(True)
            self.mode_stack.setCurrentIndex(1)
            self._refresh_chat_context_badges()
            self.chat_pane.chat_input.setFocus()
        else:
            self.mode_batch_btn.setChecked(True)
            self.mode_stack.setCurrentIndex(0)
        self.select_all_btn.setVisible(not is_chat)
        self.remove_btn.setVisible(not is_chat)
        self.import_btn.setVisible(not is_chat)
        self._sync_mode_button_icons()

    def _refresh_chat_context_badges(self) -> None:
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.refresh_context_badges()

    def _get_chat_context(self) -> Tuple[str, str, List[str], List[str], str, str, str]:
        deck_name = self.deck_combo.currentText().strip() or "TOEIC"
        nt_data = self.notetype_combo.currentData() or {}
        nt_name = str(nt_data.get("name") or self._deck_context.get("note_type_name") or "Basic")
        field_names = list(self._current_fields or ["Front", "Back"])
        existing_words = list(self._deck_context.get("existing_words") or [])
        provider = str(self.provider_combo.currentData() or ConfigManager.get_provider()).strip()
        model = self.model_combo.currentText().strip()
        if is_legacy_fake_model(model):
            model = ""
        card_lang = self.lang_combo.currentText().strip() or ConfigManager.get_card_language()
        return deck_name, nt_name, field_names, existing_words, provider, model, card_lang

    def _on_chat_status(self, text: str, is_error: bool = False) -> None:
        if is_error:
            self.show_error_banner(text)
        else:
            self.hide_error_banner()
            self.status_label.setText(text)

    def _on_save_card_from_chat(self, term: str, context_note: str, _auto_save: bool) -> None:
        try:
            if self._save_lookup_worker is not None and self._save_lookup_worker.isRunning():
                return
        except RuntimeError:
            self._save_lookup_worker = None

        deck_name, nt_name, field_names, existing_words, provider, model_name, card_lang = (
            self._get_chat_context()
        )
        if not model_name:
            self.show_error_banner(tr("studio_model_required", self._ui_lang), focus_widget=self.model_combo)
            return

        deck_id = int(self.deck_combo.currentData() or 1)
        nt_data = self.notetype_combo.currentData() or {}
        notetype_id = nt_data.get("id")
        sample_notes = self._deck_context.get("sample_notes") or []
        tags = [t.strip() for t in self.tags_edit.text().split() if t.strip()] or ["ai_generated"]
        extra = (
            f"Match the exact word sense and nuance explained in this lookup note:\n{context_note}"
            if context_note
            else ""
        )

        self.chat_pane.set_saving_busy(True)
        self.status_label.setText(
            tr("dock_saving_lookup_status", self._ui_lang, term=term or "card")
        )
        self_ref = weakref.ref(self)

        def _task() -> Dict[str, str]:
            if term and len(term.split()) <= 4:
                seed: Dict[str, str] = {f: "" for f in field_names}
                hw_key = next(
                    (
                        f
                        for f in field_names
                        if f.strip().lower()
                        in ("hanzi", "target word", "word", "front", "term", "vocabulary")
                    ),
                    field_names[0],
                )
                seed[hw_key] = term
                return self.card_gen.autofill_note_fields(
                    note_type_name=nt_name,
                    current_fields_dict=seed,
                    language=card_lang,
                    provider=provider,
                    model=model_name,
                    overwrite_existing=False,
                    deck_name=deck_name,
                    sample_notes=sample_notes,
                    existing_words=existing_words,
                    extra_instructions=extra,
                )
            cards = self.card_gen.generate_cards_batch(
                topic_or_text=term or context_note[:120],
                note_type_name=nt_name,
                field_names=field_names,
                count=1,
                language=card_lang,
                extra_instructions=extra,
                provider=provider,
                model=model_name,
                deck_name=deck_name,
                sample_notes=sample_notes,
                existing_words=existing_words,
            )
            if not cards:
                raise RuntimeError(tr("studio_no_cards_err", self._ui_lang))
            return cards[0]

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._save_lookup_worker = worker

        def _done(card: Dict[str, str]) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.chat_pane.set_saving_busy(False)
                if mw is not None and getattr(mw, "col", None) is not None:
                    model_obj = (
                        mw.col.models.get(notetype_id)
                        if notetype_id
                        else mw.col.models.by_name(nt_name)
                    ) or mw.col.models.by_name(nt_name)
                    if not model_obj:
                        raise RuntimeError(tr("studio_notetype_missing", dlg._ui_lang, nt=nt_name))
                    note = mw.col.new_note(model_obj)
                    for f_name, f_val in card.items():
                        if f_name in note:
                            note[f_name] = str(f_val or "")
                    for tag in tags:
                        note.add_tag(tag)
                    try:
                        mw.col.add_note(note, deck_id)
                    except AttributeError:
                        note.model()["did"] = deck_id
                        mw.col.addNote(note)
                    try:
                        mw.reset()
                    except Exception:
                        pass
                else:
                    dlg._ankiconnect_invoke(
                        "addNotes",
                        {
                            "notes": [
                                {
                                    "deckName": deck_name,
                                    "modelName": nt_name,
                                    "fields": card,
                                    "tags": tags,
                                    "options": {"allowDuplicate": True},
                                }
                            ]
                        },
                    )
                dlg._on_deck_changed(dlg.deck_combo.currentIndex())
                dlg.status_label.setText(
                    tr("studio_saved_status", dlg._ui_lang, count=1, deck=deck_name)
                )
                tooltip(tr("studio_saved_tip", dlg._ui_lang, count=1, deck=deck_name), parent=dlg)
            except Exception as exc:
                dlg.chat_pane.set_saving_busy(False)
                dlg.show_error_banner(tr("studio_save_err", dlg._ui_lang, err=exc))

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.chat_pane.set_saving_busy(False)
                dlg.show_error_banner(
                    tr("studio_gen_err_banner", dlg._ui_lang, model=model_name, err=err[:220])
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _load_quick_switcher_state(self) -> None:
        self._ui_lang = get_ui_language(self.config_mgr)
        self.retranslate_ui(self._ui_lang)
        cfg = self._get_config()
        provider = str(cfg.get("provider") or cfg.get("active_provider") or "antigravity_oauth")

        self.provider_combo.blockSignals(True)
        for i, (key, _) in enumerate(get_short_provider_labels(self._ui_lang)):
            if key == provider:
                self.provider_combo.setCurrentIndex(i)
                break
        self.provider_combo.blockSignals(False)

        lang = cfg.get("language") or cfg.get("default_language") or "English"
        self.lang_combo.setCurrentText(str(lang))

        saved_model = ""
        try:
            saved_model = str(self.config_mgr.get_model(provider) or "")
        except Exception:
            saved_model = str(cfg.get("model") or cfg.get("active_model") or "")
        if is_legacy_fake_model(saved_model):
            saved_model = ""

        self._populate_quick_models(provider, preferred_model=saved_model, trigger_live=False)

    def _populate_quick_models(
        self, provider: str, preferred_model: str = "", trigger_live: bool = False
    ) -> None:
        """0ms instant model population from cache; auto-fetches in background if empty or requested."""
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
            self.refresh_models_btn.setEnabled(False)
            prov_disp = get_provider_display_name(provider, self._ui_lang, short=True)
            self.status_label.setText(tr("fetching_models_live", self._ui_lang, provider=prov_disp))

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
                    if prev_text and prev_text in models:
                        dlg.model_combo.setCurrentText(prev_text)
                    elif prev_text and not manual:
                        dlg.model_combo.setCurrentText(prev_text)
                    else:
                        dlg.model_combo.setCurrentIndex(0)
                elif prev_text:
                    dlg.model_combo.setCurrentText(prev_text)
                else:
                    dlg.model_combo.setEditText("")
                dlg.model_combo.blockSignals(False)
                dlg._persist_quick_bar_selection()

                if manual:
                    prov_disp = get_provider_display_name(provider, dlg._ui_lang, short=True)
                    dlg.status_label.setText(
                        tr("fetched_models_ok", dlg._ui_lang, count=len(models), provider=prov_disp)
                    )
                    tooltip(tr("fetched_models_tip", dlg._ui_lang, count=len(models)), parent=dlg)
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
                    prov_disp = get_provider_display_name(provider, dlg._ui_lang, short=True)
                    dlg.status_label.setText(
                        tr("fetch_models_err_status", dlg._ui_lang, err=first_line[:95])
                    )
                    dlg.show_error_banner(
                        tr(
                            "fetch_models_err_banner",
                            dlg._ui_lang,
                            provider=prov_disp,
                            err=first_line[:180],
                        )
                    )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _persist_quick_bar_selection(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        model = self.model_combo.currentText().strip()
        if is_legacy_fake_model(model):
            model = ""
        updates: Dict[str, Any] = {
            "provider": provider,
            "active_provider": provider,
        }
        if model:
            updates["model"] = model
            updates["active_model"] = model
            try:
                self.config_mgr.set_model(model, provider)
            except Exception:
                pass
        self._update_config(updates)

    def _on_quick_provider_changed(self, _index: int) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        saved_m = ""
        try:
            saved_m = str(self.config_mgr.get_model(provider) or "")
        except Exception:
            saved_m = ""
        self._populate_quick_models(provider, preferred_model=saved_m, trigger_live=True)
        self._persist_quick_bar_selection()

    def _on_quick_model_changed(self, _text: str) -> None:
        self._persist_quick_bar_selection()

    def _on_refresh_models_clicked(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._trigger_async_model_fetch(provider, manual=True)

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self)
        dlg.settings_saved.connect(self._load_quick_switcher_state)
        dlg.exec()

    def _load_anki_decks_and_notetypes(self, select_deck_name: str = "") -> None:
        decks: List[Tuple[str, int]] = []
        notetypes: List[Dict[str, Any]] = []

        if mw is not None and getattr(mw, "col", None) is not None:
            try:
                for d in mw.col.decks.all_names_and_ids():
                    d_name = getattr(d, "name", None) or (d.get("name") if isinstance(d, dict) else str(d))
                    d_id = getattr(d, "id", None) or (d.get("id") if isinstance(d, dict) else 1)
                    decks.append((str(d_name), int(d_id)))
            except Exception:
                for d in mw.col.decks.all():
                    decks.append((str(d.get("name", "Default")), int(d.get("id", 1))))

            try:
                for m in mw.col.models.all_names_and_ids():
                    m_id = getattr(m, "id", None) or (m.get("id") if isinstance(m, dict) else 0)
                    m_name = getattr(m, "name", None) or (m.get("name") if isinstance(m, dict) else "")
                    model_obj = mw.col.models.get(m_id) or mw.col.models.by_name(str(m_name))
                    fields = [str(f.get("name", "")) for f in (model_obj.get("flds", []) if model_obj else [])]
                    if fields:
                        notetypes.append({"id": int(m_id), "name": str(m_name), "fields": fields})
            except Exception:
                for model_obj in mw.col.models.all():
                    fields = [str(f.get("name", "")) for f in model_obj.get("flds", [])]
                    notetypes.append(
                        {
                            "id": int(model_obj.get("id", 0)),
                            "name": str(model_obj.get("name", "Basic")),
                            "fields": fields or ["Front", "Back"],
                        }
                    )
        else:
            try:
                deck_map = self._ankiconnect_invoke("deckNamesAndIds") or {}
                for name, d_id in deck_map.items():
                    decks.append((str(name), int(d_id)))
                model_map = self._ankiconnect_invoke("modelNamesAndIds") or {}
                for m_name, m_id in model_map.items():
                    flds = self._ankiconnect_invoke("modelFieldNames", {"modelName": m_name}) or [
                        "Front",
                        "Back",
                    ]
                    notetypes.append(
                        {"id": int(m_id), "name": str(m_name), "fields": [str(x) for x in flds]}
                    )
            except Exception:
                pass

        if not decks:
            decks = [("TOEIC", 1), ("Default", 2)]
        if not notetypes:
            notetypes = [{"id": 1, "name": "Basic", "fields": ["Front", "Back"]}]

        decks.sort(key=lambda x: (0 if x[0].lower() == "toeic" else 1, x[0].lower()))
        notetypes.sort(key=lambda x: x["name"].lower())

        self.deck_combo.blockSignals(True)
        self.deck_combo.clear()
        sel_deck_idx = 0
        for idx, (name, d_id) in enumerate(decks):
            self.deck_combo.addItem(name, d_id)
            if select_deck_name and name == select_deck_name:
                sel_deck_idx = idx
        self.deck_combo.setCurrentIndex(sel_deck_idx)
        self.deck_combo.blockSignals(False)

        self._notetypes_cache = notetypes
        self.notetype_combo.blockSignals(True)
        self.notetype_combo.clear()
        for nt in notetypes:
            self.notetype_combo.addItem(f"{nt['name']} ({len(nt['fields'])})", nt)
        self.notetype_combo.blockSignals(False)

        if notetypes:
            self._on_notetype_changed(0)
        if decks:
            self._on_deck_changed(self.deck_combo.currentIndex())

    def _ankiconnect_invoke(self, action: str, params: Optional[Dict[str, Any]] = None) -> Any:
        payload = json.dumps({"action": action, "version": 6, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:8765",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("error"):
                raise RuntimeError(str(data["error"]))
            return data.get("result")

    def _select_notetype_by_name(self, nt_name: str, fallback_fields: Optional[List[str]] = None) -> bool:
        clean_target = str(nt_name or "").strip()
        if not clean_target:
            return False
        for i in range(self.notetype_combo.count()):
            nt_data = self.notetype_combo.itemData(i) or {}
            if str(nt_data.get("name") or "") == clean_target:
                self.notetype_combo.setCurrentIndex(i)
                self._on_notetype_changed(i)
                return True
        if fallback_fields:
            nt_obj = {"id": 0, "name": clean_target, "fields": list(fallback_fields)}
            self.notetype_combo.addItem(f"{clean_target} ({len(fallback_fields)})", nt_obj)
            idx = self.notetype_combo.count() - 1
            self.notetype_combo.setCurrentIndex(idx)
            self._on_notetype_changed(idx)
            return True
        return False

    def _on_create_new_deck(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            tr("studio_new_deck_title", self._ui_lang),
            tr("studio_new_deck_prompt", self._ui_lang),
        )
        name = (name or "").strip()
        if not ok or not name:
            return

        deck_id = 1
        try:
            if mw is not None and getattr(mw, "col", None) is not None:
                deck_id = int(mw.col.decks.id(name))
            else:
                deck_id = int(self._ankiconnect_invoke("createDeck", {"deck": name}) or 1)
        except Exception as exc:
            self.show_error_banner(tr("studio_new_deck_err", self._ui_lang, err=exc))
            return

        rich_nt_name = ""
        rich_fields: List[str] = []
        rules = get_default_card_rules_safe(self.config_mgr)
        if rules.get("auto_apply_on_new_deck", True):
            apply_fn = _resolve_apply_default_rules_fn()
            if apply_fn is not None:
                try:
                    res_nt, res_fields = apply_fn(name)
                    rich_nt_name = str(res_nt or "")
                    rich_fields = [str(f) for f in (res_fields or [])]
                except Exception:
                    pass

        # Reload decks & note types so the newly created Rich Note Type is registered & selected
        self._load_anki_decks_and_notetypes(select_deck_name=name)
        found_deck = any(
            self.deck_combo.itemText(i) == name for i in range(self.deck_combo.count())
        )
        if not found_deck:
            self.deck_combo.addItem(name, deck_id)
        self.deck_combo.setCurrentText(name)

        if rich_nt_name:
            self._select_notetype_by_name(rich_nt_name, fallback_fields=rich_fields)
            is_zh_deck = "chinese" in rich_nt_name.lower() or "pinyin" in rich_nt_name.lower()
            rule_desc = (
                tr("studio_rule_zh_desc", self._ui_lang)
                if is_zh_deck
                else tr("studio_rule_rich_desc", self._ui_lang)
            )
            self.status_label.setText(
                tr(
                    "studio_created_deck_status",
                    self._ui_lang,
                    deck=name,
                    rule_desc=rule_desc,
                    fields=len(self._current_fields),
                )
            )
            tooltip(
                tr("studio_created_deck_tip", self._ui_lang, deck=name, rule_desc=rule_desc),
                parent=self,
            )

    def _on_notetype_changed(self, index: int) -> None:
        if index < 0 or index >= self.notetype_combo.count():
            return
        nt = self.notetype_combo.itemData(index) or {}
        fields = list(nt.get("fields") or ["Front", "Back"])
        self._current_fields = fields
        self._rebuild_table_columns(fields)

    def _rebuild_table_columns(self, fields: List[str]) -> None:
        headers = ["✓"] + fields
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setColumnWidth(0, 32)
        for col_idx in range(1, len(headers)):
            self.table.setColumnWidth(col_idx, max(130, int(720 / max(1, len(fields)))))

    def _on_deck_changed(self, _index: int) -> None:
        t = self._tokens
        deck_name = self.deck_combo.currentText().strip()
        if not deck_name:
            return
        ctx = inspect_deck_context(deck_name)
        self._deck_context = ctx
        detected_nt = str(ctx.get("note_type_name") or "").strip()
        total_notes = int(ctx.get("total_notes") or 0)
        tags = ctx.get("tags") or []

        # For empty/new decks (0 notes), auto-select the Default Rich Note Type if rule enabled
        if not detected_nt and total_notes == 0:
            rules = get_default_card_rules_safe(self.config_mgr)
            if rules.get("auto_apply_on_new_deck", True):
                ensure_fn = _resolve_ensure_rich_notetype_fn()
                if ensure_fn is not None:
                    try:
                        rich_nt, rich_fields = ensure_fn(deck_name)
                        if rich_nt:
                            detected_nt = str(rich_nt)
                            self._select_notetype_by_name(detected_nt, fallback_fields=rich_fields)
                    except Exception:
                        pass

        if detected_nt:
            self._select_notetype_by_name(detected_nt)

        if tags:
            self.tags_edit.setText(" ".join(tags[:2]))

        active_nt_data = self.notetype_combo.currentData() or {}
        shown_nt = str(active_nt_data.get("name") or detected_nt or "Basic")
        is_zh_active = any(
            kw in f"{deck_name} {shown_nt}".lower()
            for kw in ("chinese", "tiếng trung", "tieng trung", "hsk", "mandarin", "pinyin", "hanzi", "中文", "汉语")
        )
        mode_hint = (
            tr("studio_zh_context_hint", self._ui_lang)
            if is_zh_active
            else tr("studio_rich_context_hint", self._ui_lang)
        )
        ctx_html = tr(
            "studio_deck_ctx_line",
            self._ui_lang,
            deck=html.escape(deck_name),
            nt=html.escape(shown_nt),
            fields=len(self._current_fields),
            total=total_notes,
            hint=html.escape(mode_hint),
        )
        self.deck_context_label.setText(
            f"<span style='font-size:11.5px;color:{t['muted_foreground']};'>{ctx_html}</span>"
        )
        self._refresh_chat_context_badges()

    def _on_generate_one_new_word_for_deck(self) -> None:
        self.count_spin.setValue(1)
        self.prompt_edit.clear()
        self._on_generate_preview(auto_import=True)

    def _on_generate_preview(self, auto_import: bool = False) -> None:
        try:
            if self._active_worker and self._active_worker.isRunning():
                return
        except RuntimeError:
            self._active_worker = None

        model_name = self.model_combo.currentText().strip()
        if not model_name:
            self.show_error_banner(
                tr("studio_model_required", self._ui_lang),
                focus_widget=self.model_combo,
            )
            return

        self.hide_error_banner()
        deck_name = self.deck_combo.currentText().strip() or "Default"
        topic_or_text = self.prompt_edit.toPlainText().strip()
        count = int(self.count_spin.value())
        if not topic_or_text:
            topic_or_text = (
                f"Generate {count} new non-duplicate vocabulary card(s) suitable for deck '{deck_name}'."
            )

        self._persist_quick_bar_selection()
        nt_data = self.notetype_combo.currentData() or {}
        note_type_name = str(nt_data.get("name") or "Basic")
        field_names = list(self._current_fields)
        language = self.lang_combo.currentText().strip() or "English"
        ctx = (
            self._deck_context
            if self._deck_context.get("deck_name") == deck_name
            else inspect_deck_context(deck_name)
        )
        sample_notes = ctx.get("sample_notes") or []
        existing_words = ctx.get("existing_words") or []

        self.generate_btn.setEnabled(False)
        self.direct_save_btn.setEnabled(False)
        self.quick_one_word_btn.setEnabled(False)
        self.status_label.setText(
            tr("studio_generating", self._ui_lang, model=model_name, count=count, deck=deck_name)
        )
        self_ref = weakref.ref(self)

        def _task() -> List[Dict[str, str]]:
            return self.card_gen.generate_cards_batch(
                topic_or_text=topic_or_text,
                note_type_name=note_type_name,
                field_names=field_names,
                count=count,
                language=language,
                deck_name=deck_name,
                sample_notes=sample_notes,
                existing_words=existing_words,
            )

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._active_worker = worker

        def _done(cards: List[Dict[str, str]]) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.generate_btn.setEnabled(True)
                dlg.direct_save_btn.setEnabled(True)
                dlg.quick_one_word_btn.setEnabled(True)
                if not cards:
                    dlg.show_error_banner(tr("studio_no_cards_err", dlg._ui_lang))
                    return
                dlg._populate_preview_rows(cards, append=False)
                if auto_import:
                    dlg._on_add_to_anki()
                else:
                    dlg.status_label.setText(
                        tr("studio_drafts_ok", dlg._ui_lang, count=len(cards))
                    )
                    tooltip(tr("studio_drafts_tip", dlg._ui_lang, count=len(cards)), parent=dlg)
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dlg = self_ref()
            if dlg is None or dlg._is_closing:
                return
            try:
                dlg.generate_btn.setEnabled(True)
                dlg.direct_save_btn.setEnabled(True)
                dlg.quick_one_word_btn.setEnabled(True)
                dlg.status_label.setText(tr("studio_gen_err_status", dlg._ui_lang, err=err[:100]))
                dlg.show_error_banner(
                    tr("studio_gen_err_banner", dlg._ui_lang, model=model_name, err=err[:220])
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _populate_preview_rows(self, cards: List[Dict[str, Any]], append: bool = False) -> None:
        if not append:
            self.table.setRowCount(0)

        for card in cards:
            row = self.table.rowCount()
            self.table.insertRow(row)

            chk_item = QTableWidgetItem()
            chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk_item.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(row, 0, chk_item)

            for col_idx, field_name in enumerate(self._current_fields, start=1):
                val = card.get(field_name)
                if val is None:
                    for k, v in card.items():
                        if str(k).strip().lower() == field_name.strip().lower():
                            val = v
                            break
                cell = QTableWidgetItem(str(val or ""))
                self.table.setItem(row, col_idx, cell)

    def _set_all_rows_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None:
                item.setCheckState(state)

    def _remove_checked_rows(self) -> None:
        for row in range(self.table.rowCount() - 1, -1, -1):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                self.table.removeRow(row)

    def _on_add_to_anki(self) -> None:
        selected_cards: List[Dict[str, str]] = []
        for row in range(self.table.rowCount()):
            chk = self.table.item(row, 0)
            if chk is not None and chk.checkState() != Qt.CheckState.Checked:
                continue
            field_map: Dict[str, str] = {}
            non_empty = False
            for col_idx, field_name in enumerate(self._current_fields, start=1):
                cell = self.table.item(row, col_idx)
                text = (cell.text() if cell else "").strip()
                field_map[field_name] = text
                if text:
                    non_empty = True
            if non_empty:
                selected_cards.append(field_map)

        if not selected_cards:
            self.show_error_banner(
                tr("studio_no_rows_err", self._ui_lang),
                focus_widget=self.table,
            )
            return

        self.hide_error_banner()
        deck_name = self.deck_combo.currentText().strip() or "Default"
        deck_id = int(self.deck_combo.currentData() or 1)
        nt_data = self.notetype_combo.currentData() or {}
        notetype_name = str(nt_data.get("name") or "Basic")
        notetype_id = nt_data.get("id")
        tags = [t.strip() for t in self.tags_edit.text().split() if t.strip()]

        added_count = 0
        try:
            if mw is not None and getattr(mw, "col", None) is not None:
                model_obj = (
                    mw.col.models.get(notetype_id)
                    if notetype_id
                    else mw.col.models.by_name(notetype_name)
                ) or mw.col.models.by_name(notetype_name)
                if not model_obj:
                    raise RuntimeError(
                        tr("studio_notetype_missing", self._ui_lang, nt=notetype_name)
                    )

                for card_fields in selected_cards:
                    note = mw.col.new_note(model_obj)
                    for f_name, f_val in card_fields.items():
                        if f_name in note:
                            note[f_name] = f_val
                    for tag in tags:
                        note.add_tag(tag)
                    try:
                        mw.col.add_note(note, deck_id)
                    except AttributeError:
                        note.model()["did"] = deck_id
                        mw.col.addNote(note)
                    added_count += 1

                try:
                    mw.reset()
                except Exception:
                    pass
            else:
                notes_payload = [
                    {
                        "deckName": deck_name,
                        "modelName": notetype_name,
                        "fields": card_fields,
                        "tags": tags,
                        "options": {"allowDuplicate": True},
                    }
                    for card_fields in selected_cards
                ]
                res = self._ankiconnect_invoke("addNotes", {"notes": notes_payload}) or []
                added_count = sum(1 for r in res if r is not None)
        except Exception as exc:
            self.show_error_banner(tr("studio_save_err", self._ui_lang, err=exc))
            return

        self._on_deck_changed(self.deck_combo.currentIndex())
        self.status_label.setText(
            tr("studio_saved_status", self._ui_lang, count=added_count, deck=deck_name)
        )
        tooltip(tr("studio_saved_tip", self._ui_lang, count=added_count, deck=deck_name), parent=self)


def open_studio_dialog(parent: Optional[QWidget] = None) -> StudioDialog:
    dlg = StudioDialog(parent or mw)
    dlg.exec()
    return dlg
