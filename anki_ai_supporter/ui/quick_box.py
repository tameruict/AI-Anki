# -*- coding: utf-8 -*-
"""
Ultra-Compact 1-Row "Khung Box AI" (Anki AI Supporter Quick Bar) for Anki's Main Screen (EGM v2.1).
  1. Slim 1-Row Deck Browser Pill Bar (`setup_deck_browser_box()`):
     - Ultra-compact single horizontal bar (`max-width: 680px`, `padding: 6px 10px`, `border-radius: 10px`).
     - Zero-lag (0ms) render using `AIClient.list_models(active_provider, live=False)` (never blocks UI!).
     - Automatic Rich 12-Field Note Type provisioning (`ensure_default_rich_notetype`) for any empty/new deck.
  2. Opt-in Compact Side Dock (`AIQuickDockWidget` / `toggle_quick_dock(mw)`):
     - Hidden by default on startup; 0ms cached model population + async background live fetch.
"""

from __future__ import annotations

import html
import json
import urllib.request
import weakref
from typing import Any, Dict, List, Optional, Tuple

try:
    from aqt import gui_hooks, mw
    from aqt.qt import *
    from aqt.utils import showInfo, showWarning, tooltip
except ImportError:
    gui_hooks = None  # type: ignore
    mw = None
    try:
        from PyQt6.QtCore import *
        from PyQt6.QtGui import *
        from PyQt6.QtWidgets import *
    except ImportError:
        from .settings_dialog import _HeadlessQtStub as _QtStub

        QDockWidget = _QtStub  # type: ignore
        QWidget = _QtStub  # type: ignore
        QFrame = _QtStub  # type: ignore
        QGroupBox = _QtStub  # type: ignore
        QLabel = _QtStub  # type: ignore
        QCheckBox = _QtStub  # type: ignore
        QComboBox = _QtStub  # type: ignore
        QLineEdit = _QtStub  # type: ignore
        QPlainTextEdit = _QtStub  # type: ignore
        QPushButton = _QtStub  # type: ignore
        QButtonGroup = _QtStub  # type: ignore
        QScrollArea = _QtStub  # type: ignore
        QStackedWidget = _QtStub  # type: ignore
        QTextBrowser = _QtStub  # type: ignore
        QTextEdit = _QtStub  # type: ignore
        QVBoxLayout = _QtStub  # type: ignore
        QHBoxLayout = _QtStub  # type: ignore
        QGridLayout = _QtStub  # type: ignore
        QFormLayout = _QtStub  # type: ignore
        QSizePolicy = _QtStub  # type: ignore
        QMessageBox = _QtStub  # type: ignore
        QThread = _QtStub  # type: ignore
        QTimer = _QtStub  # type: ignore
        Qt = _QtStub()  # type: ignore

    def tooltip(msg: str, parent: Any = None) -> None:
        print(f"[Tooltip] {msg}")

    def showInfo(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Info] {title}: {msg}")

    def showWarning(msg: str, parent: Any = None, title: str = "Anki AI Supporter") -> None:
        print(f"[Warning] {title}: {msg}")


from ..ai_client import AIClient
from ..card_generator import (
    CardGenerator,
    build_meaning_lookup_system_prompt,
    extract_lookup_headword,
    inspect_deck_context,
    strip_lookup_metadata_tags,
)
from ..config_manager import ConfigManager
from ..oauth_providers import OAuthManager

try:
    from ..media_enrichment import apply_default_rules_to_new_deck, ensure_default_rich_notetype
except Exception:
    apply_default_rules_to_new_deck = None  # type: ignore
    ensure_default_rich_notetype = None  # type: ignore

from ..i18n import (
    get_provider_display_name,
    get_short_provider_labels,
    get_ui_language,
    normalize_ui_language,
    qt_escape_amp,
    register_ui_language_listener,
    tr,
)
from .chat_pane import MeaningChatPane, render_chat_history_html, trim_chat_history
from .settings_dialog import (
    MODEL_INPUT_PLACEHOLDER,
    PROVIDER_LABELS,
    AsyncTaskWorker,
    SettingsDialog,
    fetch_models_live_sync,
    get_cached_models_instant,
    get_default_card_rules_safe,
    is_legacy_fake_model,
    open_settings_dialog,
    register_bg_worker,
)
from .studio_dialog import open_studio_dialog
from .theme import (
    apply_pointing_hand_cursors,
    apply_pro_max_stylesheet,
    get_inline_svg,
    get_palette,
    get_svg_icon,
)

SHORT_PROVIDER_LABELS: List[Tuple[str, str]] = get_short_provider_labels("en")

_deck_browser_worker: Optional[AsyncTaskWorker] = None
_deck_browser_chat_worker: Optional[AsyncTaskWorker] = None
_deck_browser_model_worker: Optional[AsyncTaskWorker] = None
_quick_dock_instance: Optional["AIQuickDockWidget"] = None
_deck_browser_hooks_registered: bool = False
_last_deck_browser_status_html: str = ""
_last_selected_deck_name: str = ""
_deck_browser_mode: str = "card"
_deck_browser_chat_history: List[Dict[str, str]] = []
_deck_browser_last_term: str = ""
_deck_browser_last_reply: str = ""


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


# ============================================================================
# Shared Anki Collection / AnkiConnect Deck & Note Helpers
# ============================================================================


def _ankiconnect_call(action: str, params: Optional[Dict[str, Any]] = None) -> Any:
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


def list_available_decks() -> List[Tuple[str, int]]:
    """Return a sorted list of `(deck_name, deck_id)` from `mw.col` or AnkiConnect."""
    decks: List[Tuple[str, int]] = []
    if mw is not None and getattr(mw, "col", None) is not None:
        try:
            for d in mw.col.decks.all_names_and_ids():
                d_name = getattr(d, "name", None) or (d.get("name") if isinstance(d, dict) else str(d))
                d_id = getattr(d, "id", None) or (d.get("id") if isinstance(d, dict) else 1)
                decks.append((str(d_name), int(d_id)))
        except Exception:
            try:
                for d in mw.col.decks.all():
                    decks.append((str(d.get("name", "Default")), int(d.get("id", 1))))
            except Exception:
                pass
    else:
        try:
            deck_map = _ankiconnect_call("deckNamesAndIds") or {}
            for name, d_id in deck_map.items():
                decks.append((str(name), int(d_id)))
        except Exception:
            pass

    if not decks:
        decks = [("TOEIC", 1), ("Default", 2)]

    def _sort_key(item: Tuple[str, int]) -> Tuple[int, str]:
        name_low = item[0].strip().lower()
        if name_low == "toeic":
            return (0, name_low)
        if name_low in ("default", "mặc định"):
            return (2, name_low)
        return (1, name_low)

    decks.sort(key=_sort_key)
    return decks


def resolve_deck_notetype_and_fields(deck_name: str) -> Tuple[str, List[str], Dict[str, Any]]:
    """
    Inspect `deck_name` and return `(note_type_name, field_names, deck_context)`.
    If `deck_name` has 0 existing notes (`not note_type_name` from `inspect_deck_context`)
    and `auto_apply_on_new_deck` is enabled, automatically ensures & returns the 12-field
    Rich Note Type (`Ảnh minh họa + Ví dụ + Voice phát âm`).
    """
    ctx = inspect_deck_context(deck_name)
    note_type_name = str(ctx.get("note_type_name") or "").strip()
    field_names = list(ctx.get("field_names") or [])

    if note_type_name and field_names:
        return note_type_name, field_names, ctx

    if not note_type_name:
        rules = get_default_card_rules_safe()
        if rules.get("auto_apply_on_new_deck", True):
            ensure_fn = _resolve_ensure_rich_notetype_fn()
            if ensure_fn is not None:
                try:
                    rich_nt, rich_fields = ensure_fn(deck_name)
                    if rich_nt and rich_fields:
                        ctx["note_type_name"] = str(rich_nt)
                        ctx["field_names"] = [str(f) for f in rich_fields]
                        return ctx["note_type_name"], ctx["field_names"], ctx
                except Exception:
                    pass

    if mw is not None and getattr(mw, "col", None) is not None:
        try:
            cur_m = mw.col.models.current()
            if isinstance(cur_m, dict) and cur_m.get("flds"):
                note_type_name = str(cur_m.get("name") or "Basic")
                field_names = [str(f.get("name", "")) for f in cur_m.get("flds", []) if f.get("name")]
        except Exception:
            pass
    else:
        try:
            model_map = _ankiconnect_call("modelNamesAndIds") or {}
            preferred = next((m for m in model_map.keys() if "toeic" in m.lower()), None) or next(
                iter(model_map.keys()), "Basic"
            )
            flds = _ankiconnect_call("modelFieldNames", {"modelName": preferred}) or ["Front", "Back"]
            note_type_name = str(preferred)
            field_names = [str(x) for x in flds]
        except Exception:
            pass

    if not note_type_name:
        note_type_name = "Basic"
    if not field_names:
        field_names = ["Front", "Back"]

    ctx["note_type_name"] = note_type_name
    ctx["field_names"] = field_names
    return note_type_name, field_names, ctx


def save_card_to_anki_deck(
    deck_name: str,
    note_type_name: str,
    card_fields: Dict[str, str],
    tags: Optional[List[str]] = None,
) -> int:
    """Save a single generated card dictionary into `deck_name` using `note_type_name`."""
    clean_tags = [str(t).strip() for t in (tags or ["ai_generated"]) if str(t).strip()]

    if mw is not None and getattr(mw, "col", None) is not None:
        deck_id = int(mw.col.decks.id(deck_name))
        model_obj = mw.col.models.by_name(note_type_name)
        if not model_obj:
            all_models = mw.col.models.all()
            model_obj = all_models[0] if all_models else None
        if not model_obj:
            raise RuntimeError(f"Không tìm thấy Note Type '{note_type_name}' trong Anki.")

        note = mw.col.new_note(model_obj)
        for f_name, f_val in card_fields.items():
            if f_name in note:
                note[f_name] = str(f_val or "")
            else:
                for nk in note.keys():
                    if nk.strip().lower() == f_name.strip().lower():
                        note[nk] = str(f_val or "")
                        break

        for tag in clean_tags:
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
        return int(getattr(note, "id", 1) or 1)

    note_payload = {
        "deckName": deck_name,
        "modelName": note_type_name,
        "fields": {k: str(v or "") for k, v in card_fields.items()},
        "tags": clean_tags,
        "options": {"allowDuplicate": True},
    }
    res = _ankiconnect_call("addNote", {"note": note_payload})
    return int(res or 1)


def _format_card_preview_summary_html(
    deck_name: str,
    note_type_name: str,
    card: Dict[str, str],
    saved: bool = True,
    dark: Optional[bool] = None,
) -> str:
    """Build a compact 1-line pill summary of a newly generated/added card for the Deck Browser bar."""
    p = get_palette(dark)
    headword = (
        card.get("Hanzi")
        or card.get("Target word")
        or card.get("Word")
        or card.get("Front")
        or next((v for v in card.values() if str(v).strip()), "")
    )
    transcription = (
        card.get("Pinyin")
        or card.get("Transcription")
        or card.get("Pronunciation")
        or card.get("IPA")
        or ""
    )
    hanviet = card.get("HanViet") or ""
    word_type = card.get("Word type") or ""
    meaning = card.get("Vietnamese") or card.get("Meaning") or card.get("Back") or ""

    ui_lang = get_ui_language()
    badge_text = tr("badge_added", ui_lang) if saved else tr("badge_draft", ui_lang)
    check_svg = get_inline_svg("check", p["success"], 13)

    summary_parts = [f"<b>{html.escape(str(headword))}</b>"]
    if word_type:
        summary_parts.append(f"<span style='color:{p['primary']};'>{html.escape(str(word_type))}</span>")
    if transcription:
        summary_parts.append(
            f"<span style='color:{p['muted_foreground']};'>{html.escape(str(transcription))}</span>"
        )
    if hanviet:
        summary_parts.append(
            f"<span style='color:{p['primary']};font-weight:600;'>[{html.escape(str(hanviet))}]</span>"
        )
    if meaning:
        summary_parts.append(f"— <b style='color:{p['accent']};'>{html.escape(str(meaning))}</b>")

    return (
        f"<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;"
        f"background:{p['card_alt']};border:1px solid {p['border']};border-left:3px solid {p['success']};"
        f"border-radius:6px;padding:4px 10px;margin-top:5px;font-size:11.5px;color:{p['foreground']};'>"
        f"<div>{check_svg} <span style='color:{p['success']};font-weight:700;'>[{html.escape(badge_text)} → {html.escape(deck_name)}]</span> "
        + " ".join(summary_parts)
        + f"</div>"
        f"<span style='font-size:10.5px;color:{p['muted_foreground']};white-space:nowrap;'>"
        f"{html.escape(note_type_name)} ({len(card)})</span>"
        f"</div>"
    )


# ============================================================================
# 1. Slim 1-Row Deck Browser Pill Bar (`setup_deck_browser_box()`)
# ============================================================================


def build_deck_browser_box_html(
    selected_deck: str = "",
    status_html: str = "",
    dark: Optional[bool] = None,
    mode: Optional[str] = None,
) -> str:
    """
    Build the sleek, ultra-compact 1-row HTML/CSS/JS Pill Bar rendered inside Anki's Deck Browser.
    Uses 0ms cached models (`AIClient.list_models(active_provider, live=False)`).
    Supports toggling inline Meaning Lookup Chat mode (`mode='lookup'`) without widening the bar.
    """
    global _last_selected_deck_name

    active_mode = "lookup" if (mode or _deck_browser_mode) == "lookup" else "card"
    p = get_palette(dark)
    ui_lang = get_ui_language()
    active_provider = ConfigManager.get_provider()
    active_model = ConfigManager.get_model(active_provider)
    if is_legacy_fake_model(active_model):
        active_model = ""

    try:
        models = [
            m
            for m in (AIClient.list_models(active_provider, live=False) or [])
            if isinstance(m, str) and not is_legacy_fake_model(m)
        ]
    except TypeError:
        models = get_cached_models_instant(active_provider)
    except Exception:
        models = []

    if active_model and active_model not in models:
        models.insert(0, active_model)

    decks = list_available_decks()
    target_deck = selected_deck or _last_selected_deck_name
    if not target_deck or not any(d[0] == target_deck for d in decks):
        target_deck = decks[0][0] if decks else "TOEIC"
    _last_selected_deck_name = target_deck

    nt_name, nt_fields, deck_ctx = resolve_deck_notetype_and_fields(target_deck)
    total_notes = int(deck_ctx.get("total_notes") or 0)

    provider_options = []
    for p_key, p_label in get_short_provider_labels(ui_lang):
        sel = "selected" if p_key == active_provider else ""
        provider_options.append(
            f'<option value="{html.escape(p_key)}" {sel}>{html.escape(p_label)}</option>'
        )

    model_options = []
    if models:
        for m_name in models[:25]:
            sel = "selected" if m_name == active_model else ""
            model_options.append(
                f'<option value="{html.escape(m_name)}" {sel}>{html.escape(m_name)}</option>'
            )
    else:
        model_options.append(
            f'<option value="">{html.escape(tr("quick_no_model_opt", ui_lang))}</option>'
        )

    deck_options = []
    for d_name, _ in decks:
        sel = "selected" if d_name == target_deck else ""
        deck_options.append(
            f'<option value="{html.escape(d_name)}" {sel}>{html.escape(d_name)}</option>'
        )

    svg_sparkles = get_inline_svg("sparkles", p["primary"], 15)
    svg_bolt = get_inline_svg("bolt", "currentColor", 13)
    svg_send = get_inline_svg("send", "currentColor", 13)
    svg_chat = get_inline_svg("message", p["on_primary"] if active_mode == "lookup" else "currentColor", 14)
    svg_book = get_inline_svg("book_open", "currentColor", 14)
    svg_settings = get_inline_svg("settings", "currentColor", 14)
    svg_dock = get_inline_svg("panel_right", "currentColor", 13)
    svg_trash = get_inline_svg("trash", "currentColor", 13)

    status_block = status_html or _last_deck_browser_status_html
    if active_mode == "lookup" and not status_html:
        card_lang = ConfigManager.get_card_language()
        if _deck_browser_chat_history:
            chat_html = render_chat_history_html(
                _deck_browser_chat_history,
                palette=p,
                ui_lang=ui_lang,
                deck_name=target_deck,
            )
            term_label = _deck_browser_last_term or "..."
            if len(term_label) > 18:
                term_label = term_label[:16] + "…"
            save_btn_html = (
                f"<button type='button' id='anki-ai-lookup-save-btn' class='anki-ai-btn anki-ai-btn-cta' "
                f"style='height:26px;padding:3px 9px;font-size:11.5px;' onclick='ankiAiSaveLookupToDeck()'>"
                f"{svg_bolt} <span>{html.escape(tr('quick_btn_save_lookup', ui_lang, term=term_label, deck=target_deck))}</span></button>"
            )
            panel_body = (
                f"<div id='anki-ai-lookup-messages' style='max-height:220px;overflow-y:auto;padding:6px 8px;"
                f"margin-top:5px;background:{p['card']};border:1px solid {p['border']};border-radius:6px;'>"
                f"{chat_html}</div>"
                f"<div id='anki-ai-lookup-actions' style='display:flex;align-items:center;justify-content:space-between;"
                f"gap:6px;margin-top:5px;'>"
                f"{save_btn_html}"
                f"<div style='display:flex;align-items:center;gap:5px;'>"
                f"<button type='button' id='anki-ai-lookup-dock-btn' class='anki-ai-btn anki-ai-btn-icon' "
                f"style='height:26px;padding:3px 8px;font-size:11.5px;' onclick=\"pycmd('anki_ai_box:open_lookup_dock')\">"
                f"{svg_dock} <span>{html.escape(tr('quick_btn_open_dock', ui_lang))}</span></button>"
                f"<button type='button' id='anki-ai-lookup-clear-btn' class='anki-ai-btn anki-ai-btn-icon' "
                f"style='height:26px;padding:3px 8px;font-size:11.5px;' onclick=\"pycmd('anki_ai_box:clear_lookup')\">"
                f"{svg_trash} <span>{html.escape(tr('quick_btn_clear_chat', ui_lang))}</span></button>"
                f"</div></div>"
            )
        else:
            panel_body = (
                f"<div style='font-size:11.5px;color:{p['muted_foreground']};margin-top:4px;padding:2px;'>"
                f"{tr('quick_lookup_hint', ui_lang, deck=html.escape(target_deck), card_lang=html.escape(card_lang))}</div>"
            )
        extra_banner = f"<div style='margin-top:4px;'>{status_block}</div>" if status_block else ""
        status_block = f"<div id='anki-ai-lookup-panel'>{panel_body}{extra_banner}</div>"
    elif not status_block:
        is_zh_deck = any(
            kw in f"{target_deck} {nt_name}".lower()
            for kw in ("chinese", "tiếng trung", "tieng trung", "hsk", "mandarin", "pinyin", "hanzi", "中文", "汉语")
        )
        rule_tag = (
            tr("quick_status_zh_tag", ui_lang)
            if is_zh_deck
            else tr("quick_status_rich_tag", ui_lang)
        )
        status_hint_html = tr(
            "quick_status_hint",
            ui_lang,
            nt=html.escape(nt_name),
            fields=len(nt_fields),
            total=total_notes,
        )
        status_action_html = tr("quick_status_action", ui_lang, rule_tag=html.escape(rule_tag))
        status_block = (
            f"<div style='font-size:11px;color:{p['muted_foreground']};margin-top:3px;padding:0 2px;"
            f"display:flex;justify-content:space-between;align-items:center;'>"
            f"<span>{status_hint_html}</span>"
            f"<span>{status_action_html}</span>"
            f"</div>"
        )

    return f"""
<style>
.anki-ai-pro-box {{
    font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
    background-color: {p['surface']};
    color: {p['foreground']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 6px 10px;
    margin: 8px auto 10px auto;
    max-width: 680px;
    box-sizing: border-box;
    text-align: left;
}}
.anki-ai-slim-bar {{
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: nowrap;
}}
.anki-ai-brand-pill {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    font-weight: 700;
    color: {p['primary']};
    white-space: nowrap;
    padding-right: 2px;
}}
.anki-ai-pro-select, .anki-ai-pro-input {{
    background-color: {p['card_alt']};
    color: {p['foreground']};
    border: 1px solid {p['input_border']};
    border-radius: 6px;
    padding: 4px 7px;
    font-size: 12px;
    height: 28px;
    box-sizing: border-box;
    transition: border-color 150ms ease, box-shadow 150ms ease;
}}
.anki-ai-pro-select {{
    cursor: pointer;
}}
.anki-ai-pro-select option {{
    background-color: {p['card']};
    color: {p['foreground']};
}}
.anki-ai-pro-select:focus, .anki-ai-pro-input:focus {{
    border-color: {p['ring']};
    outline: none;
    box-shadow: 0 0 0 2px {p['ring_alpha']};
}}
.anki-ai-btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    border-radius: 6px;
    padding: 4px 10px;
    height: 28px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 150ms ease, border-color 150ms ease;
    box-sizing: border-box;
}}
.anki-ai-btn:focus-visible {{
    outline: 2px solid {p['ring']};
    outline-offset: 1px;
}}
.anki-ai-btn-cta {{
    background-color: {p['accent']};
    color: {p['on_accent']};
    border: 1px solid {p['accent']};
}}
.anki-ai-btn-cta:hover {{
    background-color: {p['accent_hover']};
    border-color: {p['accent_hover']};
}}
.anki-ai-btn-icon {{
    background-color: {p['card_alt']};
    color: {p['foreground']};
    border: 1px solid {p['border']};
    padding: 4px 7px;
}}
.anki-ai-btn-icon:hover {{
    border-color: {p['primary']};
    color: {p['primary']};
}}
.anki-ai-btn-chat-active {{
    background-color: {p['primary']};
    color: {p['on_primary']};
    border-color: {p['primary']};
}}
.anki-ai-btn-chat-active:hover {{
    background-color: {p['primary_hover']};
    border-color: {p['primary_hover']};
    color: {p['on_primary']};
}}
@keyframes ankiAiDotBlink {{
    0%, 20% {{ opacity: 0.25; transform: scale(0.85); }}
    50% {{ opacity: 1; transform: scale(1.15); }}
    100% {{ opacity: 0.25; transform: scale(0.85); }}
}}
.anki-ai-thinking-dots {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    margin-left: 6px;
    vertical-align: middle;
}}
.anki-ai-thinking-dots span {{
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background-color: {p['primary']};
    animation: ankiAiDotBlink 1.2s infinite ease-in-out;
}}
.anki-ai-thinking-dots span:nth-child(2) {{
    animation-delay: 0.2s;
}}
.anki-ai-thinking-dots span:nth-child(3) {{
    animation-delay: 0.4s;
}}
@media (max-width: 640px) {{
    .anki-ai-slim-bar {{
        flex-wrap: wrap;
    }}
}}
@media (prefers-reduced-motion: reduce) {{
    .anki-ai-pro-select, .anki-ai-pro-input, .anki-ai-btn {{
        transition: none !important;
    }}
}}
</style>

<div id="anki-ai-supporter-box" class="anki-ai-pro-box" role="region" aria-label="{html.escape(tr('quick_bar_aria', ui_lang))}">
    <div class="anki-ai-slim-bar">
        <span class="anki-ai-brand-pill" title="{html.escape(tr('quick_brand_tip', ui_lang))}">
            {svg_sparkles} <span>AI</span>
        </span>

        <select id="anki-ai-deck-sel" class="anki-ai-pro-select" style="max-width:112px;"
            title="{html.escape(tr('quick_deck_tip', ui_lang))}"
            onchange="pycmd('anki_ai_box:set_deck:' + this.value)">
            {''.join(deck_options)}
        </select>

        <select id="anki-ai-prov-sel" class="anki-ai-pro-select" style="max-width:92px;"
            title="{html.escape(tr('quick_prov_tip', ui_lang))}"
            onchange="pycmd('anki_ai_box:set_provider:' + this.value)">
            {''.join(provider_options)}
        </select>

        <select id="anki-ai-model-sel" class="anki-ai-pro-select" style="max-width:120px;"
            title="{html.escape(tr('quick_model_tip', ui_lang))}"
            onchange="pycmd('anki_ai_box:set_model:' + this.value)">
            {''.join(model_options)}
        </select>

        <input id="anki-ai-word-input" type="text" class="anki-ai-pro-input" style="flex:1;min-width:105px;"
            placeholder="{html.escape(tr('quick_lookup_ph' if active_mode == 'lookup' else 'quick_word_ph', ui_lang))}"
            onkeydown="if(event.key==='Enter'){{event.preventDefault();ankiAiSubmitQuickBox('{'lookup_chat' if active_mode == 'lookup' else 'generate_and_add'}');}}" />

        <button type="button" id="anki-ai-btn-add" class="anki-ai-btn anki-ai-btn-cta"
            title="{html.escape(tr('quick_btn_ask_tip' if active_mode == 'lookup' else 'quick_btn_add_one_tip', ui_lang))}"
            onclick="ankiAiSubmitQuickBox('{'lookup_chat' if active_mode == 'lookup' else 'generate_and_add'}')">
            {svg_send if active_mode == 'lookup' else svg_bolt} <span>{html.escape(tr('quick_btn_ask' if active_mode == 'lookup' else 'quick_btn_add_one', ui_lang))}</span>
        </button>

        <button type="button" id="anki-ai-btn-chat" class="anki-ai-btn anki-ai-btn-icon {'anki-ai-btn-chat-active' if active_mode == 'lookup' else ''}"
            onclick="ankiAiOpenChatBox()" title="{html.escape(tr('quick_btn_open_chat_box_tip', ui_lang))}">
            {svg_chat}
        </button>

        <button type="button" class="anki-ai-btn anki-ai-btn-icon"
            onclick="pycmd('anki_ai_box:open_studio')" title="{html.escape(tr('quick_studio_tip', ui_lang))}">
            {svg_book}
        </button>

        <button type="button" class="anki-ai-btn anki-ai-btn-icon"
            onclick="pycmd('anki_ai_box:open_settings')" title="{html.escape(tr('quick_settings_tip', ui_lang))}">
            {svg_settings}
        </button>
    </div>

    <div id="anki-ai-box-status">
        {status_block}
    </div>
</div>

<script>
function ankiAiSubmitQuickBox(mode) {{
    var deckEl = document.getElementById('anki-ai-deck-sel');
    var modelEl = document.getElementById('anki-ai-model-sel');
    var provEl = document.getElementById('anki-ai-prov-sel');
    var wordEl = document.getElementById('anki-ai-word-input');
    var statusEl = document.getElementById('anki-ai-box-status');
    var wordVal = wordEl ? wordEl.value.trim() : '';
    if (mode === 'lookup_chat' && !wordVal) {{
        if (wordEl) wordEl.focus();
        return;
    }}
    var actualMode = (mode === 'lookup_chat') ? 'lookup_chat' : (wordVal ? mode : 'generate_one_new');
    var payload = JSON.stringify({{
        mode: actualMode,
        provider: provEl ? provEl.value : '',
        model: modelEl ? modelEl.value : '',
        deck: deckEl ? deckEl.value : 'TOEIC',
        word: wordVal
    }});
    if (statusEl) {{
        var genTpl = (actualMode === 'lookup_chat')
            ? {json.dumps(tr("quick_lookup_thinking", ui_lang, deck="__DECK__"))}
            : {json.dumps(tr("quick_generating_bar", ui_lang, deck="__DECK__"))};
        var msgTxt = genTpl.replace('__DECK__', (deckEl ? deckEl.value : '')).replace(/\\.{2,}$/, '');
        statusEl.innerHTML = "<div style='color:{p['primary']};font-weight:600;font-size:11.5px;margin-top:4px;display:flex;align-items:center;'><span>" + msgTxt + "</span><span class='anki-ai-thinking-dots'><span></span><span></span><span></span></span></div>";
    }}
    pycmd('anki_ai_box:run:' + payload);
}}
function ankiAiOpenChatBox() {{
    var wordEl = document.getElementById('anki-ai-word-input');
    var deckEl = document.getElementById('anki-ai-deck-sel');
    var modelEl = document.getElementById('anki-ai-model-sel');
    var provEl = document.getElementById('anki-ai-prov-sel');
    var wordVal = wordEl ? wordEl.value.trim() : '';
    var payload = JSON.stringify({{
        word: wordVal,
        deck: deckEl ? deckEl.value : 'TOEIC',
        provider: provEl ? provEl.value : '',
        model: modelEl ? modelEl.value : ''
    }});
    if (wordEl && wordVal) wordEl.value = '';
    pycmd('anki_ai_box:open_chat_box:' + payload);
}}
function ankiAiToggleLookupMode() {{
    ankiAiOpenChatBox();
}}
function ankiAiSaveLookupToDeck() {{
    var deckEl = document.getElementById('anki-ai-deck-sel');
    var modelEl = document.getElementById('anki-ai-model-sel');
    var provEl = document.getElementById('anki-ai-prov-sel');
    var statusEl = document.getElementById('anki-ai-box-status');
    var payload = JSON.stringify({{
        deck: deckEl ? deckEl.value : 'TOEIC',
        provider: provEl ? provEl.value : '',
        model: modelEl ? modelEl.value : ''
    }});
    if (statusEl) {{
        var genTpl = {json.dumps(tr("quick_generating_bar", ui_lang, deck="__DECK__"))};
        var msgTxt = genTpl.replace('__DECK__', (deckEl ? deckEl.value : '')).replace(/\\.{2,}$/, '');
        statusEl.innerHTML = "<div style='color:{p['primary']};font-weight:600;font-size:11.5px;margin-top:4px;display:flex;align-items:center;'><span>" + msgTxt + "</span><span class='anki-ai-thinking-dots'><span></span><span></span><span></span></span></div>";
    }}
    pycmd('anki_ai_box:save_lookup:' + payload);
}}
</script>
"""


def _trigger_deck_browser_async_models(provider: str, notify: bool = False) -> None:
    """Fetch live models for `provider` in background QThread and refresh Deck Browser when done."""
    global _deck_browser_model_worker
    try:
        if _deck_browser_model_worker is not None and _deck_browser_model_worker.isRunning():
            return
    except RuntimeError:
        _deck_browser_model_worker = None

    def _task() -> List[str]:
        return fetch_models_live_sync(provider, timeout=8)

    worker = AsyncTaskWorker(_task, None)
    register_bg_worker(worker)
    _deck_browser_model_worker = worker

    def _done(models: List[str]) -> None:
        if _quick_dock_instance is not None:
            _quick_dock_instance.sync_from_config()
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass
        cur_lang = get_ui_language()
        prov_disp = get_provider_display_name(provider, cur_lang, short=True)
        if notify and models:
            tooltip(
                tr("quick_models_loaded_tip", cur_lang, count=len(models), provider=prov_disp)
            )

    def _err(err: str) -> None:
        if notify:
            cur_lang = get_ui_language()
            prov_disp = get_provider_display_name(provider, cur_lang, short=True)
            first_line = (err.splitlines()[0] if err else tr("err_model_fetch_generic", cur_lang)).strip()
            tooltip(
                tr("quick_models_err_tip", cur_lang, provider=prov_disp, err=first_line[:100])
            )

    worker.succeeded.connect(_done)
    worker.failed.connect(_err)
    worker.start()


def _on_deck_browser_will_render_content(deck_browser: Any, content: Any) -> None:
    """Hook for `gui_hooks.deck_browser_will_render_content`."""
    try:
        box_html = build_deck_browser_box_html()
        if hasattr(content, "tree") and isinstance(content.tree, str):
            content.tree = box_html + content.tree
        elif hasattr(content, "stats") and isinstance(content.stats, str):
            content.stats = box_html + content.stats
    except Exception as exc:
        print(f"[AnkiAISupporter] Error rendering Deck Browser box: {exc}")


def _run_deck_browser_ai_generation(payload_dict: Dict[str, Any]) -> None:
    """Run asynchronous 1-click card generation triggered from the Slim Deck Browser Pill Bar."""
    global _deck_browser_worker, _last_deck_browser_status_html, _last_selected_deck_name

    ui_lang = get_ui_language()
    try:
        if _deck_browser_worker is not None and _deck_browser_worker.isRunning():
            tooltip(tr("quick_busy_tip", ui_lang))
            return
    except RuntimeError:
        _deck_browser_worker = None

    mode = str(payload_dict.get("mode") or "generate_and_add")
    provider = str(payload_dict.get("provider") or ConfigManager.get_provider()).strip()
    model = str(payload_dict.get("model") or ConfigManager.get_model(provider)).strip()
    if is_legacy_fake_model(model):
        model = ""
    deck_name = str(payload_dict.get("deck") or _last_selected_deck_name or "TOEIC").strip()
    word_input = str(payload_dict.get("word") or "").strip()
    extra_instructions = str(payload_dict.get("extra_instructions") or "").strip()

    _last_selected_deck_name = deck_name
    ConfigManager.set_provider(provider)
    if model:
        ConfigManager.set_model(model, provider)

    nt_name, field_names, deck_ctx = resolve_deck_notetype_and_fields(deck_name)
    sample_notes = deck_ctx.get("sample_notes") or []
    existing_words = deck_ctx.get("existing_words") or []
    tags = (deck_ctx.get("tags") or ["ai_generated"])[:2]
    card_language = ConfigManager.get_card_language()

    if mode == "generate_one_new" or not word_input:
        prompt_text = (
            f"Generate 1 high-value, non-duplicate vocabulary card for the '{deck_name}' deck."
        )
    else:
        prompt_text = word_input

    card_gen = CardGenerator()

    def _bg_task() -> Dict[str, str]:
        resolved_model = model
        if not resolved_model:
            live_models = fetch_models_live_sync(provider, timeout=8)
            if live_models:
                resolved_model = live_models[0]

        if word_input and mode != "generate_one_new" and len(word_input.split()) <= 4:
            seed: Dict[str, str] = {f: "" for f in field_names}
            headword_key = next(
                (
                    f
                    for f in field_names
                    if f.strip().lower()
                    in ("hanzi", "target word", "word", "front", "term", "vocabulary")
                ),
                field_names[0],
            )
            seed[headword_key] = word_input
            return card_gen.autofill_note_fields(
                note_type_name=nt_name,
                current_fields_dict=seed,
                language=card_language,
                provider=provider,
                model=resolved_model,
                overwrite_existing=False,
                deck_name=deck_name,
                sample_notes=sample_notes,
                existing_words=existing_words,
                extra_instructions=extra_instructions,
            )

        cards = card_gen.generate_cards_batch(
            topic_or_text=prompt_text,
            note_type_name=nt_name,
            field_names=field_names,
            count=1,
            language=card_language,
            extra_instructions=extra_instructions,
            provider=provider,
            model=resolved_model,
            deck_name=deck_name,
            sample_notes=sample_notes,
            existing_words=existing_words,
        )
        if not cards:
            raise RuntimeError(tr("default_deck_err", ui_lang))
        return cards[0]

    worker = AsyncTaskWorker(_bg_task, None)
    register_bg_worker(worker)

    def _on_success(card: Dict[str, str]) -> None:
        global _last_deck_browser_status_html
        cur_lang = get_ui_language()
        try:
            save_card_to_anki_deck(
                deck_name=deck_name,
                note_type_name=nt_name,
                card_fields=card,
                tags=tags,
            )
            _last_deck_browser_status_html = _format_card_preview_summary_html(
                deck_name=deck_name,
                note_type_name=nt_name,
                card=card,
                saved=True,
            )
            if _quick_dock_instance is not None:
                _quick_dock_instance.select_deck(deck_name)
                _quick_dock_instance.populate_generated_card(card, field_names)
            if mw is not None and getattr(mw, "deckBrowser", None) is not None:
                mw.deckBrowser.refresh()
            tooltip(tr("quick_added_tip", cur_lang, deck=deck_name))
        except Exception as save_exc:
            p = get_palette()
            _last_deck_browser_status_html = (
                f"<div style='color:{p['destructive']};font-weight:600;font-size:11.5px;margin-top:4px;'>"
                f"{html.escape(tr('quick_save_err', cur_lang, err=str(save_exc)))}</div>"
            )
            if mw is not None and getattr(mw, "deckBrowser", None) is not None:
                mw.deckBrowser.refresh()

    def _on_error(err_msg: str) -> None:
        global _last_deck_browser_status_html
        p = get_palette()
        cur_lang = get_ui_language()
        _last_deck_browser_status_html = (
            f"<div style='background:{p['destructive_bg']};border:1px solid {p['destructive']};"
            f"color:{p['destructive']};border-radius:6px;padding:4px 8px;font-size:11.5px;margin-top:4px;'>"
            f"<b>{html.escape(tr('quick_ai_err_prefix', cur_lang))}</b> {html.escape(str(err_msg)[:180])}</div>"
        )
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass

    worker.succeeded.connect(_on_success)
    worker.failed.connect(_on_error)
    _deck_browser_worker = worker
    worker.start()


def _run_deck_browser_lookup_chat(payload_dict: Dict[str, Any]) -> None:
    """Run asynchronous multi-turn meaning lookup chat from the Deck Browser Pill Bar."""
    global _deck_browser_chat_worker, _last_deck_browser_status_html, _last_selected_deck_name
    global _deck_browser_chat_history, _deck_browser_last_term, _deck_browser_last_reply, _deck_browser_mode

    ui_lang = get_ui_language()
    try:
        if _deck_browser_chat_worker is not None and _deck_browser_chat_worker.isRunning():
            tooltip(tr("quick_busy_tip", ui_lang))
            return
    except RuntimeError:
        _deck_browser_chat_worker = None

    _deck_browser_mode = "lookup"
    provider = str(payload_dict.get("provider") or ConfigManager.get_provider()).strip()
    model = str(payload_dict.get("model") or ConfigManager.get_model(provider)).strip()
    if is_legacy_fake_model(model):
        model = ""
    deck_name = str(payload_dict.get("deck") or _last_selected_deck_name or "TOEIC").strip()
    query = str(payload_dict.get("word") or "").strip()
    if not query:
        return

    _last_selected_deck_name = deck_name
    _last_deck_browser_status_html = ""
    ConfigManager.set_provider(provider)
    if model:
        ConfigManager.set_model(model, provider)

    nt_name, field_names, _ = resolve_deck_notetype_and_fields(deck_name)
    card_language = ConfigManager.get_card_language()
    rules = get_default_card_rules_safe()

    _deck_browser_chat_history.append({"role": "user", "content": query})
    _deck_browser_chat_history = trim_chat_history(_deck_browser_chat_history)
    messages_snapshot = [dict(m) for m in _deck_browser_chat_history]
    system_prompt = build_meaning_lookup_system_prompt(
        card_language=card_language,
        deck_name=deck_name,
        note_type_name=nt_name,
        field_names=field_names,
        query_text=query,
        chinese_rules=rules,
    )

    ai_client = AIClient()

    def _bg_task() -> str:
        resolved_model = model
        if not resolved_model:
            live_models = fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)
            if live_models:
                resolved_model = live_models[0]
        return ai_client.chat_messages(
            messages=messages_snapshot,
            system_prompt=system_prompt,
            json_mode=False,
            provider=provider,
            model=resolved_model,
            timeout=45,
        )

    worker = AsyncTaskWorker(_bg_task, None)
    register_bg_worker(worker)

    def _on_success(reply_raw: str) -> None:
        global _deck_browser_chat_history, _deck_browser_last_term, _deck_browser_last_reply, _last_deck_browser_status_html
        visible_reply, tag_words = strip_lookup_metadata_tags(reply_raw)
        _deck_browser_chat_history.append({"role": "assistant", "content": visible_reply})
        _deck_browser_chat_history = trim_chat_history(_deck_browser_chat_history)
        _deck_browser_last_reply = visible_reply
        _deck_browser_last_term = (
            tag_words[0]
            if tag_words
            else extract_lookup_headword(_deck_browser_chat_history, fallback_query=query)
        )
        _last_deck_browser_status_html = ""
        if _quick_dock_instance is not None:
            _quick_dock_instance.select_deck(deck_name)
            _quick_dock_instance.load_chat_history(
                _deck_browser_chat_history,
                last_term=_deck_browser_last_term,
                last_reply=_deck_browser_last_reply,
            )
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()

    def _on_error(err_msg: str) -> None:
        global _last_deck_browser_status_html, _deck_browser_chat_history
        if _deck_browser_chat_history and _deck_browser_chat_history[-1].get("role") == "user":
            _deck_browser_chat_history.pop()
        p = get_palette()
        cur_lang = get_ui_language()
        _last_deck_browser_status_html = (
            f"<div style='background:{p['destructive_bg']};border:1px solid {p['destructive']};"
            f"color:{p['destructive']};border-radius:6px;padding:4px 8px;font-size:11.5px;margin-top:4px;'>"
            f"<b>{html.escape(tr('quick_ai_err_prefix', cur_lang))}</b> {html.escape(str(err_msg)[:180])}</div>"
        )
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass

    worker.succeeded.connect(_on_success)
    worker.failed.connect(_on_error)
    _deck_browser_chat_worker = worker
    worker.start()


def _run_deck_browser_save_lookup_card(payload_dict: Dict[str, Any]) -> None:
    """Create and save a full rich flashcard from the latest Deck Browser meaning lookup."""
    term = _deck_browser_last_term or extract_lookup_headword(_deck_browser_chat_history)
    if not (term or _deck_browser_last_reply):
        return
    gen_payload = dict(payload_dict)
    gen_payload["mode"] = "generate_and_add"
    gen_payload["word"] = term or _deck_browser_last_reply[:80]
    if _deck_browser_last_reply:
        gen_payload["extra_instructions"] = (
            f"Match the exact word sense and nuance explained in this lookup note:\n{_deck_browser_last_reply[:1000]}"
        )
    _run_deck_browser_ai_generation(gen_payload)


def handle_deck_browser_js_message(
    handled: Tuple[bool, Any], message: str, context: Any
) -> Tuple[bool, Any]:
    """Hook for `gui_hooks.webview_did_receive_js_message` handling `anki_ai_box:*` commands."""
    global _last_selected_deck_name, _last_deck_browser_status_html
    global _deck_browser_mode, _deck_browser_chat_history, _deck_browser_last_term, _deck_browser_last_reply

    if not isinstance(message, str) or not message.startswith("anki_ai_box:"):
        return handled

    cmd_body = message[len("anki_ai_box:") :]

    if cmd_body == "open_studio":
        open_studio_dialog(mw)
        return (True, None)

    if cmd_body == "open_settings":
        open_settings_dialog(mw)
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()
        return (True, None)

    if cmd_body == "toggle_dock":
        toggle_quick_dock(mw)
        return (True, None)

    if cmd_body.startswith("open_chat_box:"):
        raw_json = cmd_body[len("open_chat_box:") :].strip()
        try:
            payload = json.loads(raw_json) if raw_json else {}
        except Exception:
            payload = {}
        prov = str(payload.get("provider") or "").strip()
        mod = str(payload.get("model") or "").strip()
        if prov:
            ConfigManager.set_provider(prov)
        if mod and not is_legacy_fake_model(mod):
            ConfigManager.set_model(mod, prov or None)
        deck_val = str(payload.get("deck") or _last_selected_deck_name or "").strip()
        if deck_val:
            _last_selected_deck_name = deck_val
        word_val = str(payload.get("word") or "").strip()
        from .chat_dialog import open_chat_box

        open_chat_box(mw, initial_query=word_val, deck_name=deck_val)
        return (True, None)

    if cmd_body == "open_lookup_dock":
        dock = get_or_create_quick_dock(mw)
        if dock is not None:
            if _last_selected_deck_name:
                dock.select_deck(_last_selected_deck_name)
            dock.load_chat_history(
                _deck_browser_chat_history,
                last_term=_deck_browser_last_term,
                last_reply=_deck_browser_last_reply,
            )
            dock.set_mode("lookup")
            dock.show()
            dock.raise_()
        return (True, None)

    if cmd_body.startswith("set_mode:"):
        target_mode = cmd_body[len("set_mode:") :].strip().lower()
        _deck_browser_mode = "lookup" if target_mode == "lookup" else "card"
        _last_deck_browser_status_html = ""
        if _quick_dock_instance is not None:
            _quick_dock_instance.set_mode(_deck_browser_mode)
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()
        return (True, None)

    if cmd_body.startswith("toggle_chat:"):
        raw_json = cmd_body[len("toggle_chat:") :].strip()
        try:
            payload = json.loads(raw_json) if raw_json else {}
        except Exception:
            payload = {}
        word_val = str(payload.get("word") or "").strip()
        deck_val = str(payload.get("deck") or _last_selected_deck_name or "").strip()
        from .chat_dialog import open_chat_box

        open_chat_box(mw, initial_query=word_val, deck_name=deck_val)
        return (True, None)

    if cmd_body == "clear_lookup":
        _deck_browser_chat_history = []
        _deck_browser_last_term = ""
        _deck_browser_last_reply = ""
        _last_deck_browser_status_html = ""
        if _quick_dock_instance is not None:
            _quick_dock_instance.clear_lookup_chat()
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()
        return (True, None)

    if cmd_body.startswith("save_lookup:"):
        raw_json = cmd_body[len("save_lookup:") :].strip()
        try:
            payload = json.loads(raw_json) if raw_json else {}
        except Exception:
            payload = {}
        _run_deck_browser_save_lookup_card(payload)
        return (True, None)

    if cmd_body.startswith("set_provider:"):
        prov = cmd_body[len("set_provider:") :].strip()
        ConfigManager.set_provider(prov)
        _last_deck_browser_status_html = ""
        if _quick_dock_instance is not None:
            _quick_dock_instance.sync_from_config()
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()
        if not get_cached_models_instant(prov):
            _trigger_deck_browser_async_models(prov, notify=False)
        return (True, None)

    if cmd_body == "refresh_models":
        prov = ConfigManager.get_provider()
        _trigger_deck_browser_async_models(prov, notify=True)
        return (True, None)

    if cmd_body.startswith("set_model:"):
        model = cmd_body[len("set_model:") :].strip()
        if model and not is_legacy_fake_model(model):
            ConfigManager.set_model(model)
        if _quick_dock_instance is not None:
            _quick_dock_instance.sync_from_config()
        return (True, None)

    if cmd_body.startswith("set_deck:"):
        _last_selected_deck_name = cmd_body[len("set_deck:") :].strip()
        _last_deck_browser_status_html = ""
        if _quick_dock_instance is not None:
            _quick_dock_instance.select_deck(_last_selected_deck_name)
        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            mw.deckBrowser.refresh()
        return (True, None)

    if cmd_body.startswith("run:"):
        raw_json = cmd_body[len("run:") :].strip()
        try:
            payload = json.loads(raw_json) if raw_json else {}
        except Exception:
            payload = {"mode": "generate_and_add", "word": raw_json}
        if str(payload.get("mode") or "") == "lookup_chat":
            _run_deck_browser_lookup_chat(payload)
        else:
            _run_deck_browser_ai_generation(payload)
        return (True, None)

    return (True, None)


def _on_ui_language_changed_quick_box(_lang: str) -> None:
    global _last_deck_browser_status_html
    _last_deck_browser_status_html = ""
    if _quick_dock_instance is not None:
        try:
            _quick_dock_instance.sync_from_config()
        except Exception:
            pass


def setup_deck_browser_box() -> None:
    """Register Deck Browser hooks for the Slim 1-Row Pill Bar."""
    global _deck_browser_hooks_registered
    register_ui_language_listener(_on_ui_language_changed_quick_box)
    if _deck_browser_hooks_registered or gui_hooks is None:
        return
    _deck_browser_hooks_registered = True

    try:
        gui_hooks.deck_browser_will_render_content.append(_on_deck_browser_will_render_content)
    except Exception:
        pass
    try:
        gui_hooks.webview_did_receive_js_message.append(handle_deck_browser_js_message)
    except Exception:
        pass


# ============================================================================
# 2. Compact Opt-In Side Panel (`AIQuickDockWidget`)
# ============================================================================


class AIQuickDockWidget(QDockWidget):
    """
    Compact opt-in right-side `QDockWidget` (`Ctrl+Shift+B`), hidden by default on startup.
    Consolidates Deck, Provider, Model, 1-Click Generation, and Field Editor into a clean 280px panel.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        self.config_mgr = ConfigManager()
        self._ui_lang = get_ui_language(self.config_mgr)
        super().__init__(tr("dock_title", self._ui_lang), parent)
        self.setObjectName("AnkiAISupporterQuickDock")
        self.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.setMinimumWidth(270)
        self.setMaximumWidth(340)

        self.oauth_mgr = OAuthManager(self.config_mgr)
        self.ai_client = AIClient(self.config_mgr, self.oauth_mgr)
        self.card_gen = CardGenerator(self.ai_client, self.config_mgr)

        self._active_worker: Optional[AsyncTaskWorker] = None
        self._bg_workers: List[QThread] = []
        self._model_fetch_seq: int = 0
        self._is_closing: bool = False
        self._mode: str = "card"
        self._current_deck_name: str = "TOEIC"
        self._current_notetype_name: str = "Basic"
        self._current_fields: List[str] = ["Front", "Back"]
        self._current_deck_context: Dict[str, Any] = {}
        self._field_editors: Dict[str, QWidget] = {}

        self._build_ui()
        apply_pro_max_stylesheet(self)
        self.sync_from_config()
        self.reload_decks()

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
        super().closeEvent(event)

    @staticmethod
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

    def _build_ui(self) -> None:
        p = get_palette()
        container = QWidget(self)
        root = QVBoxLayout(container)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Compact Top Status Banner
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("statusBanner")
        self.banner_frame.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        banner_layout = QHBoxLayout(self.banner_frame)
        banner_layout.setContentsMargins(6, 4, 6, 4)
        banner_layout.setSpacing(6)

        self.banner_icon_label = QLabel()
        self.banner_icon_label.setPixmap(get_svg_icon("sparkles", size=14).pixmap(14, 14))
        banner_layout.addWidget(self.banner_icon_label)

        self.banner_label = QLabel(tr("dock_ready_banner", self._ui_lang))
        self.banner_label.setWordWrap(True)
        banner_layout.addWidget(self.banner_label, 1)
        root.addWidget(self.banner_frame)

        # Compact Header Frame: Deck + Provider + Model
        ctrl_frame = QFrame()
        ctrl_frame.setObjectName("dockSection")
        ctrl_grid = QGridLayout(ctrl_frame)
        ctrl_grid.setContentsMargins(6, 6, 6, 6)
        ctrl_grid.setSpacing(6)
        ctrl_grid.setColumnStretch(1, 1)

        self.deck_label = QLabel(tr("dock_deck_label", self._ui_lang))
        ctrl_grid.addWidget(self.deck_label, 0, 0)
        self.deck_combo = QComboBox()
        self._configure_compact_combo(self.deck_combo, min_chars=10, popup_min_width=250)
        self.deck_combo.currentIndexChanged.connect(self._on_deck_changed)
        ctrl_grid.addWidget(self.deck_combo, 0, 1, 1, 2)

        self.refresh_decks_btn = QPushButton()
        self.refresh_decks_btn.setMinimumHeight(28)
        self.refresh_decks_btn.setMinimumWidth(30)
        self.refresh_decks_btn.setIcon(get_svg_icon("refresh", size=14))
        self.refresh_decks_btn.setToolTip(tr("dock_refresh_decks_tip", self._ui_lang))
        self.refresh_decks_btn.clicked.connect(self.reload_decks)
        ctrl_grid.addWidget(self.refresh_decks_btn, 0, 3)

        self.source_label = QLabel(tr("dock_source_label", self._ui_lang))
        ctrl_grid.addWidget(self.source_label, 1, 0)
        self.provider_combo = QComboBox()
        self._configure_compact_combo(self.provider_combo, min_chars=10, popup_min_width=250)
        for key, label in get_short_provider_labels(self._ui_lang):
            self.provider_combo.addItem(label, key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        ctrl_grid.addWidget(self.provider_combo, 1, 1, 1, 2)

        self.settings_btn = QPushButton()
        self.settings_btn.setMinimumHeight(28)
        self.settings_btn.setMinimumWidth(30)
        self.settings_btn.setIcon(get_svg_icon("settings", size=14))
        self.settings_btn.setToolTip(tr("quick_settings_tip", self._ui_lang))
        self.settings_btn.clicked.connect(self._on_open_settings)
        ctrl_grid.addWidget(self.settings_btn, 1, 3)

        self.model_label = QLabel(tr("dock_model_label", self._ui_lang))
        ctrl_grid.addWidget(self.model_label, 2, 0)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._configure_compact_combo(self.model_combo, min_chars=10, popup_min_width=250)
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(
                tr("model_input_placeholder", self._ui_lang)
            )
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        ctrl_grid.addWidget(self.model_combo, 2, 1, 1, 2)

        self.refresh_models_btn = QPushButton()
        self.refresh_models_btn.setMinimumHeight(28)
        self.refresh_models_btn.setMinimumWidth(30)
        self.refresh_models_btn.setIcon(get_svg_icon("refresh", size=14))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", self._ui_lang))
        self.refresh_models_btn.clicked.connect(self._on_refresh_models)
        ctrl_grid.addWidget(self.refresh_models_btn, 2, 3)

        # Hidden account combo kept for API compatibility
        self.account_combo = QComboBox()
        self.account_combo.setVisible(False)

        self.context_pill_label = QLabel()
        self.context_pill_label.setObjectName("pillBadge")
        self.context_pill_label.setWordWrap(True)
        ctrl_grid.addWidget(self.context_pill_label, 3, 0, 1, 4)

        root.addWidget(ctrl_frame)

        # Compact 2-Mode Switcher: Create Card (index 0, default) | Ask Meaning (index 1)
        self.mode_switch_frame = QFrame()
        self.mode_switch_frame.setObjectName("dockModeSwitch")
        mode_row = QHBoxLayout(self.mode_switch_frame)
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(6)

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.mode_card_btn = QPushButton(qt_escape_amp(tr("dock_mode_card", self._ui_lang)))
        self.mode_card_btn.setObjectName("modeTabBtn")
        self.mode_card_btn.setCheckable(True)
        self.mode_card_btn.setChecked(True)
        self.mode_card_btn.setMinimumHeight(28)
        self.mode_card_btn.setIcon(get_svg_icon("bolt", p["on_primary"], 13))
        self.mode_card_btn.clicked.connect(lambda: self.set_mode("card"))
        self.mode_group.addButton(self.mode_card_btn)
        mode_row.addWidget(self.mode_card_btn, 1)

        self.mode_lookup_btn = QPushButton(qt_escape_amp(tr("dock_mode_lookup", self._ui_lang)))
        self.mode_lookup_btn.setObjectName("modeTabBtn")
        self.mode_lookup_btn.setCheckable(True)
        self.mode_lookup_btn.setChecked(False)
        self.mode_lookup_btn.setMinimumHeight(28)
        self.mode_lookup_btn.setIcon(get_svg_icon("message", p["muted_foreground"], 13))
        self.mode_lookup_btn.clicked.connect(lambda: self.set_mode("lookup"))
        self.mode_group.addButton(self.mode_lookup_btn)
        mode_row.addWidget(self.mode_lookup_btn, 1)

        root.addWidget(self.mode_switch_frame)

        self.mode_stack = QStackedWidget()
        self.mode_stack.setObjectName("dockModeStack")

        # Page 0: Card Creation Mode (default)
        self.card_mode_page = QWidget()
        self.card_mode_page.setObjectName("dockCardPage")
        card_page_layout = QVBoxLayout(self.card_mode_page)
        card_page_layout.setContentsMargins(0, 0, 0, 0)
        card_page_layout.setSpacing(6)

        # 1-Click Input & Action Row
        self.word_input = QLineEdit()
        self.word_input.setMinimumHeight(28)
        self.word_input.setPlaceholderText(tr("dock_word_ph", self._ui_lang))
        self.word_input.returnPressed.connect(
            lambda: self.generate_card_for_current_deck(auto_save=True)
        )
        card_page_layout.addWidget(self.word_input)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)

        self.gen_and_save_btn = QPushButton(qt_escape_amp(tr("dock_btn_add_save", self._ui_lang)))
        self.gen_and_save_btn.setObjectName("ctaBtn")
        self.gen_and_save_btn.setMinimumHeight(28)
        self.gen_and_save_btn.setIcon(get_svg_icon("bolt", p["on_accent"], 14))
        self.gen_and_save_btn.clicked.connect(
            lambda: self.generate_card_for_current_deck(auto_save=True)
        )
        act_row.addWidget(self.gen_and_save_btn, 1)

        self.gen_draft_btn = QPushButton(qt_escape_amp(tr("dock_btn_draft", self._ui_lang)))
        self.gen_draft_btn.setObjectName("secondaryTealBtn")
        self.gen_draft_btn.setMinimumHeight(28)
        self.gen_draft_btn.clicked.connect(
            lambda: self.generate_card_for_current_deck(auto_save=False)
        )
        act_row.addWidget(self.gen_draft_btn)

        # Alias kept for test compatibility
        self.gen_new_word_btn = self.gen_and_save_btn

        card_page_layout.addLayout(act_row)

        # Compact Scrollable Field Preview
        self.fields_scroll = QScrollArea()
        self.fields_scroll.setWidgetResizable(True)
        self.fields_scroll.setMinimumHeight(140)

        self.fields_form_host = QWidget()
        self.fields_form_layout = QFormLayout(self.fields_form_host)
        try:
            self.fields_form_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        except Exception:
            pass
        self.fields_form_layout.setContentsMargins(2, 2, 2, 2)
        self.fields_form_layout.setSpacing(4)
        self.fields_scroll.setWidget(self.fields_form_host)
        card_page_layout.addWidget(self.fields_scroll, 1)

        save_row = QHBoxLayout()
        save_row.setSpacing(6)

        self.save_card_btn = QPushButton(qt_escape_amp(tr("dock_btn_save", self._ui_lang)))
        self.save_card_btn.setObjectName("importBtn")
        self.save_card_btn.setMinimumHeight(28)
        self.save_card_btn.setIcon(get_svg_icon("check", p["on_primary"], 14))
        self.save_card_btn.clicked.connect(self.save_current_card_to_deck)
        save_row.addWidget(self.save_card_btn, 1)

        self.open_studio_btn = QPushButton(qt_escape_amp(tr("dock_btn_studio", self._ui_lang)))
        self.open_studio_btn.setMinimumHeight(28)
        self.open_studio_btn.setIcon(get_svg_icon("book_open", size=14))
        self.open_studio_btn.clicked.connect(lambda: open_studio_dialog(mw))
        save_row.addWidget(self.open_studio_btn)

        card_page_layout.addLayout(save_row)
        self.mode_stack.addWidget(self.card_mode_page)

        # Page 1: Meaning Lookup Chat Mode
        self.lookup_mode_page = QWidget()
        self.lookup_mode_page.setObjectName("dockLookupPage")
        lookup_page_layout = QVBoxLayout(self.lookup_mode_page)
        lookup_page_layout.setContentsMargins(0, 0, 0, 0)
        lookup_page_layout.setSpacing(6)

        self.chat_pane = MeaningChatPane(
            ai_client=self.ai_client,
            config_mgr=self.config_mgr,
            bg_workers=self._bg_workers,
            get_context_fn=self._get_chat_context,
            on_save_card_fn=self._on_save_card_from_chat,
            on_status_fn=self.set_banner,
            allow_draft=True,
            parent=self.lookup_mode_page,
        )
        lookup_page_layout.addWidget(self.chat_pane, 1)
        self.mode_stack.addWidget(self.lookup_mode_page)
        self.mode_stack.setCurrentIndex(0)

        # Attribute aliases for direct inspection/testability
        self.chat_history_view = self.chat_pane.chat_history_view
        self.chat_input = self.chat_pane.chat_input
        self.chat_send_btn = self.chat_pane.chat_send_btn
        self.chat_save_card_btn = self.chat_pane.chat_save_card_btn
        self.chat_clear_btn = self.chat_pane.chat_clear_btn

        root.addWidget(self.mode_stack, 1)

        self.setWidget(container)
        apply_pointing_hand_cursors(self)

    def set_banner(self, text: str, is_error: bool = False) -> None:
        self.banner_frame.setObjectName("errorBanner" if is_error else "statusBanner")
        icon_name = "alert" if is_error else "sparkles"
        p = get_palette()
        icon_color = p["destructive"] if is_error else p["primary"]
        self.banner_icon_label.setPixmap(get_svg_icon(icon_name, icon_color, 14).pixmap(14, 14))
        self.banner_label.setText(text)
        try:
            st = self.banner_frame.style()
            if st is not None:
                st.unpolish(self.banner_frame)
                st.polish(self.banner_frame)
            lbl_st = self.banner_label.style()
            if lbl_st is not None:
                lbl_st.unpolish(self.banner_label)
                lbl_st.polish(self.banner_label)
            self.banner_frame.update()
        except Exception:
            apply_pro_max_stylesheet(self)
        if is_error:
            self.banner_frame.setFocus()

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-translate dock title, labels, buttons, tooltips, placeholders, and context pill."""
        code = normalize_ui_language(lang if lang is not None else self._ui_lang)
        self._ui_lang = code
        self.setWindowTitle(tr("dock_title", code))
        self.banner_label.setText(tr("dock_ready_banner", code))
        self.deck_label.setText(tr("dock_deck_label", code))
        self.refresh_decks_btn.setToolTip(tr("dock_refresh_decks_tip", code))
        self.source_label.setText(tr("dock_source_label", code))
        self.settings_btn.setToolTip(tr("quick_settings_tip", code))
        self.model_label.setText(tr("dock_model_label", code))
        if self.model_combo.lineEdit():
            self.model_combo.lineEdit().setPlaceholderText(tr("model_input_placeholder", code))
        self.refresh_models_btn.setToolTip(tr("refresh_models_tip", code))
        self.word_input.setPlaceholderText(tr("dock_word_ph", code))
        self.gen_and_save_btn.setText(qt_escape_amp(tr("dock_btn_add_save", code)))
        self.gen_draft_btn.setText(qt_escape_amp(tr("dock_btn_draft", code)))
        self.save_card_btn.setText(qt_escape_amp(tr("dock_btn_save", code)))
        self.open_studio_btn.setText(qt_escape_amp(tr("dock_btn_studio", code)))
        self.mode_card_btn.setText(qt_escape_amp(tr("dock_mode_card", code)))
        self.mode_lookup_btn.setText(qt_escape_amp(tr("dock_mode_lookup", code)))
        self._sync_mode_button_icons()
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.retranslate_ui(code)

        cur_prov = str(self.provider_combo.currentData() or ConfigManager.get_provider())
        self.provider_combo.blockSignals(True)
        for idx, (k, label) in enumerate(get_short_provider_labels(code)):
            if idx < self.provider_combo.count():
                self.provider_combo.setItemText(idx, label)
                self.provider_combo.setItemData(idx, k)
            if k == cur_prov:
                self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.blockSignals(False)

        total_notes = int(self._current_deck_context.get("total_notes") or 0)
        self.context_pill_label.setText(
            tr(
                "dock_ctx_pill",
                code,
                nt=self._current_notetype_name,
                fields=len(self._current_fields),
                total=total_notes,
            )
        )

    def _sync_mode_button_icons(self) -> None:
        p = get_palette()
        is_lookup = self._mode == "lookup"
        self.mode_card_btn.setIcon(
            get_svg_icon("bolt", p["muted_foreground"] if is_lookup else p["on_primary"], 13)
        )
        self.mode_lookup_btn.setIcon(
            get_svg_icon("message", p["on_primary"] if is_lookup else p["muted_foreground"], 13)
        )

    def set_mode(self, mode: str) -> None:
        target = "lookup" if str(mode or "").strip().lower() == "lookup" else "card"
        self._mode = target
        if target == "lookup":
            self.mode_lookup_btn.setChecked(True)
            self.mode_stack.setCurrentIndex(1)
            if self.word_input.text().strip() and not self.chat_pane.chat_input.text().strip():
                self.chat_pane.chat_input.setText(self.word_input.text().strip())
            self.chat_pane.refresh_context_badges()
            self.chat_pane.chat_input.setFocus()
        else:
            self.mode_card_btn.setChecked(True)
            self.mode_stack.setCurrentIndex(0)
            if self.chat_pane._last_lookup_term and not self.word_input.text().strip():
                self.word_input.setText(self.chat_pane._last_lookup_term)
        self._sync_mode_button_icons()

    def _get_chat_context(self) -> Tuple[str, str, List[str], List[str], str, str, str]:
        provider = str(self.provider_combo.currentData() or ConfigManager.get_provider()).strip()
        model = self.model_combo.currentText().strip() or ConfigManager.get_model(provider)
        if is_legacy_fake_model(model):
            model = ""
        card_lang = (
            self.config_mgr.get_card_language()
            if hasattr(self.config_mgr, "get_card_language")
            else ConfigManager.get_card_language()
        )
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

    def send_lookup_message(self, query: Optional[str] = None) -> None:
        if self._mode != "lookup":
            self.set_mode("lookup")
        if query is not None:
            self.chat_pane.submit_query(query)
        else:
            self.chat_pane.send_message()

    def clear_lookup_chat(self) -> None:
        self.chat_pane.clear_chat()

    def load_chat_history(
        self,
        history: List[Dict[str, str]],
        last_term: str = "",
        last_reply: str = "",
    ) -> None:
        self.chat_pane.load_history(history, last_term=last_term, last_reply=last_reply)

    def _on_save_card_from_chat(self, term: str, context_note: str, auto_save: bool) -> None:
        extra = (
            f"Match the exact word sense and nuance explained in this lookup note:\n{context_note}"
            if context_note
            else ""
        )
        self.generate_card_for_current_deck(
            word_or_prompt=term or context_note[:80],
            auto_save=auto_save,
            extra_instructions=extra,
            switch_to_card_on_draft=not auto_save,
        )

    def sync_from_config(self) -> None:
        self._ui_lang = get_ui_language(self.config_mgr)
        self.retranslate_ui(self._ui_lang)
        provider = ConfigManager.get_provider()
        model = ConfigManager.get_model(provider)
        if is_legacy_fake_model(model):
            model = ""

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
        """0ms cached model load; triggers background live fetch when cache is empty or requested."""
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
            self.set_banner(
                tr("fetching_models_live", self._ui_lang, provider=prov_disp), is_error=False
            )

        ai_client = self.ai_client
        self_ref = weakref.ref(self)

        def _task() -> List[str]:
            return fetch_models_live_sync(provider, timeout=8, ai_client=ai_client)

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)

        def _done(models: List[str]) -> None:
            dock = self_ref()
            if dock is None or dock._is_closing:
                return
            try:
                if manual:
                    dock.refresh_models_btn.setEnabled(True)
                cur_prov = str(dock.provider_combo.currentData() or "antigravity_oauth")
                if req_seq != dock._model_fetch_seq or cur_prov != provider:
                    return

                prev_text = dock.model_combo.currentText().strip()
                if is_legacy_fake_model(prev_text):
                    prev_text = ""

                dock.model_combo.blockSignals(True)
                dock.model_combo.clear()
                if models:
                    dock.model_combo.addItems(models)
                    if prev_text and prev_text in models:
                        dock.model_combo.setCurrentText(prev_text)
                    elif prev_text and not manual:
                        dock.model_combo.setCurrentText(prev_text)
                    else:
                        dock.model_combo.setCurrentIndex(0)
                elif prev_text:
                    dock.model_combo.setCurrentText(prev_text)
                else:
                    dock.model_combo.setEditText("")
                dock.model_combo.blockSignals(False)
                dock._persist_provider_and_model()

                if manual:
                    prov_disp = get_provider_display_name(provider, dock._ui_lang, short=True)
                    dock.set_banner(
                        tr("fetched_models_ok", dock._ui_lang, count=len(models), provider=prov_disp),
                        is_error=False,
                    )
            except RuntimeError:
                pass

        def _err(err: str) -> None:
            dock = self_ref()
            if dock is None or dock._is_closing:
                return
            try:
                if manual:
                    dock.refresh_models_btn.setEnabled(True)
                if req_seq != dock._model_fetch_seq:
                    return
                if manual:
                    first_line = (err.splitlines()[0] if err else tr("err_connection_generic", dock._ui_lang)).strip()
                    dock.set_banner(
                        tr("fetch_models_err_status", dock._ui_lang, err=first_line[:110]),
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

        if mw is not None and getattr(mw, "deckBrowser", None) is not None:
            try:
                mw.deckBrowser.refresh()
            except Exception:
                pass

    def _on_provider_changed(self, _index: int) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._populate_models(
            provider, preferred_model=ConfigManager.get_model(provider), trigger_live=True
        )
        self._persist_provider_and_model()

    def _on_model_changed(self, _text: str) -> None:
        self._persist_provider_and_model()

    def _on_refresh_models(self) -> None:
        provider = str(self.provider_combo.currentData() or "antigravity_oauth")
        self._trigger_async_model_fetch(provider, manual=True)

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self)
        dlg.settings_saved.connect(self.sync_from_config)
        dlg.exec()

    def reload_decks(self) -> None:
        decks = list_available_decks()
        prev_deck = self.deck_combo.currentText().strip() or _last_selected_deck_name or "TOEIC"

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
        deck_clean = str(deck_name or "").strip()
        if not deck_clean:
            return
        for i in range(self.deck_combo.count()):
            if self.deck_combo.itemText(i) == deck_clean:
                if self.deck_combo.currentIndex() != i:
                    self.deck_combo.setCurrentIndex(i)
                self._on_deck_changed(i)
                return
        self.deck_combo.addItem(deck_clean, 1)
        self.deck_combo.setCurrentText(deck_clean)
        self._on_deck_changed(self.deck_combo.count() - 1)

    def _on_deck_changed(self, _index: int) -> None:
        global _last_selected_deck_name
        deck_name = self.deck_combo.currentText().strip() or "TOEIC"
        self._current_deck_name = deck_name
        _last_selected_deck_name = deck_name

        nt_name, field_names, ctx = resolve_deck_notetype_and_fields(deck_name)
        self._current_notetype_name = nt_name
        self._current_fields = field_names
        self._current_deck_context = ctx

        total_notes = int(ctx.get("total_notes") or 0)
        self.context_pill_label.setText(
            tr(
                "dock_ctx_pill",
                self._ui_lang,
                nt=nt_name,
                fields=len(field_names),
                total=total_notes,
            )
        )
        self._rebuild_field_editors(field_names)
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.refresh_context_badges()

    def _rebuild_field_editors(
        self, field_names: List[str], values: Optional[Dict[str, str]] = None
    ) -> None:
        while self.fields_form_layout.count() > 0:
            item = self.fields_form_layout.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.deleteLater()

        self._field_editors.clear()
        val_map = values or {}

        for f_name in field_names:
            val_str = str(val_map.get(f_name) or "")
            line = QLineEdit()
            line.setMinimumHeight(28)
            line.setText(val_str)
            lbl = QLabel(f"<span style='font-size:11px;font-weight:600;'>{html.escape(f_name)}:</span>")
            self.fields_form_layout.addRow(lbl, line)
            self._field_editors[f_name] = line

    def populate_generated_card(
        self, card: Dict[str, str], field_names: Optional[List[str]] = None
    ) -> None:
        target_fields = list(field_names or self._current_fields or list(card.keys()))
        if target_fields != self._current_fields or set(target_fields) != set(self._field_editors.keys()):
            self._current_fields = target_fields
            self._rebuild_field_editors(target_fields, card)
            return

        for f_name, widget in self._field_editors.items():
            val = card.get(f_name, "")
            if isinstance(widget, QPlainTextEdit):
                widget.setPlainText(str(val or ""))
            elif isinstance(widget, QLineEdit):
                widget.setText(str(val or ""))

    def get_edited_card_fields(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for f_name, widget in self._field_editors.items():
            if isinstance(widget, QPlainTextEdit):
                result[f_name] = widget.toPlainText().strip()
            elif isinstance(widget, QLineEdit):
                result[f_name] = widget.text().strip()
            else:
                result[f_name] = ""
        return result

    def generate_card_for_current_deck(
        self,
        word_or_prompt: Optional[str] = None,
        auto_save: bool = True,
        extra_instructions: str = "",
        switch_to_card_on_draft: bool = False,
    ) -> None:
        try:
            if self._active_worker is not None and self._active_worker.isRunning():
                return
        except RuntimeError:
            self._active_worker = None

        self._persist_provider_and_model()
        provider = ConfigManager.get_provider()
        model = self.model_combo.currentText().strip() or ConfigManager.get_model(provider)
        if is_legacy_fake_model(model):
            model = ""
        deck_name = self._current_deck_name or "TOEIC"

        nt_name, field_names, ctx = resolve_deck_notetype_and_fields(deck_name)
        self._current_notetype_name = nt_name
        self._current_fields = field_names
        self._current_deck_context = ctx

        raw_input = (
            word_or_prompt.strip()
            if word_or_prompt is not None
            else self.word_input.text().strip()
        )
        sample_notes = ctx.get("sample_notes") or []
        existing_words = ctx.get("existing_words") or []

        self.gen_and_save_btn.setEnabled(False)
        self.gen_draft_btn.setEnabled(False)
        if hasattr(self, "chat_pane") and self.chat_pane is not None:
            self.chat_pane.set_saving_busy(True)
        target_disp = model or get_provider_display_name(provider, self._ui_lang, short=True)
        self.set_banner(
            tr("dock_generating_status", self._ui_lang, target=target_disp),
            is_error=False,
        )
        self_ref = weakref.ref(self)
        card_language = (
            self.config_mgr.get_card_language()
            if hasattr(self.config_mgr, "get_card_language")
            else ConfigManager.get_card_language()
        )

        def _task() -> Dict[str, str]:
            resolved_model = model
            if not resolved_model:
                live = fetch_models_live_sync(provider, timeout=8, ai_client=self.ai_client)
                if live:
                    resolved_model = live[0]

            if raw_input and len(raw_input.split()) <= 4:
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
                seed[hw_key] = raw_input
                return self.card_gen.autofill_note_fields(
                    note_type_name=nt_name,
                    current_fields_dict=seed,
                    language=card_language,
                    provider=provider,
                    model=resolved_model,
                    overwrite_existing=False,
                    deck_name=deck_name,
                    sample_notes=sample_notes,
                    existing_words=existing_words,
                    extra_instructions=extra_instructions,
                )

            prompt = (
                raw_input
                if raw_input
                else f"Generate 1 high-value non-duplicate vocabulary card for '{deck_name}'."
            )
            cards = self.card_gen.generate_cards_batch(
                topic_or_text=prompt,
                note_type_name=nt_name,
                field_names=field_names,
                count=1,
                language=card_language,
                extra_instructions=extra_instructions,
                provider=provider,
                model=resolved_model,
                deck_name=deck_name,
                sample_notes=sample_notes,
                existing_words=existing_words,
            )
            if not cards:
                raise RuntimeError(tr("default_deck_err", self._ui_lang))
            return cards[0]

        worker = AsyncTaskWorker(_task, None)
        register_bg_worker(worker, self._bg_workers)
        self._active_worker = worker

        def _done(card: Dict[str, str]) -> None:
            dock = self_ref()
            if dock is None or dock._is_closing:
                return
            try:
                dock.gen_and_save_btn.setEnabled(True)
                dock.gen_draft_btn.setEnabled(True)
                if hasattr(dock, "chat_pane") and dock.chat_pane is not None:
                    dock.chat_pane.set_saving_busy(False)
                dock.populate_generated_card(card, field_names)
                hw = (
                    card.get("Hanzi")
                    or card.get("Target word")
                    or card.get("Word")
                    or card.get("Front")
                    or next((v for v in card.values() if str(v).strip()), "")
                )
                if auto_save:
                    dock.save_current_card_to_deck()
                else:
                    if switch_to_card_on_draft:
                        dock.set_mode("card")
                    dock.set_banner(
                        tr("dock_draft_ready", dock._ui_lang, hw=hw), is_error=False
                    )
            except RuntimeError:
                pass

        def _err(err_msg: str) -> None:
            dock = self_ref()
            if dock is None or dock._is_closing:
                return
            try:
                dock.gen_and_save_btn.setEnabled(True)
                dock.gen_draft_btn.setEnabled(True)
                if hasattr(dock, "chat_pane") and dock.chat_pane is not None:
                    dock.chat_pane.set_saving_busy(False)
                dock.set_banner(tr("dock_err_banner", dock._ui_lang, err=err_msg[:150]), is_error=True)
            except RuntimeError:
                pass

        worker.succeeded.connect(_done)
        worker.failed.connect(_err)
        worker.start()

    def save_current_card_to_deck(self) -> int:
        global _last_deck_browser_status_html
        card_fields = self.get_edited_card_fields()
        if not any(v.strip() for v in card_fields.values()):
            self.set_banner(tr("dock_no_data_err", self._ui_lang), is_error=True)
            return 0

        deck_name = self._current_deck_name or "TOEIC"
        nt_name = self._current_notetype_name or "Basic"
        tags = (self._current_deck_context.get("tags") or ["ai_generated"])[:2]

        try:
            note_id = save_card_to_anki_deck(
                deck_name=deck_name,
                note_type_name=nt_name,
                card_fields=card_fields,
                tags=tags,
            )
            hw = (
                card_fields.get("Hanzi")
                or card_fields.get("Target word")
                or card_fields.get("Word")
                or card_fields.get("Front")
                or next((v for v in card_fields.values() if v.strip()), "")
            )
            self.set_banner(
                tr("dock_saved_banner", self._ui_lang, hw=hw, deck=deck_name),
                is_error=False,
            )
            _last_deck_browser_status_html = _format_card_preview_summary_html(
                deck_name=deck_name,
                note_type_name=nt_name,
                card=card_fields,
                saved=True,
            )
            self._on_deck_changed(self.deck_combo.currentIndex())
            self.populate_generated_card(card_fields, self._current_fields)
            tooltip(tr("dock_saved_tip", self._ui_lang, hw=hw, deck=deck_name), parent=self)
            return note_id
        except Exception as exc:
            self.set_banner(tr("quick_save_err", self._ui_lang, err=exc), is_error=True)
            return 0


def get_or_create_quick_dock(parent_mw: Any = None) -> Optional[AIQuickDockWidget]:
    """Get or create the opt-in right-side `AIQuickDockWidget`."""
    global _quick_dock_instance
    target_mw = parent_mw if parent_mw is not None else mw

    if _quick_dock_instance is not None:
        return _quick_dock_instance

    try:
        dock = AIQuickDockWidget(target_mw)
        if target_mw is not None and hasattr(target_mw, "addDockWidget"):
            target_mw.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        _quick_dock_instance = dock
        return dock
    except Exception:
        return None


def toggle_quick_dock(parent_mw: Any = None) -> Optional[AIQuickDockWidget]:
    """Toggle visibility of the opt-in right-side `AIQuickDockWidget`."""
    dock = get_or_create_quick_dock(parent_mw)
    if dock is None:
        return None
    if dock.isVisible():
        dock.hide()
    else:
        dock.show()
        dock.raise_()
    return dock
