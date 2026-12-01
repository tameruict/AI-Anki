# -*- coding: utf-8 -*-
"""
Shared Meaning Lookup & In-Chat Flashcard Command Pane (`MeaningChatPane`).
Reused by `ChatBoxDialog` (dedicated modeless Chat Box), `AIQuickDockWidget`, and `StudioDialog`.
Supports:
  - Bounded multi-turn vocabulary Q&A (`_chat_worker` + Stop/Cancel)
  - Slash (`/card ...`, `/add ...`) & natural-language flashcard creation commands (`_card_worker`)
  - Strict target-deck resolution (no typo ghost decks) & full-deck duplicate guard
  - Isolated `card_receipt` bubbles (never fed back into LLM turns) with `[Undo]` & `[View in Browser]`
"""

from __future__ import annotations

import html
import re
import threading
import uuid
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from aqt.qt import *
except ImportError:
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
    except ImportError:
        from .settings_dialog import _HeadlessQtStub as _QtStub

        QWidget = _QtStub  # type: ignore
        QFrame = _QtStub  # type: ignore
        QLabel = _QtStub  # type: ignore
        QLineEdit = _QtStub  # type: ignore
        QPushButton = _QtStub  # type: ignore
        QTextBrowser = _QtStub  # type: ignore
        QVBoxLayout = _QtStub  # type: ignore
        QHBoxLayout = _QtStub  # type: ignore
        QSizePolicy = _QtStub  # type: ignore
        QThread = _QtStub  # type: ignore
        QTimer = _QtStub  # type: ignore
        Qt = _QtStub()  # type: ignore

from ..ai_client import AIClient
from ..card_generator import (
    build_meaning_lookup_system_prompt,
    extract_card_headword,
    extract_lookup_headword,
    extract_lookup_metadata_and_action,
    generate_cards_from_chat_spec,
    get_all_deck_headwords,
    parse_slash_or_imperative_card_command,
    resolve_target_deck_name,
    strip_lookup_metadata_tags,
)
from ..config_manager import ConfigManager
from ..i18n import (
    get_provider_display_name,
    get_ui_language,
    normalize_ui_language,
    qt_escape_amp,
    tr,
)
from .settings_dialog import (
    AsyncTaskWorker,
    fetch_models_live_sync,
    get_default_card_rules_safe,
    is_legacy_fake_model,
    register_bg_worker,
)
from .theme import apply_pointing_hand_cursors, get_palette, get_svg_icon

MAX_CHAT_HISTORY_MESSAGES = 16
MAX_CHAT_HISTORY_CHARS = 12000

_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+?)\*(?!\*)")
_NUM_LIST_RE = re.compile(r"^(\d+[\.\)])\s+(.+)$")


def _default_list_deck_names() -> List[str]:
    try:
        from .quick_box import list_available_decks

        return [d[0] for d in list_available_decks() if d and d[0]]
    except Exception:
        return ["TOEIC", "Default"]


def _default_resolve_deck(deck_name: str) -> Tuple[str, List[str], Dict[str, Any]]:
    from .quick_box import resolve_deck_notetype_and_fields

    return resolve_deck_notetype_and_fields(deck_name)


def _default_save_card(
    deck_name: str, note_type_name: str, card_fields: Dict[str, str], tags: List[str]
) -> int:
    from .quick_box import save_card_to_anki_deck

    return save_card_to_anki_deck(
        deck_name=deck_name,
        note_type_name=note_type_name,
        card_fields=card_fields,
        tags=tags,
    )


def _default_undo_notes(note_ids: List[int]) -> int:
    clean_ids = [int(nid) for nid in (note_ids or []) if int(nid or 0) > 0]
    if not clean_ids:
        return 0
    try:
        from aqt import mw  # type: ignore

        if mw is not None and getattr(mw, "col", None) is not None:
            if hasattr(mw.col, "remove_notes"):
                mw.col.remove_notes(clean_ids)
            elif hasattr(mw.col, "remNotes"):
                mw.col.remNotes(clean_ids)
            try:
                mw.reset()
            except Exception:
                pass
            return len(clean_ids)
    except Exception:
        pass
    try:
        from .quick_box import _ankiconnect_call

        _ankiconnect_call("deleteNotes", {"notes": clean_ids})
        return len(clean_ids)
    except Exception:
        return 0


def _default_browse_notes(note_ids: List[int], deck_name: str = "") -> None:
    try:
        import aqt  # type: ignore

        mw = getattr(aqt, "mw", None)
        if mw is None:
            return
        query = (
            " OR ".join(f"nid:{int(nid)}" for nid in note_ids if int(nid or 0) > 0)
            or f'deck:"{deck_name}"'
        )
        browser = aqt.dialogs.open("Browser", mw)
        if browser is not None and hasattr(browser, "search_for"):
            browser.search_for(query)
    except Exception:
        pass


def format_lookup_markdown_to_html(text: str, palette: Optional[Dict[str, str]] = None) -> str:
    """Convert AI dictionary Markdown into readable, well-spaced, XSS-safe HTML."""
    p = palette or get_palette()
    visible, _ = strip_lookup_metadata_tags(str(text or ""))
    escaped = html.escape(visible.strip())
    if not escaped:
        return ""

    lines_out: List[str] = []
    for raw_line in escaped.splitlines():
        line = raw_line.strip()
        if not line:
            lines_out.append("<div style='height:6px;'></div>")
            continue
        if line.startswith("### ") or line.startswith("## ") or line.startswith("# "):
            heading_txt = line.lstrip("#").strip()
            line = (
                f"<div style='font-weight:700;font-size:13px;color:{p['primary']};"
                f"margin-top:6px;margin-bottom:3px;'>{heading_txt}</div>"
            )
        else:
            line = _INLINE_CODE_RE.sub(
                f"<code style='background:{p['muted']};color:{p['primary']};"
                f"padding:1px 5px;border-radius:4px;font-size:11.5px;font-weight:600;'>\\1</code>",
                line,
            )
            line = _BOLD_RE.sub(f"<b style='color:{p['foreground']};'>\\1</b>", line)
            line = _ITALIC_RE.sub("<i>\\1</i>", line)
            num_m = _NUM_LIST_RE.match(line)
            if line.startswith("- ") or line.startswith("* ") or line.startswith("• "):
                bullet_body = line[2:].strip() if not line.startswith("• ") else line[1:].strip()
                line = (
                    f"<div style='margin-top:4px;margin-bottom:3px;padding-left:12px;text-indent:-10px;'>"
                    f"<span style='color:{p['primary']};font-weight:700;'>•</span> {bullet_body}</div>"
                )
            elif num_m:
                line = (
                    f"<div style='margin-top:4px;margin-bottom:3px;padding-left:14px;text-indent:-14px;'>"
                    f"<span style='color:{p['primary']};font-weight:700;'>{num_m.group(1)}</span> {num_m.group(2)}</div>"
                )
            else:
                line = f"<div style='margin-top:3px;margin-bottom:3px;'>{line}</div>"
        lines_out.append(line)

    return "".join(lines_out)


def _render_receipt_item_html(
    item: Dict[str, Any], p: Dict[str, str], ui_lang: str
) -> str:
    batch_id = html.escape(str(item.get("batch_id") or ""))
    deck_name = html.escape(str(item.get("deck") or ""))
    nt_name = html.escape(str(item.get("notetype") or ""))
    created = list(item.get("created") or [])
    skipped = list(item.get("skipped") or [])
    undone = bool(item.get("undone", False))

    border_color = p["muted_foreground"] if undone else p["success"]
    title_color = p["muted_foreground"] if undone else p["success"]
    if undone:
        header = html.escape(tr("chat_receipt_undone", ui_lang, count=len(created), deck=item.get("deck") or ""))
    else:
        header = html.escape(tr("chat_receipt_created", ui_lang, count=len(created), deck=item.get("deck") or ""))

    rows: List[str] = [
        f"<div style='background:{p['card_alt']};color:{p['foreground']};"
        f"border:1px solid {p['border']};border-left:3px solid {border_color};"
        f"border-radius:8px;padding:7px 9px;margin:5px 6px 6px 0;'>"
        f"<div style='font-weight:700;color:{title_color};'>{header} "
        f"<span style='font-weight:500;color:{p['muted_foreground']};font-size:11px;'>({nt_name})</span></div>"
    ]

    for row in created[:10]:
        hw = html.escape(str(row.get("headword") or ""))
        meaning = html.escape(str(row.get("meaning") or "")[:90])
        line = f"<b>{hw}</b>" + (f" — <span style='color:{p['muted_foreground']};'>{meaning}</span>" if meaning else "")
        rows.append(f"<div style='margin-top:2px;font-size:11.5px;'>• {line}</div>")
    if len(created) > 10:
        rows.append(
            f"<div style='margin-top:2px;font-size:11px;color:{p['muted_foreground']};'>+{len(created) - 10} more...</div>"
        )

    if skipped:
        sk_str = html.escape(", ".join(str(x) for x in skipped[:6]))
        rows.append(
            f"<div style='margin-top:4px;font-size:11px;color:{p['muted_foreground']};'>"
            f"{html.escape(tr('chat_receipt_skipped', ui_lang, count=len(skipped), words=sk_str))}</div>"
        )

    if not undone and created:
        rows.append(
            f"<div style='margin-top:6px;font-size:11.5px;'>"
            f"<a href='anki-undo://{batch_id}' style='color:{p['destructive']};font-weight:600;text-decoration:none;'>"
            f"[{html.escape(tr('chat_receipt_undo_btn', ui_lang))}]</a> &nbsp; "
            f"<a href='anki-browse://{batch_id}' style='color:{p['primary']};font-weight:600;text-decoration:none;'>"
            f"[{html.escape(tr('chat_receipt_browse_btn', ui_lang))}]</a>"
            f"</div>"
        )
    rows.append("</div>")
    return "".join(rows)


def _render_confirm_item_html(
    item: Dict[str, Any], p: Dict[str, str], ui_lang: str
) -> str:
    cid = html.escape(str(item.get("confirm_id") or ""))
    count = int(item.get("count") or 1)
    deck = str(item.get("deck") or "")
    resolved = bool(item.get("resolved", False))
    msg = html.escape(tr("chat_confirm_batch_msg", ui_lang, count=count, deck=deck))
    if resolved:
        return (
            f"<div style='background:{p['card_alt']};color:{p['muted_foreground']};border:1px solid {p['border']};"
            f"border-radius:8px;padding:6px 8px;margin:4px 6px 6px 0;font-size:11.5px;'>{msg} ✓</div>"
        )
    return (
        f"<div style='background:{p['card_alt']};color:{p['foreground']};border:1px solid {p['primary']};"
        f"border-radius:8px;padding:7px 9px;margin:5px 6px 6px 0;'>"
        f"<div style='font-weight:600;'>{msg}</div>"
        f"<div style='margin-top:5px;'>"
        f"<a href='anki-confirm://{cid}' style='color:{p['primary']};font-weight:700;text-decoration:none;'>"
        f"[{html.escape(tr('chat_confirm_btn', ui_lang, count=count))}]</a> &nbsp; "
        f"<a href='anki-cancel-confirm://{cid}' style='color:{p['destructive']};font-weight:600;text-decoration:none;'>"
        f"[{html.escape(tr('cancel_btn', ui_lang))}]</a>"
        f"</div></div>"
    )


def _render_thinking_bubble_html(
    p: Dict[str, str],
    tick: int = 0,
    thinking_label: str = "",
) -> str:
    """Render an animated blinking '...' typing indicator bubble for Qt QTextBrowser."""
    step = int(tick) % 4
    dots_text = "." * ((int(tick) % 3) + 1)
    dots_pad = "&nbsp;" * (3 - len(dots_text))

    dot_spans: List[str] = []
    for idx in range(3):
        is_active = (step == idx) or (step == 3 and idx == 1)
        color = p["accent"] if (step == idx and idx == 2) else (p["primary"] if is_active else p["muted_foreground"])
        size_px = "14px" if is_active else "12px"
        dot_spans.append(
            f"<span style='color:{color};font-size:{size_px};font-weight:900;'>●</span>"
        )
    animated_circles = "&nbsp;".join(dot_spans)

    clean_label = str(thinking_label or "").strip().rstrip(".")
    label_html = (
        f"&nbsp;&nbsp;<span style='color:{p['muted_foreground']};font-size:11.5px;font-weight:500;'>"
        f"{html.escape(clean_label)}<b style='color:{p['primary']};font-size:13px;'>{dots_text}</b>{dots_pad}</span>"
        if clean_label
        else f"&nbsp;<b style='color:{p['primary']};font-size:13px;'>{dots_text}</b>{dots_pad}"
    )

    return (
        f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:4px;margin-bottom:6px;'>"
        f"<tr>"
        f"<td width='88%' style='background:{p['card_alt']};color:{p['foreground']};"
        f"border:1px solid {p['border']};border-left:3px solid {p['primary']};"
        f"border-radius:10px;padding:8px 12px;'>"
        f"<div style='font-size:10.5px;font-weight:700;color:{p['primary']};margin-bottom:3px;'>"
        f"✦ AI</div>"
        f"<div style='line-height:1.4;'>{animated_circles}{label_html}</div>"
        f"</td>"
        f"<td width='12%'></td>"
        f"</tr></table>"
    )


def render_chat_history_html(
    items: List[Dict[str, Any]],
    palette: Optional[Dict[str, str]] = None,
    ui_lang: str = "en",
    deck_name: str = "",
    empty_hint: str = "",
    is_thinking: bool = False,
    thinking_tick: int = 0,
    thinking_label: str = "",
) -> str:
    """Render bounded multi-turn chat bubbles + isolated card receipts + blinking typing indicator."""
    p = palette or get_palette()
    if not items and not is_thinking:
        hint = empty_hint or tr("dock_lookup_empty_hint", ui_lang, deck=deck_name or "TOEIC")
        cmd_tip = tr("chat_box_cmd_hint", ui_lang)
        return (
            f"<div style='font-family:Inter,Segoe UI,-apple-system,sans-serif;"
            f"background:{p['card_alt']};border:1px solid {p['border']};border-left:3px solid {p['primary']};"
            f"border-radius:10px;padding:12px 14px;margin:6px 2px;'>"
            f"<div style='font-weight:700;font-size:12.5px;color:{p['primary']};margin-bottom:5px;'>"
            f"✦ AI Vocabulary &amp; Flashcard Chat</div>"
            f"<div style='color:{p['foreground']};font-size:12px;line-height:1.5;margin-bottom:6px;'>"
            f"{html.escape(hint)}</div>"
            f"<div style='color:{p['muted_foreground']};font-size:11.5px;line-height:1.45;'>"
            f"{html.escape(cmd_tip)}</div>"
            f"</div>"
        )

    user_badge = "Bạn" if ui_lang == "vi" else ("你" if ui_lang == "zh" else "You")
    blocks: List[str] = [
        "<div style='font-family:Inter,Segoe UI,-apple-system,sans-serif;font-size:12.5px;"
        "line-height:1.52;overflow-wrap:anywhere;word-break:break-word;'>"
    ]
    for msg in items:
        role = str(msg.get("role") or "user").strip().lower()
        if role == "receipt":
            blocks.append(_render_receipt_item_html(msg, p, ui_lang))
            continue
        if role == "confirm":
            blocks.append(_render_confirm_item_html(msg, p, ui_lang))
            continue
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "error":
            blocks.append(
                f"<div style='background:{p['destructive_bg']};color:{p['destructive']};"
                f"border:1px solid {p['destructive']};border-radius:8px;padding:7px 10px;"
                f"margin:5px 4px 6px 0;font-size:11.5px;font-weight:600;'>"
                f"⚠ {html.escape(content)}</div>"
            )
        elif role == "user":
            blocks.append(
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:4px;margin-bottom:6px;'>"
                f"<tr>"
                f"<td width='14%'></td>"
                f"<td width='86%' style='background:{p['pill_bg']};color:{p['pill_fg']};"
                f"border:1px solid {p['border']};border-radius:10px;padding:7px 11px;'>"
                f"<div style='font-size:10px;font-weight:700;color:{p['primary']};margin-bottom:2px;'>"
                f"{html.escape(user_badge)}</div>"
                f"<div style='font-weight:600;line-height:1.45;'>{html.escape(content)}</div>"
                f"</td>"
                f"</tr></table>"
            )
        else:
            body_html = format_lookup_markdown_to_html(content, p)
            blocks.append(
                f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-top:4px;margin-bottom:8px;'>"
                f"<tr>"
                f"<td width='94%' style='background:{p['card_alt']};color:{p['foreground']};"
                f"border:1px solid {p['border']};border-left:3px solid {p['primary']};"
                f"border-radius:10px;padding:9px 12px;'>"
                f"<div style='font-size:10.5px;font-weight:700;color:{p['primary']};margin-bottom:4px;'>"
                f"✦ AI</div>"
                f"{body_html}"
                f"</td>"
                f"<td width='6%'></td>"
                f"</tr></table>"
            )
    if is_thinking:
        blocks.append(
            _render_thinking_bubble_html(
                p=p,
                tick=thinking_tick,
                thinking_label=thinking_label,
            )
        )
    blocks.append("</div>")
    return "".join(blocks)


def trim_chat_history(
    history: List[Dict[str, str]],
    max_messages: int = MAX_CHAT_HISTORY_MESSAGES,
    max_chars: int = MAX_CHAT_HISTORY_CHARS,
) -> List[Dict[str, str]]:
    """Keep the newest chat turns within message-count and character budgets, starting on 'user'."""
    trimmed = [
        {"role": str(m.get("role") or "user"), "content": str(m.get("content") or "")}
        for m in (history or [])
        if str(m.get("role") or "") in ("user", "assistant") and str(m.get("content") or "").strip()
    ]
    if len(trimmed) > max_messages:
        trimmed = trimmed[-max_messages:]
    while trimmed and trimmed[0]["role"] != "user":
        trimmed.pop(0)

    total_chars = sum(len(m["content"]) for m in trimmed)
    while len(trimmed) > 2 and total_chars > max_chars:
        removed = trimmed.pop(0)
        total_chars -= len(removed["content"])
        while trimmed and trimmed[0]["role"] != "user":
            removed2 = trimmed.pop(0)
            total_chars -= len(removed2["content"])
    return trimmed


class MeaningChatPane(QWidget):
    """
    Reusable multi-turn Word / Meaning Lookup & Flashcard Command Chat widget.
    Maintains two independent workers: `_chat_worker` (Q&A) and `_card_worker` (in-chat batch creation).
    """

    def __init__(
        self,
        ai_client: AIClient,
        config_mgr: ConfigManager,
        bg_workers: List[QThread],
        get_context_fn: Callable[[], Tuple[str, str, List[str], List[str], str, str, str]],
        on_save_card_fn: Callable[[str, str, bool], None],
        on_status_fn: Optional[Callable[[str, bool], None]] = None,
        allow_draft: bool = True,
        get_decks_fn: Optional[Callable[[], List[str]]] = None,
        resolve_deck_fn: Optional[Callable[[str], Tuple[str, List[str], Dict[str, Any]]]] = None,
        save_card_fn: Optional[Callable[[str, str, Dict[str, str], List[str]], int]] = None,
        undo_notes_fn: Optional[Callable[[List[int]], int]] = None,
        browse_notes_fn: Optional[Callable[[List[int], str], None]] = None,
        on_cards_saved_fn: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ai_client = ai_client
        self.config_mgr = config_mgr
        self._bg_workers = bg_workers
        self._get_context_fn = get_context_fn
        self._on_save_card_fn = on_save_card_fn
        self._on_status_fn = on_status_fn
        self._allow_draft = allow_draft
        self._get_decks_fn = get_decks_fn or _default_list_deck_names
        self._resolve_deck_fn = resolve_deck_fn or _default_resolve_deck
        self._save_card_fn = save_card_fn or _default_save_card
        self._undo_notes_fn = undo_notes_fn or _default_undo_notes
        self._browse_notes_fn = browse_notes_fn or _default_browse_notes
        self._on_cards_saved_fn = on_cards_saved_fn

        self._ui_lang = get_ui_language(self.config_mgr)
        self._is_closing = False
        self._chat_history: List[Dict[str, str]] = []
        self._display_items: List[Dict[str, Any]] = []
        self._last_lookup_term: str = ""
        self._last_lookup_reply: str = ""

        self._chat_seq: int = 0
        self._cancel_event: Optional[threading.Event] = None
        self._chat_worker: Optional[AsyncTaskWorker] = None
        self._is_busy: bool = False

        self._card_seq: int = 0
        self._card_cancel_event: Optional[threading.Event] = None
        self._card_worker: Optional[AsyncTaskWorker] = None
        self._is_saving: bool = False

        self._receipt_batches: Dict[str, Dict[str, Any]] = {}
        self._pending_confirms: Dict[str, Dict[str, Any]] = {}
        self._typing_tick: int = 0
        self._typing_label: str = ""
        self._typing_timer: Optional[Any] = None
        try:
            self._typing_timer = QTimer(self)
            self._typing_timer.setInterval(360)
            self._typing_timer.timeout.connect(self._on_typing_timer_tick)
        except Exception:
            self._typing_timer = None

        self._build_ui()
        apply_pointing_hand_cursors(self)
        self.refresh_context_badges()
        self._render_history()

    def mark_closing(self) -> None:
        self._is_closing = True
        self._chat_seq += 1
        self._card_seq += 1
        self._stop_typing_animation()
        if self._cancel_event is not None:
            self._cancel_event.set()
        if self._card_cancel_event is not None:
            self._card_cancel_event.set()

    def _start_typing_animation(self, label: str = "") -> None:
        self._typing_tick = 0
        self._typing_label = str(label or "").strip()
        if self._typing_timer is not None:
            try:
                if not self._typing_timer.isActive():
                    self._typing_timer.start()
            except Exception:
                pass
        self._render_history()

    def _stop_typing_animation(self) -> None:
        if not self._is_busy and not self._is_saving:
            self._typing_label = ""
            if self._typing_timer is not None:
                try:
                    self._typing_timer.stop()
                except Exception:
                    pass

    def _on_typing_timer_tick(self) -> None:
        if self._is_closing or (not self._is_busy and not self._is_saving):
            self._stop_typing_animation()
            return
        self._typing_tick = (self._typing_tick + 1) % 12
        dots = "." * ((self._typing_tick % 3) + 1)
        base_lbl = self._typing_label.rstrip(".")
        if base_lbl:
            self._emit_status(f"{base_lbl}{dots}", is_error=False)
        if self._is_saving and hasattr(self, "card_progress_label") and base_lbl:
            try:
                self.card_progress_label.setText(f"{base_lbl}{dots}")
            except Exception:
                pass
        self._render_history()

    def prepare_for_reopen(self) -> None:
        """Reset closing state when a cached singleton dialog/dock is shown again."""
        self._is_closing = False
        self._is_busy = False
        self._is_saving = False
        self._stop_typing_animation()
        self._sync_send_button()
        self._sync_action_buttons()
        if hasattr(self, "card_progress_frame"):
            self.card_progress_frame.setVisible(False)
        self.refresh_context_badges()

    def _build_ui(self) -> None:
        p = get_palette()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # Compact meta row: Explain language + duplicate-in-deck indicator
        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        self.explain_lang_badge = QLabel("")
        self.explain_lang_badge.setObjectName("pillBadge")
        meta_row.addWidget(self.explain_lang_badge, 1)

        self.in_deck_badge = QLabel("")
        self.in_deck_badge.setObjectName("pillBadge")
        self.in_deck_badge.setVisible(False)
        meta_row.addWidget(self.in_deck_badge)
        root.addLayout(meta_row)

        # Scrollable chat transcript (supports custom anki-undo://, anki-browse://, anki-confirm:// links)
        self.chat_history_view = QTextBrowser()
        self.chat_history_view.setObjectName("lookupChatHistory")
        try:
            self.chat_history_view.setOpenExternalLinks(False)
            self.chat_history_view.setOpenLinks(False)
            self.chat_history_view.setReadOnly(True)
            self.chat_history_view.setMinimumHeight(150)
            self.chat_history_view.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            self.chat_history_view.anchorClicked.connect(self._on_anchor_clicked)
        except Exception:
            pass
        root.addWidget(self.chat_history_view, 1)

        # Dedicated Card-Creation Progress Strip (visible only when in-chat batch is running)
        self.card_progress_frame = QFrame()
        self.card_progress_frame.setObjectName("statusBanner")
        prog_row = QHBoxLayout(self.card_progress_frame)
        prog_row.setContentsMargins(6, 4, 6, 4)
        prog_row.setSpacing(6)
        self.card_progress_label = QLabel("")
        self.card_progress_label.setWordWrap(True)
        prog_row.addWidget(self.card_progress_label, 1)
        self.card_cancel_btn = QPushButton(qt_escape_amp(tr("cancel_btn", self._ui_lang)))
        self.card_cancel_btn.setObjectName("destructiveBtn")
        self.card_cancel_btn.setMinimumHeight(26)
        self.card_cancel_btn.clicked.connect(self.cancel_card_generation)
        prog_row.addWidget(self.card_cancel_btn)
        self.card_progress_frame.setVisible(False)
        root.addWidget(self.card_progress_frame)

        # Input + Send/Stop row
        input_row = QHBoxLayout()
        input_row.setSpacing(6)

        self.chat_input = QLineEdit()
        self.chat_input.setObjectName("lookupChatInput")
        self.chat_input.setMinimumHeight(28)
        self.chat_input.setMinimumWidth(110)
        self.chat_input.setPlaceholderText(tr("dock_lookup_ph", self._ui_lang))
        self.chat_input.returnPressed.connect(self._on_send_or_stop)
        input_row.addWidget(self.chat_input, 1)

        self.chat_send_btn = QPushButton(qt_escape_amp(tr("dock_btn_ask", self._ui_lang)))
        self.chat_send_btn.setObjectName("ctaBtn")
        self.chat_send_btn.setMinimumHeight(28)
        self.chat_send_btn.setMinimumWidth(64)
        self.chat_send_btn.setIcon(get_svg_icon("send", p["on_accent"], 14))
        self.chat_send_btn.clicked.connect(self._on_send_or_stop)
        input_row.addWidget(self.chat_send_btn)
        root.addLayout(input_row)

        # Action row: Save as Card (+ optional Draft) + Clear
        act_row = QHBoxLayout()
        act_row.setSpacing(6)

        self.chat_save_card_btn = QPushButton(
            qt_escape_amp(tr("dock_btn_save_from_chat", self._ui_lang))
        )
        self.chat_save_card_btn.setObjectName("importBtn")
        self.chat_save_card_btn.setMinimumHeight(28)
        self.chat_save_card_btn.setEnabled(False)
        self.chat_save_card_btn.setIcon(get_svg_icon("check", p["on_primary"], 14))
        self.chat_save_card_btn.clicked.connect(lambda: self._trigger_save_card(auto_save=True))
        act_row.addWidget(self.chat_save_card_btn, 1)

        if self._allow_draft:
            self.chat_draft_btn = QPushButton(qt_escape_amp(tr("dock_btn_draft", self._ui_lang)))
            self.chat_draft_btn.setObjectName("secondaryTealBtn")
            self.chat_draft_btn.setMinimumHeight(28)
            self.chat_draft_btn.setEnabled(False)
            self.chat_draft_btn.clicked.connect(lambda: self._trigger_save_card(auto_save=False))
            act_row.addWidget(self.chat_draft_btn)
        else:
            self.chat_draft_btn = None

        self.chat_clear_btn = QPushButton(qt_escape_amp(tr("dock_btn_clear_chat", self._ui_lang)))
        self.chat_clear_btn.setMinimumHeight(28)
        self.chat_clear_btn.setMinimumWidth(58)
        self.chat_clear_btn.setIcon(get_svg_icon("trash", p["foreground"], 14))
        self.chat_clear_btn.clicked.connect(self.clear_chat)
        act_row.addWidget(self.chat_clear_btn)
        root.addLayout(act_row)

    def _emit_status(self, text: str, is_error: bool = False) -> None:
        if self._on_status_fn is not None:
            try:
                self._on_status_fn(text, is_error)
            except Exception:
                pass

    def _sync_send_button(self) -> None:
        p = get_palette()
        if self._is_busy:
            self.chat_send_btn.setText(qt_escape_amp(tr("dock_btn_stop", self._ui_lang)))
            self.chat_send_btn.setObjectName("destructiveBtn")
            self.chat_send_btn.setIcon(get_svg_icon("stop", p["destructive"], 14))
        else:
            self.chat_send_btn.setText(qt_escape_amp(tr("dock_btn_ask", self._ui_lang)))
            self.chat_send_btn.setObjectName("ctaBtn")
            self.chat_send_btn.setIcon(get_svg_icon("send", p["on_accent"], 14))
        try:
            st = self.chat_send_btn.style()
            if st is not None:
                st.unpolish(self.chat_send_btn)
                st.polish(self.chat_send_btn)
            self.chat_send_btn.update()
        except Exception:
            pass

    def _sync_action_buttons(self) -> None:
        has_term = bool(self._last_lookup_term or self._last_lookup_reply)
        can_save = has_term and not self._is_saving
        self.chat_save_card_btn.setEnabled(can_save)
        if self.chat_draft_btn is not None:
            self.chat_draft_btn.setEnabled(can_save)

        if self._last_lookup_term:
            short_term = (
                self._last_lookup_term
                if len(self._last_lookup_term) <= 18
                else self._last_lookup_term[:16] + "…"
            )
            self.chat_save_card_btn.setText(
                qt_escape_amp(tr("dock_btn_save_term_from_chat", self._ui_lang, term=short_term))
            )
        else:
            self.chat_save_card_btn.setText(
                qt_escape_amp(tr("dock_btn_save_from_chat", self._ui_lang))
            )

    def refresh_context_badges(self) -> None:
        deck_name, _, _, existing_words, _, _, card_lang = self._get_context_fn()
        self.explain_lang_badge.setText(
            tr("chat_explain_lang_badge", self._ui_lang, card_lang=card_lang or "English")
        )
        term_low = self._last_lookup_term.strip().lower()
        existing_low = {str(w).strip().lower() for w in (existing_words or []) if str(w).strip()}
        if term_low and term_low in existing_low:
            self.in_deck_badge.setText(tr("chat_in_deck_badge", self._ui_lang, deck=deck_name))
            self.in_deck_badge.setVisible(True)
        else:
            self.in_deck_badge.setVisible(False)
        if not self._display_items:
            self._render_history()

    def set_saving_busy(self, busy: bool) -> None:
        self._is_saving = bool(busy)
        self._sync_action_buttons()

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        self._ui_lang = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self.chat_input.setPlaceholderText(tr("dock_lookup_ph", self._ui_lang))
        self.chat_clear_btn.setText(qt_escape_amp(tr("dock_btn_clear_chat", self._ui_lang)))
        self.card_cancel_btn.setText(qt_escape_amp(tr("cancel_btn", self._ui_lang)))
        if self.chat_draft_btn is not None:
            self.chat_draft_btn.setText(qt_escape_amp(tr("dock_btn_draft", self._ui_lang)))
        self._sync_send_button()
        self._sync_action_buttons()
        self.refresh_context_badges()
        self._render_history()

    def _render_history(self) -> None:
        deck_name, _, _, _, _, _, _ = self._get_context_fn()
        p = get_palette()
        is_thinking = bool(self._is_busy or self._is_saving)
        html_doc = render_chat_history_html(
            self._display_items,
            palette=p,
            ui_lang=self._ui_lang,
            deck_name=deck_name,
            is_thinking=is_thinking,
            thinking_tick=self._typing_tick,
            thinking_label=self._typing_label,
        )
        self.chat_history_view.setHtml(html_doc)
        try:
            sb = self.chat_history_view.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())
        except Exception:
            pass

    def load_history(
        self,
        history: List[Dict[str, str]],
        last_term: str = "",
        last_reply: str = "",
    ) -> None:
        self._chat_history = trim_chat_history(history)
        self._display_items = [dict(m) for m in self._chat_history]
        self._last_lookup_term = str(last_term or "").strip() or extract_lookup_headword(
            self._chat_history
        )
        self._last_lookup_reply = str(last_reply or "").strip()
        self._sync_action_buttons()
        self.refresh_context_badges()
        self._render_history()

    def clear_chat(self) -> None:
        self._chat_seq += 1
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._is_busy = False
        self._stop_typing_animation()
        self._chat_history = []
        self._display_items = []
        self._receipt_batches.clear()
        self._pending_confirms.clear()
        self._last_lookup_term = ""
        self._last_lookup_reply = ""
        self._sync_send_button()
        self._sync_action_buttons()
        self.refresh_context_badges()
        self._render_history()

    def _on_send_or_stop(self) -> None:
        if self._is_busy:
            self.stop_lookup()
        else:
            self.send_message()

    def stop_lookup(self) -> None:
        if not self._is_busy:
            return
        self._chat_seq += 1
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._is_busy = False
        self._stop_typing_animation()
        self._sync_send_button()
        self._render_history()
        self._emit_status(tr("dock_lookup_stopped", self._ui_lang), is_error=False)

    def cancel_card_generation(self) -> None:
        if not self._is_saving:
            return
        self._card_seq += 1
        if self._card_cancel_event is not None:
            self._card_cancel_event.set()
        self._is_saving = False
        self._stop_typing_animation()
        self.card_progress_frame.setVisible(False)
        self._sync_action_buttons()
        self._render_history()
        self._emit_status(tr("chat_card_gen_cancelled", self._ui_lang), is_error=False)

    def submit_query(self, query_text: str) -> None:
        clean = str(query_text or "").strip()
        if not clean:
            self.chat_input.setFocus()
            return
        self.chat_input.setText(clean)
        if not self._is_busy:
            self.send_message()

    def _on_anchor_clicked(self, url: Any) -> None:
        raw_url = url.toString() if hasattr(url, "toString") else str(url or "")
        if raw_url.startswith("anki-undo://"):
            batch_id = raw_url[len("anki-undo://") :].strip()
            self._handle_undo_batch(batch_id)
        elif raw_url.startswith("anki-browse://"):
            batch_id = raw_url[len("anki-browse://") :].strip()
            batch = self._receipt_batches.get(batch_id)
            if batch:
                self._browse_notes_fn(list(batch.get("note_ids") or []), str(batch.get("deck") or ""))
        elif raw_url.startswith("anki-confirm://"):
            cid = raw_url[len("anki-confirm://") :].strip()
            pending = self._pending_confirms.pop(cid, None)
            if pending:
                for item in self._display_items:
                    if item.get("confirm_id") == cid:
                        item["resolved"] = True
                self._render_history()
                self._dispatch_card_command(
                    pending["spec"],
                    context_note=str(pending.get("context_note") or ""),
                    confirmed=True,
                )
        elif raw_url.startswith("anki-cancel-confirm://"):
            cid = raw_url[len("anki-cancel-confirm://") :].strip()
            if self._pending_confirms.pop(cid, None):
                for item in self._display_items:
                    if item.get("confirm_id") == cid:
                        item["resolved"] = True
                self._render_history()

    def _handle_undo_batch(self, batch_id: str) -> None:
        batch = self._receipt_batches.get(batch_id)
        if not batch or batch.get("undone"):
            return
        note_ids = list(batch.get("note_ids") or [])
        removed = self._undo_notes_fn(note_ids)
        batch["undone"] = True
        for item in self._display_items:
            if item.get("batch_id") == batch_id:
                item["undone"] = True
        self._render_history()
        deck = str(batch.get("deck") or "")
        self._emit_status(tr("chat_receipt_undone", self._ui_lang, count=removed or len(note_ids), deck=deck), is_error=False)
        if self._on_cards_saved_fn is not None:
            try:
                self._on_cards_saved_fn(deck)
            except Exception:
                pass

    def send_message(self) -> None:
        query = self.chat_input.text().strip()
        if not query or self._is_busy:
            return

        deck_name, nt_name, field_names, _, provider, model, card_lang = self._get_context_fn()
        if is_legacy_fake_model(model):
            model = ""

        available_decks = self._get_decks_fn()
        slash_cmd = parse_slash_or_imperative_card_command(
            query,
            available_decks=available_decks,
            fallback_term=self._last_lookup_term,
        )
        if slash_cmd and slash_cmd.get("is_slash"):
            self.chat_input.clear()
            self._display_items.append({"role": "user", "content": query})
            self._render_history()
            self._dispatch_card_command(slash_cmd, context_note=self._last_lookup_reply)
            return

        self._chat_history.append({"role": "user", "content": query})
        self._chat_history = trim_chat_history(self._chat_history)
        self._display_items.append({"role": "user", "content": query})
        self.chat_input.clear()
        self._render_history()

        self._chat_seq += 1
        req_seq = self._chat_seq
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self._is_busy = True
        self._sync_send_button()

        target_disp = model or get_provider_display_name(provider, self._ui_lang, short=True)
        thinking_msg = tr("dock_lookup_thinking", self._ui_lang, target=target_disp)
        self._emit_status(thinking_msg, is_error=False)
        self._start_typing_animation(thinking_msg)

        rules = get_default_card_rules_safe()
        system_prompt = build_meaning_lookup_system_prompt(
            card_language=card_lang,
            deck_name=deck_name,
            note_type_name=nt_name,
            field_names=field_names,
            query_text=query,
            chinese_rules=rules,
            available_decks=available_decks,
        )
        messages_snapshot = [dict(m) for m in self._chat_history]
        ai_client = self.ai_client
        self_ref = weakref.ref(self)

        def _task() -> str:
            resolved_model = model
            if not resolved_model:
                live = fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)
                if live:
                    resolved_model = live[0]
            return ai_client.chat_messages(
                messages=messages_snapshot,
                system_prompt=system_prompt,
                json_mode=False,
                provider=provider,
                model=resolved_model,
                timeout=45,
                cancel_check=cancel_ev.is_set,
            )

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._chat_worker = worker

        def _done(reply_raw: str) -> None:
            pane = self_ref()
            if pane is None or pane._is_closing or req_seq != pane._chat_seq:
                return
            try:
                pane._is_busy = False
                pane._stop_typing_animation()
                pane._sync_send_button()
                visible_reply, tag_words, action_spec = extract_lookup_metadata_and_action(reply_raw)
                if not action_spec:
                    fallback_cmd = parse_slash_or_imperative_card_command(
                        query,
                        available_decks=available_decks,
                        fallback_term=pane._last_lookup_term,
                    )
                    if fallback_cmd is not None:
                        action_spec = fallback_cmd

                pane._chat_history.append({"role": "assistant", "content": visible_reply})
                pane._chat_history = trim_chat_history(pane._chat_history)
                pane._display_items.append({"role": "assistant", "content": visible_reply})

                if not action_spec:
                    pane._last_lookup_reply = visible_reply
                    pane._last_lookup_term = (
                        tag_words[0]
                        if tag_words
                        else extract_lookup_headword(pane._chat_history, fallback_query=query)
                    )
                    pane._sync_action_buttons()
                    pane.refresh_context_badges()
                    pane._render_history()
                    pane._emit_status(
                        tr(
                            "dock_lookup_ready",
                            pane._ui_lang,
                            term=pane._last_lookup_term or query[:24],
                        ),
                        is_error=False,
                    )
                    return

                pane._render_history()
                if action_spec.get("source") == "context" and not action_spec.get("words") and pane._last_lookup_term:
                    action_spec["words"] = [pane._last_lookup_term]
                pane._dispatch_card_command(action_spec, context_note=pane._last_lookup_reply)
            except RuntimeError:
                pass

        def _err(err_msg: str) -> None:
            pane = self_ref()
            if pane is None or pane._is_closing or req_seq != pane._chat_seq:
                return
            try:
                pane._is_busy = False
                pane._stop_typing_animation()
                pane._sync_send_button()
                if pane._chat_history and pane._chat_history[-1].get("role") == "user":
                    pane._chat_history.pop()
                if pane._display_items and pane._display_items[-1].get("role") == "user":
                    pane._display_items.pop()
                pane._render_history()
                pane._emit_status(
                    tr("dock_err_banner", pane._ui_lang, err=str(err_msg)[:150]), is_error=True
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _dispatch_card_command(
        self,
        action_spec: Dict[str, Any],
        context_note: str = "",
        confirmed: bool = False,
    ) -> None:
        """Execute an in-chat flashcard creation command with strict deck/dup/cancel guards."""
        card_worker_running = False
        try:
            card_worker_running = self._card_worker is not None and self._card_worker.isRunning()
        except RuntimeError:
            self._card_worker = None
        if self._is_saving or card_worker_running:
            self._display_items.append(
                {"role": "error", "content": tr("chat_card_gen_busy", self._ui_lang)}
            )
            self._render_history()
            return

        active_deck, _, _, _, provider, model, card_lang = self._get_context_fn()
        if is_legacy_fake_model(model):
            model = ""

        available_decks = self._get_decks_fn()
        requested_deck = str(action_spec.get("deck") or "").strip()
        resolved_deck, suggestions = resolve_target_deck_name(
            requested_deck, available_decks, active_deck
        )
        if not resolved_deck:
            sugg_str = ", ".join(suggestions[:5]) if suggestions else ", ".join(available_decks[:5])
            err_txt = tr(
                "chat_deck_not_found",
                self._ui_lang,
                deck=requested_deck,
                suggestions=sugg_str,
            )
            self._display_items.append({"role": "error", "content": err_txt})
            self._render_history()
            self._emit_status(err_txt, is_error=True)
            return

        source = str(action_spec.get("source") or "words").strip().lower()
        words = [str(w).strip() for w in (action_spec.get("words") or []) if str(w or "").strip()]
        topic = str(action_spec.get("topic") or "").strip()
        if source == "context" and not words and not topic:
            if self._last_lookup_term:
                words = [self._last_lookup_term]
                action_spec = dict(action_spec, words=words)
            else:
                err_txt = tr("chat_no_context_word_err", self._ui_lang)
                self._display_items.append({"role": "error", "content": err_txt})
                self._render_history()
                return

        count = max(1, min(20, int(action_spec.get("count") or len(words) or 1)))
        if count > 10 and not confirmed:
            cid = uuid.uuid4().hex[:10]
            self._pending_confirms[cid] = {
                "spec": dict(action_spec, deck=resolved_deck, count=count),
                "context_note": context_note,
            }
            self._display_items.append(
                {
                    "role": "confirm",
                    "confirm_id": cid,
                    "count": count,
                    "deck": resolved_deck,
                    "resolved": False,
                }
            )
            self._render_history()
            return

        # Pre-flight deck schema & context snapshot on Qt main thread
        nt_name, field_names, deck_ctx = self._resolve_deck_fn(resolved_deck)
        sample_notes = list(deck_ctx.get("sample_notes") or [])
        tags = list((deck_ctx.get("tags") or ["ai_generated"])[:2])

        self._card_seq += 1
        req_seq = self._card_seq
        cancel_ev = threading.Event()
        self._card_cancel_event = cancel_ev
        self._is_saving = True
        self._sync_action_buttons()

        prog_txt = tr("chat_card_gen_progress", self._ui_lang, count=count, deck=resolved_deck)
        self.card_progress_label.setText(prog_txt)
        self.card_progress_frame.setVisible(True)
        self._emit_status(prog_txt, is_error=False)
        self._start_typing_animation(prog_txt)

        ai_client = self.ai_client
        cfg_mgr = self.config_mgr
        self_ref = weakref.ref(self)

        def _task() -> Tuple[List[Dict[str, str]], List[str]]:
            from ..card_generator import CardGenerator

            resolved_model = model
            if not resolved_model:
                live = fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)
                if live:
                    resolved_model = live[0]

            existing_all = get_all_deck_headwords(resolved_deck)
            existing_low = {w.strip().lower() for w in existing_all if w.strip()}

            card_gen = CardGenerator(ai_client, cfg_mgr)
            generated = generate_cards_from_chat_spec(
                card_gen=card_gen,
                action_spec=action_spec,
                deck_name=resolved_deck,
                note_type_name=nt_name,
                field_names=field_names,
                language=card_lang,
                provider=provider,
                model=resolved_model,
                sample_notes=sample_notes,
                existing_words=existing_all,
                context_note=context_note,
                cancel_check=cancel_ev.is_set,
            )

            to_save: List[Dict[str, str]] = []
            skipped: List[str] = []
            for card in generated:
                hw = extract_card_headword(card)
                hw_low = hw.strip().lower()
                if hw_low and hw_low in existing_low:
                    skipped.append(hw)
                    continue
                if hw_low:
                    existing_low.add(hw_low)
                to_save.append(card)
            return to_save, skipped

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._card_worker = worker

        def _done(result: Tuple[List[Dict[str, str]], List[str]]) -> None:
            pane = self_ref()
            if pane is None or pane._is_closing or req_seq != pane._card_seq:
                return
            try:
                pane._is_saving = False
                pane._stop_typing_animation()
                pane.card_progress_frame.setVisible(False)
                pane._sync_action_buttons()

                cards_to_save, skipped_words = result
                note_ids: List[int] = []
                created_rows: List[Dict[str, str]] = []
                for card in cards_to_save:
                    nid = pane._save_card_fn(resolved_deck, nt_name, card, tags)
                    if nid:
                        note_ids.append(int(nid))
                    hw = extract_card_headword(card)
                    meaning = str(
                        card.get("Vietnamese") or card.get("Meaning") or card.get("Back") or ""
                    ).strip()
                    created_rows.append({"headword": hw, "meaning": meaning})

                batch_id = uuid.uuid4().hex[:10]
                pane._receipt_batches[batch_id] = {
                    "deck": resolved_deck,
                    "note_ids": note_ids,
                    "undone": False,
                }
                pane._display_items.append(
                    {
                        "role": "receipt",
                        "batch_id": batch_id,
                        "deck": resolved_deck,
                        "notetype": nt_name,
                        "created": created_rows,
                        "skipped": skipped_words,
                        "note_ids": note_ids,
                        "undone": False,
                    }
                )
                pane._render_history()
                pane._emit_status(
                    tr("chat_receipt_created", pane._ui_lang, count=len(created_rows), deck=resolved_deck),
                    is_error=False,
                )
                if pane._on_cards_saved_fn is not None:
                    try:
                        pane._on_cards_saved_fn(resolved_deck)
                    except Exception:
                        pass
            except Exception as exc:
                pane._is_saving = False
                pane._stop_typing_animation()
                pane.card_progress_frame.setVisible(False)
                pane._sync_action_buttons()
                pane._display_items.append({"role": "error", "content": str(exc)[:220]})
                pane._render_history()
                pane._emit_status(str(exc)[:150], is_error=True)

        def _err(err_msg: str) -> None:
            pane = self_ref()
            if pane is None or pane._is_closing or req_seq != pane._card_seq:
                return
            try:
                pane._is_saving = False
                pane._stop_typing_animation()
                pane.card_progress_frame.setVisible(False)
                pane._sync_action_buttons()
                pane._display_items.append(
                    {"role": "error", "content": tr("dock_err_banner", pane._ui_lang, err=str(err_msg)[:180])}
                )
                pane._render_history()
                pane._emit_status(
                    tr("dock_err_banner", pane._ui_lang, err=str(err_msg)[:150]), is_error=True
                )
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def _trigger_save_card(self, auto_save: bool = True) -> None:
        term = self._last_lookup_term or extract_lookup_headword(self._chat_history)
        context_note = self._last_lookup_reply[:1200]
        if not (term or context_note):
            return
        if auto_save and not self._allow_draft:
            self._dispatch_card_command(
                {
                    "action": "create_cards",
                    "source": "context",
                    "words": [term] if term else [],
                    "topic": "",
                    "count": 1,
                    "deck": "",
                },
                context_note=context_note,
            )
            return
        self._on_save_card_fn(term, context_note, auto_save)
