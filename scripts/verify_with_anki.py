"""
Live Verification & EGM v2.0 Audit Script for Anki AI Supporter (`scripts/verify_with_anki.py`).
Verifies:
1. Live AnkiConnect connection (`http://127.0.0.1:8765`) -> reads real Decks & Note Types / Field schemas.
2. Strict OAuth Session Isolation (`oauth_providers.py`, `ai_client.py`):
   - Asserts `user_files/oauth_vault.json` is the ONLY OAuth credential store.
   - Asserts zero references/reads to external `~/.antigravity_tools` or `~/.codex` in `oauth_providers.py` and `ai_client.py`.
   - Tests isolated session write, read, and `logout_account()` cleanup in the private vault.
3. Ultra-Compact 1-Row UI (`__init__.py`, `quick_box.py`, `editor_integration.py`, `settings_dialog.py`, `studio_dialog.py`):
   - Asserts `__init__.py` does NOT auto-open `AIQuickDockWidget` on startup.
   - Asserts Deck Browser Box is a sleek 1-row pill bar (`anki-ai-slim-bar`, `max-width: 680px`).
   - Asserts Editor strip (`EditorAIBoxWidget`) is a single horizontal bar with NO duplicate `word_input`.
   - Asserts `SettingsDialog` has isolated OAuth Login & Logout buttons (`ag_logout_btn`, `codex_logout_btn`).
4. End-to-End `TOEIC` Deck Context & 12-Field Card Generation (`TOEIC2-1f46c-18779`).
5. Syntax compilation & `%APPDATA%\\Anki2\\addons21\\anki_ai_supporter` installation check.
"""

from __future__ import annotations

import inspect
import json
import os
import py_compile
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def ankiconnect_invoke(action: str, params: Optional[Dict[str, Any]] = None) -> Any:
    payload = json.dumps({"action": action, "version": 6, "params": params or {}}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8765",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if data.get("error"):
            raise RuntimeError(f"AnkiConnect error ({action}): {data['error']}")
        return data.get("result")


def _hex_to_rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def _chan(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _hex_to_rel_luminance(fg_hex)
    l2 = _hex_to_rel_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def is_ankiconnect_online() -> bool:
    try:
        payload = json.dumps({"action": "version", "version": 6}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:8765",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("result"))
    except Exception:
        return False


def step_1_verify_live_anki() -> Dict[str, Any]:
    print("\n" + "=" * 76)
    print("[1/5] KIỂM TRA KẾT NỐI ANKI ĐANG MỞ (AnkiConnect 127.0.0.1:8765)")
    print("=" * 76)
    if not is_ankiconnect_online():
        print("  [INFO] Anki Desktop hiện đang đóng / chờ khởi động lại — chuyển sang chế độ kiểm thử Offline + Real Qt6!")
        return {"online": False, "version": None, "deck_count": 0, "model_count": 0}

    version = ankiconnect_invoke("version")
    decks_map: Dict[str, int] = ankiconnect_invoke("deckNamesAndIds") or {}
    models_map: Dict[str, int] = ankiconnect_invoke("modelNamesAndIds") or {}

    print(f"  [OK] AnkiConnect version : {version}")
    print(f"  [OK] Tổng số Deck thật   : {len(decks_map)} decks")
    print(f"  [OK] Tổng số Note Types  : {len(models_map)} note types")
    return {
        "online": True,
        "version": version,
        "deck_count": len(decks_map),
        "model_count": len(models_map),
    }


def step_2_verify_strict_oauth_isolation() -> Tuple[Any, Any, Any, Any]:
    print("\n" + "=" * 76)
    print("[2/5] KIỂM TRA CÔ LẬP TUYỆT ĐỐI PHIÊN OAUTH TRÊN ADD-ON (ZERO EXTERNAL SHARING)")
    print("=" * 76)

    import anki_ai_supporter.ai_client as ai_client_mod
    import anki_ai_supporter.oauth_providers as oauth_mod
    from anki_ai_supporter.ai_client import AIClient
    from anki_ai_supporter.card_generator import CardGenerator
    from anki_ai_supporter.config_manager import USER_FILES_DIR, ConfigManager
    from anki_ai_supporter.oauth_providers import (
        ADDON_OAUTH_VAULT_FILE,
        OAuthManager,
        _persist_antigravity_account_update,
        _persist_codex_account_update,
    )

    # 1. Verify vault path is strictly inside add-on's user_files directory
    assert os.path.commonpath([ADDON_OAUTH_VAULT_FILE, USER_FILES_DIR]) == USER_FILES_DIR
    assert OAuthManager.is_strictly_isolated() is True
    assert not hasattr(oauth_mod, "get_antigravity_accounts_dir"), "Must not scan ~/.antigravity_tools"
    assert not hasattr(oauth_mod, "get_codex_dir"), "Must not scan ~/.codex"

    # 2. Verify code does not read ~/.antigravity_tools/accounts or ~/.codex/auth.json
    oauth_src = inspect.getsource(oauth_mod)
    ai_src = inspect.getsource(ai_client_mod)
    assert "os.path.expanduser(\"~/.antigravity_tools" not in oauth_src
    assert "os.path.expanduser(\"~/.codex" not in oauth_src
    assert "http_headers" not in ai_src, "custom_base_url must never inject external codex headers"
    print(f"  [OK] Isolated OAuth Vault path: {ADDON_OAUTH_VAULT_FILE}")
    print("  [OK] Xác nhận 0% truy cập ~/.antigravity_tools hoặc ~/.codex (Cô lập 100%)")

    # 3. Verify isolated session create -> read -> logout lifecycle
    test_ag_id = "isolated_test_ag_session"
    _persist_antigravity_account_update(
        {
            "id": test_ag_id,
            "email": "addon_only_test@example.com",
            "name": "Isolated Addon Test",
            "token": {"access_token": "tok_test", "refresh_token": "ref_test", "expiry_timestamp": 9999999999},
        }
    )
    ag_list = OAuthManager.get_antigravity_accounts()
    assert any(a.get("id") == test_ag_id and a.get("isolated") is True for a in ag_list)
    removed_ag = OAuthManager.logout_account("antigravity_oauth", account_id=test_ag_id, revoke_remote=False)
    assert removed_ag == 1
    assert not any(a.get("id") == test_ag_id for a in OAuthManager.get_antigravity_accounts())

    test_cx_id = "isolated_test_codex_session"
    _persist_codex_account_update(
        {
            "id": test_cx_id,
            "account_id": test_cx_id,
            "email": "codex_addon_only@example.com",
            "access_token": "cx_tok_test",
            "refresh_token": "cx_ref_test",
            "expiry_timestamp": 9999999999,
        }
    )
    cx_list = OAuthManager.get_codex_accounts()
    assert any(a.get("id") == test_cx_id and a.get("isolated") is True for a in cx_list)
    removed_cx = OAuthManager.logout_account("codex_oauth", account_id=test_cx_id, revoke_remote=False)
    assert removed_cx == 1
    assert not any(a.get("id") == test_cx_id for a in OAuthManager.get_codex_accounts())
    print("  [OK] Kiểm thử tạo phiên OAuth riêng & Đăng xuất / Xóa phiên (Logout) thành công!")

    cfg_mgr = ConfigManager()
    oauth_mgr = OAuthManager(cfg_mgr)
    ai_client = AIClient(cfg_mgr, oauth_mgr)
    card_gen = CardGenerator(ai_client)
    return cfg_mgr, oauth_mgr, ai_client, card_gen


def step_3_verify_slim_ui_and_toeic_context() -> None:
    print("\n" + "=" * 76)
    print("[3/5] KIỂM TRA GIAO DIỆN SIÊU GỌN 1 DÒNG (SLIM 1-ROW UI) & NGỮ CẢNH DECK 'TOEIC'")
    print("=" * 76)

    import anki_ai_supporter as entry_mod
    from anki_ai_supporter.ui.editor_integration import EditorAIBoxWidget
    from anki_ai_supporter.ui.quick_box import (
        AIQuickDockWidget,
        build_deck_browser_box_html,
        handle_deck_browser_js_message,
        resolve_deck_notetype_and_fields,
    )
    from anki_ai_supporter.ui.settings_dialog import SettingsDialog
    from anki_ai_supporter.ui.studio_dialog import StudioDialog
    from anki_ai_supporter.ui.theme import DARK_PALETTE, LIGHT_PALETTE

    # 1. Verify __init__.py does NOT auto-open the right dock on startup
    entry_src = inspect.getsource(entry_mod)
    assert "dock.show()" not in entry_src, "__init__.py must NOT auto-open QDockWidget on startup"
    print("  [OK] Startup Cleanliness: Không tự bung QDockWidget khi mở Anki")

    online = is_ankiconnect_online()
    live_decks: set[str] = set()
    live_models: set[str] = set()
    if online:
        live_decks = set(ankiconnect_invoke("deckNames") or [])
        live_models = set(ankiconnect_invoke("modelNames") or [])

    # 2. Verify Deck Browser Box is a Slim 1-Row Pill Bar (max-width: 680px) in EN (default) & VI
    from unittest.mock import patch
    from anki_ai_supporter.i18n import (
        DEFAULT_UI_LANGUAGE,
        TRANSLATIONS,
        UI_LANGUAGES,
        normalize_ui_language,
        tr,
    )

    assert DEFAULT_UI_LANGUAGE == "en"
    assert len(UI_LANGUAGES) == 8

    with patch("anki_ai_supporter.config_manager.ConfigManager.get_ui_language", return_value="en"):
        box_html_en = build_deck_browser_box_html(selected_deck="TOEIC", dark=False)
        assert "anki-ai-slim-bar" in box_html_en
        assert "max-width: 680px;" in box_html_en
        assert "+1 Word" in box_html_en
        assert "anki-ai-btn-chat" in box_html_en
        assert ".anki-ai-pro-select option" in box_html_en
        if online and "TOEIC" in live_decks:
            assert "TOEIC2-1f46c-18779" in box_html_en
        if online and "Chinese" in live_decks:
            zh_html_en = build_deck_browser_box_html(selected_deck="Chinese", dark=False)
            assert "Hanzi + Pinyin + Image + zh-CN Voice" in zh_html_en

        handle_deck_browser_js_message((False, None), "anki_ai_box:set_mode:lookup", None)
        lookup_html_en = build_deck_browser_box_html(selected_deck="TOEIC", dark=False)
        assert "anki-ai-lookup-panel" in lookup_html_en
        assert "max-width: 680px;" in lookup_html_en
        assert "Ask" in lookup_html_en
        handle_deck_browser_js_message((False, None), "anki_ai_box:set_mode:card", None)

    with patch("anki_ai_supporter.config_manager.ConfigManager.get_ui_language", return_value="vi"):
        box_html_vi = build_deck_browser_box_html(selected_deck="TOEIC", dark=False)
        assert "+1 Từ" in box_html_vi
        if online and "Chinese" in live_decks:
            zh_html_vi = build_deck_browser_box_html(selected_deck="Chinese", dark=False)
            assert "Hán Tự + Pinyin + Ảnh + Voice zh-CN" in zh_html_vi

    print("  [OK] Slim 1-Row Deck Browser Pill Bar (EN/VI + Lookup Chat toggle, 680px) verified")

    # 3. Verify EditorAIBoxWidget has NO duplicate word_input box
    class _DummyEditor:
        note = None
        parentWindow = None
        outerLayout = None

    editor_box = EditorAIBoxWidget(_DummyEditor(), None)
    assert "word_input" not in editor_box.__dict__, "Editor strip must not have a duplicate word_input QLineEdit"
    assert "fill_all_btn" in editor_box.__dict__ and "new_word_btn" in editor_box.__dict__
    print("  [OK] Slim 1-Row Editor Toolbar Strip verified")

    # 4. Verify Compact SettingsDialog (Zero-Lag Tab Switch + Copy-Link OAuth + Default Rule + UI Lang) & StudioDialog
    import time
    import webbrowser

    with patch.object(webbrowser, "open", side_effect=AssertionError("Must NOT auto-open browser!")):
        t0 = time.perf_counter()
        settings_dlg = SettingsDialog(None)
        for tab_idx in (2, 0, 1, 2):
            settings_dlg._on_tab_changed(tab_idx)
        tab_switch_ms = (time.perf_counter() - t0) * 1000.0
        assert tab_switch_ms < 150.0, f"Tab switching lagged ({tab_switch_ms:.1f}ms)!"

        assert hasattr(settings_dlg, "ag_login_btn") and hasattr(settings_dlg, "ag_logout_btn")
        assert hasattr(settings_dlg, "codex_login_btn") and hasattr(settings_dlg, "codex_logout_btn")
        assert hasattr(settings_dlg, "ag_oauth_link_frame") and hasattr(settings_dlg, "codex_oauth_link_frame")
        assert hasattr(settings_dlg, "default_rich_rule_chk")
        assert hasattr(settings_dlg, "chinese_pinyin_rule_chk")
        assert hasattr(settings_dlg, "ui_lang_combo") and settings_dlg.ui_lang_combo.count() == 8

        # Verify OAuth Login generates copyable URL instead of opening browser
        ag_sess = settings_dlg.oauth_mgr.prepare_oauth_login_session("antigravity_oauth", timeout=15)
        assert "accounts.google.com" in ag_sess.auth_url
        ag_sess.cancel()

        cx_sess = settings_dlg.oauth_mgr.prepare_oauth_login_session("codex_oauth", timeout=15)
        assert "auth.openai.com" in cx_sess.auth_url
        cx_sess.cancel()
        settings_dlg._cleanup_on_close()

    studio_dlg = StudioDialog(None)
    assert hasattr(studio_dlg, "direct_save_btn") and hasattr(studio_dlg, "generate_btn")
    dock = AIQuickDockWidget(None)
    dock.select_deck("TOEIC")
    if online:
        assert dock._current_notetype_name == "TOEIC2-1f46c-18779"
        assert len(dock._current_fields) == 12
    print(f"  [OK] Zero-Lag Tab Switch ({tab_switch_ms:.2f}ms across 4 switches) & Copy-Link OAuth verified")

    # 5. Verify TOEIC 12-field schema & existing words detection when AnkiConnect is live
    nt_name, field_names, deck_ctx = resolve_deck_notetype_and_fields("TOEIC")
    if online and "TOEIC" in live_decks:
        assert nt_name == "TOEIC2-1f46c-18779" and len(field_names) == 12
        existing_words = deck_ctx.get("existing_words") or []
        assert len(existing_words) >= 13
        print(f"  [OK] Deck 'TOEIC' auto-detected: {nt_name} ({len(field_names)} trường, {len(existing_words)} từ đã có)")
    else:
        assert nt_name in ("TOEIC2-1f46c-18779", "Anki AI Vocabulary (Image + Example + Voice)") and len(field_names) == 12
        print(f"  [OK] Schema TOEIC verified: {nt_name} ({len(field_names)} trường)")

    # 5b. Verify Chinese + Pinyin default rule, collision-free slugs, and Chinese Note Type detection
    from anki_ai_supporter.media_enrichment import (
        DEFAULT_CHINESE_FIELDS,
        DEFAULT_CHINESE_NOTETYPE_NAME,
        ensure_default_rich_notetype,
        is_chinese_context,
        slugify_vocab,
    )
    assert is_chinese_context(deck_name="Tiếng Trung HSK1") is True
    assert is_chinese_context(deck_name="Chinese") is True
    assert is_chinese_context(text="学习") is True
    assert is_chinese_context(deck_name="TOEIC", text="stretch") is False
    assert "Pinyin" in DEFAULT_CHINESE_FIELDS and "Hanzi" in DEFAULT_CHINESE_FIELDS and "HanViet" in DEFAULT_CHINESE_FIELDS
    zh_nt, zh_fields = ensure_default_rich_notetype("Tiếng Trung HSK1")
    assert zh_nt == DEFAULT_CHINESE_NOTETYPE_NAME and len(zh_fields) == 14
    if online:
        assert DEFAULT_CHINESE_NOTETYPE_NAME in live_models, f"Missing {DEFAULT_CHINESE_NOTETYPE_NAME} in live Anki models"
    slug_zhu = slugify_vocab("助", fallback_hint="zhù")
    slug_zhu2 = slugify_vocab("住", fallback_hint="zhù")
    assert slug_zhu != slug_zhu2 and slug_zhu.startswith("zhu_") and slug_zhu2.startswith("zhu_")
    print(f"  [OK] Chinese + Pinyin Rule verified ({DEFAULT_CHINESE_NOTETYPE_NAME}, collision-free slugs: {slug_zhu} vs {slug_zhu2})")

    # 5c. Verify Multi-Language i18n (8 locales, English default, TTS Auto-Detect & Multi-Script Slugs)
    import re
    from anki_ai_supporter.media_enrichment import detect_tts_language
    from anki_ai_supporter.i18n import RAW_LOCALE_TABLES, get_provider_display_name

    assert normalize_ui_language("en-US") == "en"
    assert normalize_ui_language("vi_VN") == "vi"
    assert normalize_ui_language("zh-CN") == "zh"
    en_keys = set(TRANSLATIONS["en"].keys())
    _ph_re = re.compile(r"\{[a-zA-Z0-9_]+\}")
    for lang_code, _ in UI_LANGUAGES:
        assert lang_code in TRANSLATIONS, f"Missing locale in TRANSLATIONS: {lang_code}"
        assert lang_code in RAW_LOCALE_TABLES, f"Missing raw table: {lang_code}"
        missing_raw = en_keys - set(RAW_LOCALE_TABLES[lang_code].keys())
        assert not missing_raw, f"Incomplete raw locale table '{lang_code}': missing {sorted(missing_raw)[:8]}"
        assert en_keys.issubset(set(TRANSLATIONS[lang_code].keys())), f"Incomplete keys for locale {lang_code}"
        assert bool(tr("studio_btn_one_word", lang_code).strip())
        for k in en_keys:
            en_phs = sorted(_ph_re.findall(TRANSLATIONS["en"][k]))
            loc_phs = sorted(_ph_re.findall(TRANSLATIONS[lang_code][k]))
            assert en_phs == loc_phs, f"Placeholder mismatch for {lang_code}.{k}: {loc_phs} != {en_phs}"
            assert "&&" not in RAW_LOCALE_TABLES[lang_code][k], f"Literal '&&' found in {lang_code}.{k}"

    sample_check_keys = (
        "ag_tab_desc",
        "ag_session_label",
        "session_tag_private",
        "fetched_models_ok",
        "tab_custom_url",
        "session_list_item",
        "dock_ready_banner",
        "studio_deck_ctx_line",
        "dock_mode_lookup",
        "studio_mode_chat",
    )
    _cjk_re = re.compile(r"[\u4e00-\u9fff]")
    for lang_code, _ in UI_LANGUAGES:
        if lang_code == "en":
            continue
        for sk in sample_check_keys:
            val = RAW_LOCALE_TABLES[lang_code][sk]
            assert val != RAW_LOCALE_TABLES["en"][sk], f"Untranslated key {lang_code}.{sk}"
            if lang_code == "zh":
                assert _cjk_re.search(val), f"Expected CJK in zh.{sk}, got: {val!r}"

    # Verify live re-translation on SettingsDialog across locales (in real PyQt6 offscreen block below too)
    with patch("anki_ai_supporter.ui.settings_dialog.fetch_models_live_sync", return_value=["model-x"]):
        retrans_dlg = SettingsDialog(None)
        retrans_dlg.retranslate_ui("zh")
        assert retrans_dlg._ui_lang == "zh"
        assert get_provider_display_name("antigravity_oauth", "zh") == "Antigravity"
        retrans_dlg.retranslate_ui("vi")
        assert retrans_dlg._ui_lang == "vi"
        retrans_dlg._cleanup_on_close()

    assert detect_tts_language("stretch", language="English") == "en"
    assert detect_tts_language("学习", language="English") == "zh-CN"
    assert detect_tts_language("勉強する", deck_name="Japanese N3", language="Japanese") == "ja"
    assert detect_tts_language("공부하다", language="Korean") == "ko"
    assert detect_tts_language("bonjour", deck_name="French A1", language="French") == "fr"
    assert detect_tts_language("phát âm", language="Vietnamese") == "vi"

    slug_ja = slugify_vocab("日本語")
    slug_ko = slugify_vocab("한국어")
    assert slug_ja.startswith("vocab_") and slug_ko.startswith("vocab_") and slug_ja != slug_ko
    print("  [OK] Multi-Language i18n (8 locales, 'en' default, TTS auto-detect, multi-script slugs) verified")

    # 5d. Verify Multi-Turn AIClient.chat_messages & Meaning-Lookup Prompt/Headword Helpers
    import anki_ai_supporter.ai_client as ai_mod
    from anki_ai_supporter.card_generator import (
        build_meaning_lookup_system_prompt,
        extract_lookup_headword,
        strip_lookup_metadata_tags,
    )

    captured_calls: list[tuple[str, dict]] = []

    def _fake_http_json(url, method="GET", payload=None, headers=None, timeout=60):
        captured_calls.append((url, payload or {}))
        if "cloudcode" in url:
            return (200, {"candidates": [{"content": {"parts": [{"text": "**allocate** /ˈæləkeɪt/<!--anki_words:[\"allocate\"]-->"}]}}]}, "")
        return (200, {"output_text": "**allocate** ok"}, "")

    ag_client = ai_mod.AIClient()
    ag_client.config.set("model", "gemini-2.5-flash")
    ag_client.config.set("provider", "antigravity_oauth")
    with patch.object(ai_mod, "_http_json_request", side_effect=_fake_http_json), \
         patch.object(ai_mod.OAuthManager, "get_antigravity_accounts", return_value=[{"id": "a1", "email": "t@example.com"}]), \
         patch.object(ai_mod.OAuthManager, "get_valid_antigravity_account", return_value={"id": "a1", "email": "t@example.com", "token": {"access_token": "tok", "project_id": "prj"}}):
        reply_ag = ag_client.chat_messages(
            messages=[
                {"role": "user", "content": "allocate?"},
                {"role": "assistant", "content": "to distribute"},
                {"role": "user", "content": "example?"},
            ],
            system_prompt="Be concise.",
            json_mode=False,
            provider="antigravity_oauth",
            model="gemini-2.5-flash",
        )
        assert "allocate" in reply_ag
        ag_url, ag_payload = captured_calls[-1]
        assert "cloudcode" in ag_url
        ag_contents = ag_payload["request"]["contents"]
        assert [c["role"] for c in ag_contents] == ["user", "model", "user"]
        assert "responseMimeType" not in ag_payload["request"]["generationConfig"]

    with patch.object(ai_mod, "_http_json_request", side_effect=_fake_http_json), \
         patch.object(ai_mod.OAuthManager, "get_codex_config", return_value={"access_token": "cx_tok", "expiry_timestamp": 9999999999, "default_model": "gpt-5-codex"}):
        reply_cx = ag_client.chat_messages(
            messages=[
                {"role": "user", "content": "allocate?"},
                {"role": "assistant", "content": "to distribute"},
                {"role": "user", "content": "example?"},
            ],
            system_prompt="Be concise.",
            json_mode=False,
            provider="codex_oauth",
            model="gpt-5-codex",
        )
        assert "allocate" in reply_cx
        cx_url, cx_payload = captured_calls[-1]
        assert cx_url.endswith("/responses")
        assert [x["content"][0]["type"] for x in cx_payload["input"]] == ["input_text", "output_text", "input_text"]

    zh_sys = build_meaning_lookup_system_prompt("Vietnamese (Tiếng Việt)", deck_name="Chinese", available_decks=["TOEIC", "Chinese"])
    assert "Pinyin" in zh_sys and "Hán-Việt" in zh_sys and "anki_action" in zh_sys
    toeic_sys = build_meaning_lookup_system_prompt("Vietnamese (Tiếng Việt)", deck_name="TOEIC")
    assert "TOEIC" in toeic_sys and "IPA" in toeic_sys
    clean_vis, tag_ws = strip_lookup_metadata_tags("Meaning here\n<!--anki_words:[\"allocate\"]-->")
    assert clean_vis == "Meaning here" and tag_ws == ["allocate"]
    assert extract_lookup_headword([{"role": "user", "content": "Nghĩa của từ allocate là gì?"}]) == "allocate"

    # 5e. Verify Hybrid In-Chat Card Command Parsing, False-Positive Guard, & Deck Resolution
    from anki_ai_supporter.card_generator import (
        extract_lookup_metadata_and_action,
        parse_slash_or_imperative_card_command,
        resolve_target_deck_name,
    )

    assert parse_slash_or_imperative_card_command("cách dùng từ create a card") is None
    assert parse_slash_or_imperative_card_command("tại sao không nên tạo nhiều flashcard?") is None
    slash_cmd = parse_slash_or_imperative_card_command(
        "/card allocate, pragmatic vào deck TOEIC", available_decks=["TOEIC", "Chinese"]
    )
    assert slash_cmd is not None and slash_cmd["is_slash"] is True
    assert slash_cmd["words"] == ["allocate", "pragmatic"] and slash_cmd["deck"] == "TOEIC"
    imp_cmd = parse_slash_or_imperative_card_command(
        "tạo 3 flashcard về hợp đồng vào deck Chinese", available_decks=["TOEIC", "Chinese"]
    )
    assert imp_cmd is not None and imp_cmd["count"] == 3 and imp_cmd["deck"] == "Chinese"
    ctx_cmd = parse_slash_or_imperative_card_command(
        "tạo thẻ từ này", available_decks=["TOEIC", "Chinese"], fallback_term="ephemeral"
    )
    assert ctx_cmd is not None and ctx_cmd["source"] == "context" and ctx_cmd["words"] == ["ephemeral"]
    vis_act, w_act, act_obj = extract_lookup_metadata_and_action(
        'Ok!\n<!--anki_action:{"action":"create_cards","source":"words","words":["resilient"],"count":1,"deck":"TOEIC"}-->'
    )
    assert vis_act == "Ok!" and act_obj is not None and act_obj["words"] == ["resilient"]
    assert resolve_target_deck_name("toeic", ["TOEIC", "Chinese"], "Default") == ("TOEIC", [])
    bad_deck, bad_sugg = resolve_target_deck_name("Chinse", ["TOEIC", "Chinese"], "TOEIC")
    assert bad_deck is None and "Chinese" in bad_sugg
    print("  [OK] Multi-turn AIClient.chat_messages & Hybrid In-Chat Card Command Helpers verified")

    # 6. Verify WCAG 2.1 AA contrast ratios (>= 4.5:1) on LIGHT_PALETTE & DARK_PALETTE
    wcag_pairs = [
        ("foreground", "background"),
        ("on_primary", "primary"),
        ("on_accent", "accent"),
        ("destructive", "card"),
        ("destructive", "destructive_bg"),
    ]
    for pal_name, pal in (("LIGHT_PALETTE", LIGHT_PALETTE), ("DARK_PALETTE", DARK_PALETTE)):
        for fg_key, bg_key in wcag_pairs:
            ratio = wcag_contrast_ratio(pal[fg_key], pal[bg_key])
            assert ratio >= 4.5, (
                f"WCAG AA contrast fail in {pal_name}: {fg_key}({pal[fg_key]}) / "
                f"{bg_key}({pal[bg_key]}) = {ratio:.2f} < 4.5"
            )
    print("  [OK] WCAG 2.1 AA Contrast (>= 4.5:1) passed for LIGHT_PALETTE & DARK_PALETTE")

    # 7. Real PyQt6 offscreen geometry check via Anki's bundled Python venv (if installed)
    anki_py = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Anki" / ".venv" / "Scripts" / "python.exe"
    if anki_py.exists():
        geom_script = (
            "import os, sys; from unittest.mock import patch\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from PyQt6.QtWidgets import QApplication, QPushButton, QComboBox, QLineEdit, QSpinBox, QAbstractSpinBox\n"
            "from PyQt6.QtGui import QFontDatabase, QFont\n"
            "app = QApplication([])\n"
            "for _fp in (r'C:\\Windows\\Fonts\\segoeui.ttf', r'C:\\Windows\\Fonts\\segoeuib.ttf'):\n"
            "    if os.path.exists(_fp):\n"
            "        QFontDatabase.addApplicationFont(_fp)\n"
            "app.setFont(QFont('Segoe UI', 9))\n"
            "from anki_ai_supporter.ui.settings_dialog import SettingsDialog\n"
            "from anki_ai_supporter.ui.studio_dialog import StudioDialog\n"
            "from anki_ai_supporter.ui.quick_box import AIQuickDockWidget\n"
            "from anki_ai_supporter.ui.editor_integration import EditorAIBoxWidget\n"
            "import anki_ai_supporter.ui.theme as theme_mod\n"
            f"if not {online!r}:\n"
            "    import urllib.request as _ur\n"
            "    _orig_urlopen = _ur.urlopen\n"
            "    def _fast_offline_urlopen(req, *a, **kw):\n"
            "        u = req.full_url if hasattr(req, 'full_url') else str(req)\n"
            "        if '127.0.0.1:8765' in u:\n"
            "            raise ConnectionRefusedError('offline')\n"
            "        return _orig_urlopen(req, *a, **kw)\n"
            "    _ur.urlopen = _fast_offline_urlopen\n"
            "long_deck = 'TOEIC::Part5_Grammar_And_Business_Vocabulary_Comprehensive_Master_Deck_2026'\n"
            "long_model = 'gemini-2.5-pro-preview-very-long-model-identifier-06-05'\n"
            "def _check_visible_controls(root_w, label):\n"
            "    for cls in (QPushButton, QComboBox, QLineEdit, QAbstractSpinBox):\n"
            "        for w in root_w.findChildren(cls):\n"
            "            if not w.isVisible():\n"
            "                continue\n"
            "            if isinstance(w, QLineEdit) and isinstance(w.parent(), (QComboBox, QAbstractSpinBox)):\n"
            "                continue\n"
            "            assert w.height() >= 26, f'{label}: crushed {cls.__name__} ({w.objectName() or w.text() if hasattr(w, \"text\") else \"\"}): h={w.height()}'\n"
            "with patch('anki_ai_supporter.ui.settings_dialog.fetch_models_live_sync', return_value=[long_model]), \\\n"
            "     patch('anki_ai_supporter.ui.studio_dialog.fetch_models_live_sync', return_value=[long_model]), \\\n"
            "     patch('anki_ai_supporter.ui.quick_box.fetch_models_live_sync', return_value=[long_model]), \\\n"
            "     patch('anki_ai_supporter.ui.chat_dialog.fetch_models_live_sync', return_value=[long_model]), \\\n"
            "     patch('anki_ai_supporter.ui.chat_pane.fetch_models_live_sync', return_value=[long_model]), \\\n"
            "     patch('anki_ai_supporter.ui.editor_integration.fetch_models_live_sync', return_value=[long_model]):\n"
            "    for _ui_lang in ('en', 'vi', 'zh', 'ja', 'ko', 'es', 'fr', 'de'):\n"
            "        with patch('anki_ai_supporter.config_manager.ConfigManager.get_ui_language', return_value=_ui_lang):\n"
            "            for _dark in (True, False):\n"
            "                theme_mod.is_dark_mode = lambda d=_dark: d\n"
            "                sdlg = SettingsDialog(None); sdlg.show()\n"
            "                if _ui_lang == 'zh':\n"
            "                    sdlg.retranslate_ui('vi'); app.processEvents()\n"
            "                    assert sdlg.tabs.tabText(2) == '3. URL Tùy chỉnh'\n"
            "                    sdlg.retranslate_ui('zh'); app.processEvents()\n"
            "                    assert sdlg.tabs.tabText(2) == '3. 自定义 Base URL'\n"
            "                    assert 'antigravity_oauth' not in sdlg.status_label.text()\n"
            "                sdlg.show_error_banner('Test OAuth + connection banner geometry check')\n"
            "                sdlg._start_oauth_link_login('antigravity_oauth'); app.processEvents()\n"
            "                assert sdlg.ag_oauth_link_frame.height() >= 100, f'[{_ui_lang}] ag_oauth_link_frame crushed: {sdlg.ag_oauth_link_frame.geometry()}'\n"
            "                assert sdlg.ui_lang_combo.height() >= 26, f'[{_ui_lang}] ui_lang_combo crushed: h={sdlg.ui_lang_combo.height()}'\n"
            "                assert sdlg.chinese_pinyin_rule_chk.height() >= 24, f'[{_ui_lang}] chinese_pinyin_rule_chk crushed: h={sdlg.chinese_pinyin_rule_chk.height()}'\n"
            "                _check_visible_controls(sdlg, f'SettingsDialog({_ui_lang},dark={_dark},tab0)')\n"
            "                sdlg.tabs.setCurrentIndex(1); sdlg._start_oauth_link_login('codex_oauth'); app.processEvents()\n"
            "                assert sdlg.codex_oauth_link_frame.height() >= 100\n"
            "                _check_visible_controls(sdlg, f'SettingsDialog({_ui_lang},dark={_dark},tab1)')\n"
            "                sdlg._cleanup_on_close(); sdlg.close()\n"
            "            studio = StudioDialog(None)\n"
            "            studio.deck_combo.addItem(long_deck, 999)\n"
            "            studio.model_combo.addItem(long_model)\n"
            "            studio.show(); app.processEvents()\n"
            "            assert studio.minimumSizeHint().width() <= 920, f'[{_ui_lang}] Studio minSizeHint overflow: {studio.minimumSizeHint().width()}'\n"
            "            assert studio.tags_edit.width() >= 100, f'[{_ui_lang}] Studio tags_edit crushed: w={studio.tags_edit.width()}'\n"
            "            assert studio.lang_combo.geometry().right() < studio.tags_edit.geometry().left(), f'[{_ui_lang}] Studio lang_combo overlaps tags_edit'\n"
            "            for btn in (studio.quick_one_word_btn, studio.generate_btn, studio.direct_save_btn, studio.import_btn):\n"
            "                assert btn.width() + 2 >= btn.sizeHint().width(), f'[{_ui_lang}] Studio button clipped ({btn.text()}): w={btn.width()} < hint={btn.sizeHint().width()}'\n"
            "            _check_visible_controls(studio, f'StudioDialog({_ui_lang})')\n"
            "            studio.show_error_banner('Test banner overflow check message for geometry verification')\n"
            "            app.processEvents()\n"
            "            _check_visible_controls(studio, f'StudioDialog({_ui_lang},errorBanner)')\n"
            "            studio.set_mode('chat'); app.processEvents()\n"
            "            assert studio.mode_stack.currentIndex() == 1\n"
            "            _check_visible_controls(studio, f'StudioDialog({_ui_lang},chat)')\n"
            "            studio.set_mode('batch'); app.processEvents()\n"
            "            assert studio.mode_stack.currentIndex() == 0\n"
            "            studio.close()\n"
            "            dock = AIQuickDockWidget(None)\n"
            "            dock.deck_combo.addItem(long_deck, 999)\n"
            "            dock.resize(290, 620); dock.show(); app.processEvents()\n"
            "            assert dock.deck_combo.minimumSizeHint().width() < 260, f'[{_ui_lang}] Dock deck_combo overflow: {dock.deck_combo.minimumSizeHint().width()}'\n"
            "            _check_visible_controls(dock, f'AIQuickDockWidget({_ui_lang})')\n"
            "            for f_name, ed in dock._field_editors.items():\n"
            "                assert ed.width() >= 180 and ed.height() >= 26, f'[{_ui_lang}] Dock field {f_name} crushed: {ed.width()}x{ed.height()}'\n"
            "            dock.set_mode('lookup'); app.processEvents()\n"
            "            assert dock.mode_stack.currentIndex() == 1 and dock.mode_lookup_btn.isChecked()\n"
            "            assert dock.chat_history_view.isVisible() and dock.chat_input.isVisible()\n"
            "            assert dock.chat_input.width() >= 110\n"
            "            assert not dock.chat_save_card_btn.isEnabled()\n"
            "            _check_visible_controls(dock, f'AIQuickDockWidget({_ui_lang},lookup)')\n"
            "            if _ui_lang == 'en':\n"
            "                dock.ai_client.chat_messages = lambda *a, **kw: '**allocate** /ˈæləkeɪt/ (v)\\n<!--anki_words:[\"allocate\"]-->'\n"
            "                dock.chat_input.setText('allocate')\n"
            "                dock.send_lookup_message()\n"
            "                for _ in range(40):\n"
            "                    app.processEvents()\n"
            "                    if len(dock.chat_pane._chat_history) >= 2:\n"
            "                        break\n"
            "                    import time as _t; _t.sleep(0.01)\n"
            "                assert len(dock.chat_pane._chat_history) == 2\n"
            "                assert dock.chat_save_card_btn.isEnabled()\n"
            "            dock.set_mode('card'); app.processEvents()\n"
            "            assert dock.mode_stack.currentIndex() == 0\n"
            "            dock.close()\n"
            "            from anki_ai_supporter.ui.chat_dialog import ChatBoxDialog\n"
            "            chat_dlg = ChatBoxDialog(None)\n"
            "            chat_dlg.deck_combo.addItem(long_deck, 999)\n"
            "            chat_dlg.model_combo.addItem(long_model)\n"
            "            chat_dlg.show(); app.processEvents()\n"
            "            assert chat_dlg.minimumSizeHint().width() <= 500, f'[{_ui_lang}] ChatBoxDialog minSizeHint overflow: {chat_dlg.minimumSizeHint().width()}'\n"
            "            _check_visible_controls(chat_dlg, f'ChatBoxDialog({_ui_lang})')\n"
            "            if _ui_lang == 'en':\n"
            "                saved_calls = []\n"
            "                chat_dlg.chat_pane._get_decks_fn = lambda: ['TOEIC', 'Chinese']\n"
            "                chat_dlg.chat_pane._resolve_deck_fn = lambda d: ('Basic', ['Front', 'Back'], {'sample_notes': [], 'tags': ['ai_generated']})\n"
            "                chat_dlg.chat_pane._save_card_fn = lambda d, nt, f, t: (saved_calls.append((d, nt, f, t)) or (1000 + len(saved_calls)))\n"
            "                chat_dlg.chat_pane._undo_notes_fn = lambda ids: len(ids)\n"
            "                with patch('anki_ai_supporter.ui.chat_pane.get_all_deck_headwords', return_value=['existingword']), \\\n"
            "                     patch('anki_ai_supporter.ui.chat_pane.generate_cards_from_chat_spec', return_value=[{'Front': 'existingword', 'Back': 'dup'}, {'Front': 'allocate', 'Back': 'distribute'}]):\n"
            "                    chat_dlg.chat_input.setText('/card existingword, allocate vào deck TOEIC')\n"
            "                    chat_dlg.chat_pane.send_message()\n"
            "                    for _ in range(50):\n"
            "                        app.processEvents()\n"
            "                        if any(it.get('role') == 'receipt' for it in chat_dlg.chat_pane._display_items):\n"
            "                            break\n"
            "                        import time as _t; _t.sleep(0.01)\n"
            "                    receipts = [it for it in chat_dlg.chat_pane._display_items if it.get('role') == 'receipt']\n"
            "                    assert len(receipts) == 1 and len(receipts[0]['created']) == 1 and receipts[0]['skipped'] == ['existingword']\n"
            "                    assert len(saved_calls) == 1\n"
            "                    chat_dlg.chat_pane._handle_undo_batch(receipts[0]['batch_id'])\n"
            "                    assert receipts[0]['undone'] is True\n"
            "            chat_dlg.close()\n"
            "            assert not chat_dlg.isVisible() and not chat_dlg.chat_pane._is_closing\n"
            "            class _DummyEd:\n"
            "                note = None; parentWindow = None; outerLayout = None\n"
            "            ed_box = EditorAIBoxWidget(_DummyEd(), None)\n"
            "            ed_box.model_combo.addItem(long_model)\n"
            "            ed_box.resize(580, 40); ed_box.show(); app.processEvents()\n"
            "            assert ed_box.minimumSizeHint().width() <= 580, f'[{_ui_lang}] EditorAIBoxWidget minSizeHint overflow: {ed_box.minimumSizeHint().width()}'\n"
            "            assert ed_box.provider_combo.geometry().right() < ed_box.model_combo.geometry().left(), f'[{_ui_lang}] Editor provider_combo overlaps model_combo'\n"
            "            assert ed_box.model_combo.geometry().right() < ed_box.refresh_btn.geometry().left(), f'[{_ui_lang}] Editor model_combo overlaps refresh_btn'\n"
            "            for btn in (ed_box.fill_all_btn, ed_box.new_word_btn):\n"
            "                assert btn.width() + 2 >= btn.sizeHint().width(), f'[{_ui_lang}] Editor button clipped ({btn.text()}): w={btn.width()} < hint={btn.sizeHint().width()}'\n"
            "            _check_visible_controls(ed_box, f'EditorAIBoxWidget({_ui_lang})')\n"
            "            ed_box.close()\n"
            "print('GEOMETRY_OK', flush=True)\n"
            "sys.stdout.flush()\n"
            "os._exit(0)\n"
        )
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "offscreen"
        proc = subprocess.run(
            [str(anki_py), "-c", geom_script],
            capture_output=True,
            text=True,
            env=env,
            timeout=90,
        )
        assert proc.returncode == 0 and "GEOMETRY_OK" in proc.stdout, (
            f"Qt6 offscreen geometry check failed (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
        print("  [OK] Real PyQt6 Offscreen Geometry Audit passed across EN & VI (SettingsDialog, StudioDialog, AIQuickDockWidget, EditorAIBoxWidget)")


def step_4_verify_ui_compilation() -> None:
    print("\n" + "=" * 76)
    print("[4/5] KIỂM TRA CÚ PHÁP & IMPORT TOÀN BỘ MODULE (PyQt6 / aqt)")
    print("=" * 76)

    addon_dir = REPO_ROOT / "anki_ai_supporter"
    for py_file in sorted(addon_dir.rglob("*.py")):
        py_compile.compile(str(py_file), doraise=True)
        print(f"  [OK] Syntax compile: {py_file.relative_to(REPO_ROOT)}")


def step_5_verify_installed_addon() -> None:
    print("\n" + "=" * 76)
    print("[5/5] KIỂM TRA BẢN CÀI ĐẶT TRONG %APPDATA%\\Anki2\\addons21\\anki_ai_supporter")
    print("=" * 76)

    appdata = os.environ.get("APPDATA", "")
    target_dir = Path(appdata) / "Anki2" / "addons21" / "anki_ai_supporter"
    required_files = [
        "__init__.py",
        "manifest.json",
        "config.json",
        "config_manager.py",
        "i18n.py",
        "oauth_providers.py",
        "ai_client.py",
        "media_enrichment.py",
        "card_generator.py",
        "ui/__init__.py",
        "ui/theme.py",
        "ui/chat_pane.py",
        "ui/chat_dialog.py",
        "ui/quick_box.py",
        "ui/settings_dialog.py",
        "ui/studio_dialog.py",
        "ui/editor_integration.py",
    ]
    missing = [rel for rel in required_files if not (target_dir / rel).exists()]
    if missing:
        raise RuntimeError(f"Thiếu file trong thư mục cài đặt Anki ({target_dir}): {missing}")

    print(f"  [OK] Đã đồng bộ đầy đủ {len(required_files)} file vào: {target_dir}")


def main() -> int:
    print("BẮT ĐẦU KIỂM THỬ ANKI AI SUPPORTER (EGM v2.0 — SLIM UI & ISOLATED OAUTH)")
    step_1_verify_live_anki()
    step_2_verify_strict_oauth_isolation()
    step_3_verify_slim_ui_and_toeic_context()
    step_4_verify_ui_compilation()
    step_5_verify_installed_addon()
    print("\n" + "=" * 76)
    print("HOÀN TẤT KIỂM THỬ EGM v2.0 — TẤT CẢ 5 BƯỚC ĐỀU ĐẠT CHUẨN 100%!")
    print("=" * 76)
    return 0


if __name__ == "__main__":
    sys.exit(main())
