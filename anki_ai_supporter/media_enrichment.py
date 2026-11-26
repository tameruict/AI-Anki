# -*- coding: utf-8 -*-
"""
Rich Media Enrichment & Default Vocabulary Note-Type Engine for Anki AI Supporter.
100% Python Standard Library (zero external pip dependencies).

Provides:
  - DEFAULT_RICH_NOTETYPE_NAME / DEFAULT_RICH_FIELDS
  - slugify_vocab(text)
  - build_masked_suggestion(word)
  - store_anki_media_bytes(filename, data)
  - fetch_pronunciation_mp3(text, prefer_dictionary=True, timeout=8)
  - generate_fallback_vocab_svg(word, explanation="")
  - fetch_illustration_image_bytes(word, image_query="", explanation="", timeout=8)
  - enrich_card_with_media(card, field_names, deck_name="TOEIC", image_query="", rules=None)
  - ensure_default_rich_notetype(deck_name="")
  - apply_default_rules_to_new_deck(deck_name)
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import textwrap
import unicodedata
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .config_manager import ConfigManager

TOEIC_NOTETYPE_NAME = "TOEIC2-1f46c-18779"
DEFAULT_RICH_NOTETYPE_NAME = "Anki AI Vocabulary (Image + Example + Voice)"
DEFAULT_RICH_FIELDS: List[str] = [
    "Target word",
    "Word type",
    "Transcription",
    "Explanation",
    "Vietnamese",
    "Suggestion",
    "Example",
    "Translation",
    "Image",
    "Pronouncing",
    "Sound_a",
    "Sound_b",
]

DEFAULT_CHINESE_NOTETYPE_NAME = "Anki AI Chinese (Hanzi + Pinyin + Image + Voice)"
DEFAULT_CHINESE_FIELDS: List[str] = [
    "Hanzi",
    "Pinyin",
    "HanViet",
    "Word type",
    "Vietnamese",
    "Explanation",
    "Suggestion",
    "Example",
    "Example Pinyin",
    "Translation",
    "Image",
    "Pronouncing",
    "Sound_a",
    "Sound_b",
]

_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_CHINESE_KEYWORDS = (
    "chinese",
    "mandarin",
    "tiếng trung",
    "tieng trung",
    "trung quốc",
    "trung quoc",
    "trung văn",
    "trung van",
    "hán ngữ",
    "han ngu",
    "hán tự",
    "han tu",
    "hanzi",
    "pinyin",
    "hsk",
    "tocfl",
    "zh-cn",
    "zh_cn",
    "中文",
    "汉语",
    "漢語",
    "汉字",
    "漢字",
    "普通话",
)

_WIKIMEDIA_USER_AGENT = "AnkiAISupporter/2.1 (Educational Flashcard Addon; Python-urllib)"
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_BANNED_IMAGE_SUBSTRINGS = (
    "logo",
    "icon",
    "flag",
    "map",
    "coat_of_arms",
    "signature",
    "text",
    "page",
    "scan",
    "diagram_blank",
)

RICH_CARD_CSS = """
.card {
  font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
  font-size: 16px;
  line-height: 1.55;
  color: #1e293b;
  background-color: #f8fafc;
  margin: 0;
  padding: 18px 12px;
  text-align: center;
}
.nightMode.card, .night_mode .card {
  color: #f1f5f9;
  background-color: #0f172a;
}
.ai-vocab-shell {
  max-width: 620px;
  margin: 0 auto;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 22px 24px;
  box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06);
}
.nightMode .ai-vocab-shell, .night_mode .ai-vocab-shell {
  background: #1e293b;
  border-color: #334155;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
}
.pos-badge {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
  font-weight: 600;
  font-size: 13px;
  margin-bottom: 8px;
}
.nightMode .pos-badge, .night_mode .pos-badge {
  background: #0c4a6e;
  color: #7dd3fc;
}
.hint-mask {
  font-family: "Consolas", "JetBrains Mono", monospace;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: 2px;
  color: #0f766e;
  margin: 8px 0 12px;
}
.nightMode .hint-mask, .night_mode .hint-mask {
  color: #2dd4bf;
}
.definition-en {
  font-size: 16px;
  color: #334155;
  margin: 10px 0;
}
.nightMode .definition-en, .night_mode .definition-en {
  color: #cbd5e1;
}
.card-image {
  margin: 14px auto;
}
.card-image img, .card-image svg {
  max-width: 100%;
  max-height: 230px;
  border-radius: 12px;
  object-fit: cover;
  box-shadow: 0 3px 12px rgba(15, 23, 42, 0.12);
}
.type-box {
  margin-top: 12px;
}
input#typeans {
  font-size: 18px;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid #94a3b8;
  text-align: center;
}
.headword-row {
  margin-top: 4px;
}
.headword {
  font-size: 28px;
  font-weight: 800;
  color: #0f172a;
}
.nightMode .headword, .night_mode .headword {
  color: #f8fafc;
}
.ipa {
  font-size: 16px;
  color: #64748b;
  margin-top: 2px;
}
.nightMode .ipa, .night_mode .ipa {
  color: #94a3b8;
}
.meaning-vi {
  font-size: 19px;
  font-weight: 700;
  color: #0d9488;
  margin: 12px 0;
}
.nightMode .meaning-vi, .night_mode .meaning-vi {
  color: #5eead4;
}
.examples-box {
  text-align: left;
  margin-top: 14px;
  padding: 12px 16px;
  border-radius: 12px;
  background: #f1f5f9;
  border-left: 4px solid #0d9488;
}
.nightMode .examples-box, .night_mode .examples-box {
  background: #0f172a;
  border-left-color: #2dd4bf;
}
.examples-en {
  font-size: 15px;
  font-weight: 500;
  margin-bottom: 6px;
}
.examples-tr {
  font-size: 14px;
  color: #64748b;
}
.nightMode .examples-tr, .night_mode .examples-tr {
  color: #94a3b8;
}
.audio-row {
  margin-top: 10px;
  display: flex;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  font-size: 13px;
  color: #64748b;
}
.ex-pinyin {
  display: inline-block;
  font-size: 13.5px;
  color: #0f766e;
  font-weight: 500;
  margin-bottom: 4px;
}
.nightMode .ex-pinyin, .night_mode .ex-pinyin {
  color: #5eead4;
}
""".strip()

CHINESE_CARD_CSS = (
    RICH_CARD_CSS
    + """
.hanzi-main {
  font-family: "Noto Sans SC", "Microsoft YaHei", "PingFang SC", "SimHei", sans-serif;
  font-size: 46px;
  font-weight: 700;
  line-height: 1.25;
  color: #0f172a;
  letter-spacing: 2px;
  margin: 4px 0 6px;
}
.nightMode .hanzi-main, .night_mode .hanzi-main {
  color: #f8fafc;
}
.pinyin-main {
  font-size: 21px;
  font-weight: 700;
  color: #0f766e;
  margin: 2px 0 8px;
  letter-spacing: 0.5px;
}
.nightMode .pinyin-main, .night_mode .pinyin-main {
  color: #2dd4bf;
}
.hanviet-badge {
  display: inline-block;
  padding: 3px 12px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-weight: 700;
  font-size: 13px;
  margin: 2px 4px 8px;
}
.nightMode .hanviet-badge, .night_mode .hanviet-badge {
  background: #451a03;
  color: #fcd34d;
}
.examples-zh {
  font-family: "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif;
  font-size: 17px;
  font-weight: 600;
  margin-bottom: 6px;
  line-height: 1.65;
}
.examples-py {
  font-size: 14px;
  color: #0f766e;
  font-weight: 500;
  margin-bottom: 6px;
  line-height: 1.55;
}
.nightMode .examples-py, .night_mode .examples-py {
  color: #5eead4;
}
""".strip()
)

CHINESE_CARD_FRONT_HTML = """
<div class="ai-vocab-shell">
  {{#Word type}}<div class="pos-badge">{{Word type}}</div>{{/Word type}}
  <div class="hanzi-main">{{Hanzi}}</div>
  {{#Pinyin}}<div class="pinyin-main">{{Pinyin}}</div>{{/Pinyin}}
  {{#Image}}<div class="card-image">{{Image}}</div>{{/Image}}
  {{#Pronouncing}}<div class="audio-row"><span>Pronunciation</span> {{Pronouncing}}</div>{{/Pronouncing}}
</div>
""".strip()

CHINESE_CARD_BACK_HTML = """
<div class="ai-vocab-shell">
  <div class="headword-row">
    <div class="hanzi-main">{{Hanzi}}</div>
    {{#Pinyin}}<div class="pinyin-main">{{Pinyin}}</div>{{/Pinyin}}
    <div>
      {{#Word type}}<span class="pos-badge">{{Word type}}</span>{{/Word type}}
      {{#HanViet}}<span class="hanviet-badge">Sino-Viet: {{HanViet}}</span>{{/HanViet}}
    </div>
  </div>
  {{#Pronouncing}}<div class="audio-row"><span>Word</span> {{Pronouncing}}</div>{{/Pronouncing}}
  {{#Vietnamese}}<div class="meaning-vi">{{Vietnamese}}</div>{{/Vietnamese}}
  {{#Explanation}}<div class="definition-en">{{Explanation}}</div>{{/Explanation}}
  {{#Image}}<div class="card-image">{{Image}}</div>{{/Image}}
  {{#Example}}
  <div class="examples-box">
    <div class="examples-zh">{{Example}}</div>
    {{#Example Pinyin}}<div class="examples-py">{{Example Pinyin}}</div>{{/Example Pinyin}}
    {{#Translation}}<div class="examples-tr">{{Translation}}</div>{{/Translation}}
    <div class="audio-row">
      {{#Sound_a}}<span>Ex A {{Sound_a}}</span>{{/Sound_a}}
      {{#Sound_b}}<span>Ex B {{Sound_b}}</span>{{/Sound_b}}
    </div>
  </div>
  {{/Example}}
</div>
""".strip()

RICH_CARD_FRONT_HTML = """
<div class="ai-vocab-shell">
  {{#Word type}}<div class="pos-badge">{{Word type}}</div>{{/Word type}}
  {{#Suggestion}}<div class="hint-mask">{{Suggestion}}</div>{{/Suggestion}}
  {{#Explanation}}<div class="definition-en">{{Explanation}}</div>{{/Explanation}}
  {{#Image}}<div class="card-image">{{Image}}</div>{{/Image}}
  <div class="type-box">{{type:Target word}}</div>
</div>
""".strip()

RICH_CARD_BACK_HTML = """
<div class="ai-vocab-shell">
  <div class="headword-row">
    <div class="headword">{{Target word}} {{#Word type}}<span class="pos-badge">{{Word type}}</span>{{/Word type}}</div>
    {{#Transcription}}<div class="ipa">{{Transcription}}</div>{{/Transcription}}
  </div>
  <div class="type-box">{{type:Target word}}</div>
  {{#Pronouncing}}<div class="audio-row"><span>Word</span> {{Pronouncing}}</div>{{/Pronouncing}}
  {{#Vietnamese}}<div class="meaning-vi">{{Vietnamese}}</div>{{/Vietnamese}}
  {{#Explanation}}<div class="definition-en">{{Explanation}}</div>{{/Explanation}}
  {{#Image}}<div class="card-image">{{Image}}</div>{{/Image}}
  {{#Example}}
  <div class="examples-box">
    <div class="examples-en">{{Example}}</div>
    {{#Translation}}<div class="examples-tr">{{Translation}}</div>{{/Translation}}
    <div class="audio-row">
      {{#Sound_a}}<span>Ex A {{Sound_a}}</span>{{/Sound_a}}
      {{#Sound_b}}<span>Ex B {{Sound_b}}</span>{{/Sound_b}}
    </div>
  </div>
  {{/Example}}
</div>
""".strip()


_JA_KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
_KO_HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_THAI_RE = re.compile(r"[\u0e00-\u0e7f]")
_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_VI_DISTINCT_RE = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯảãáàạẩẫấầậẳẵắằặẻẽéèẹểễếềệỉĩíìịỏõóòọổỗốồộởỡớờợủũúùụửữứừựỷỹýỳỵ]")

_TTS_CONTEXT_KEYWORDS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (_CHINESE_KEYWORDS, "zh-CN"),
    (("japanese", "nihongo", "jlpt", "kanji", "hiragana", "katakana", "romaji", "tiếng nhật", "tieng nhat", "日本語"), "ja"),
    (("korean", "hangul", "topik", "tiếng hàn", "tieng han", "한국어"), "ko"),
    (("french", "français", "francais", "tiếng pháp", "tieng phap", "delf", "dalf"), "fr"),
    (("german", "deutsch", "tiếng đức", "tieng duc", "goethe"), "de"),
    (("spanish", "español", "espanol", "tiếng tây ban nha", "dele"), "es"),
    (("italian", "italiano", "tiếng ý"), "it"),
    (("portuguese", "português", "tiếng bồ"), "pt"),
    (("russian", "русский", "tiếng nga"), "ru"),
    (("thai", "tiếng thái", "ภาษาไทย"), "th"),
    (("vietnamese", "tiếng việt", "tieng viet"), "vi"),
)


def is_chinese_text(text: str) -> bool:
    """Return True if `text` contains any Chinese Hanzi (CJK Unified Ideographs)."""
    return bool(text and _CJK_CHAR_RE.search(str(text)))


def is_chinese_context(
    deck_name: str = "",
    note_type_name: str = "",
    text: str = "",
    language: str = "",
    field_names: Optional[List[str]] = None,
) -> bool:
    """
    Detect whether a deck, note type, language setting, or input text belongs to Chinese learning
    so the Chinese + Pinyin + Meaning + Mandarin (zh-CN) Voice rule applies automatically.
    """
    if field_names:
        lower_fields = {str(f or "").strip().lower() for f in field_names}
        if "hanzi" in lower_fields or "pinyin" in lower_fields or "example pinyin" in lower_fields:
            return True

    # Avoid misclassifying Japanese Kana+Kanji text as Chinese unless Chinese fields exist
    if text and _JA_KANA_RE.search(str(text)):
        return False

    for sample in (deck_name, note_type_name, text, language):
        s = str(sample or "").strip()
        if not s:
            continue
        low = s.lower()
        if any(jk in low for jk in ("japanese", "jlpt", "nihongo", "tiếng nhật", "tieng nhat", "日本語")):
            return False
        if is_chinese_text(s):
            return True
        for kw in _CHINESE_KEYWORDS:
            if kw in low:
                return True
    return False


def detect_tts_language(
    text: str = "",
    deck_name: str = "",
    note_type_name: str = "",
    language: str = "",
    field_names: Optional[List[str]] = None,
) -> str:
    """
    Detect the spoken target TTS language code (e.g. 'en', 'zh-CN', 'ja', 'ko', 'fr', 'de', 'es', 'vi')
    from script characters first, then deck/note-type metadata, defaulting to English ('en').
    """
    sample_text = _strip_html_and_tags(text)
    if sample_text:
        if _JA_KANA_RE.search(sample_text):
            return "ja"
        if _KO_HANGUL_RE.search(sample_text):
            return "ko"
        if _CYRILLIC_RE.search(sample_text):
            return "ru"
        if _THAI_RE.search(sample_text):
            return "th"
        if _ARABIC_RE.search(sample_text):
            return "ar"
        if _CJK_CHAR_RE.search(sample_text):
            ctx_low = f"{deck_name} {note_type_name}".lower()
            if any(jk in ctx_low for jk in ("japanese", "jlpt", "nihongo", "tiếng nhật", "tieng nhat", "日本語")):
                return "ja"
            return "zh-CN"

    if field_names:
        lower_fields = {str(f or "").strip().lower() for f in field_names}
        if "hanzi" in lower_fields or "pinyin" in lower_fields or "example pinyin" in lower_fields:
            return "zh-CN"

    # Check target deck & note type before general study language
    meta_blob = f"{deck_name} {note_type_name}".strip().lower()
    if meta_blob:
        for keywords, code in _TTS_CONTEXT_KEYWORDS:
            if any(kw in meta_blob for kw in keywords):
                return code

    if sample_text and _VI_DISTINCT_RE.search(sample_text):
        return "vi"

    return "en"


def _get_anki_mw() -> Any:
    """Return active `aqt.mw` when running inside Anki Desktop, else None."""
    try:
        from aqt import mw  # type: ignore

        if mw is not None and getattr(mw, "col", None) is not None:
            return mw
    except Exception:
        pass
    return None


def _ankiconnect_invoke(action: str, params: Optional[Dict[str, Any]] = None, timeout: int = 8) -> Any:
    """Invoke AnkiConnect at http://127.0.0.1:8765 using stdlib urllib."""
    payload = json.dumps({"action": action, "version": 6, "params": params or {}}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8765",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        if body.get("error"):
            raise RuntimeError(f"AnkiConnect {action} error: {body['error']}")
        return body.get("result")


def _strip_html_and_tags(text: str) -> str:
    """Remove HTML tags, Anki `[sound:...]` tags, and collapse whitespace."""
    if not text:
        return ""
    cleaned = re.sub(r"\[sound:[^\]]+\]", " ", str(text))
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def slugify_vocab(text: str, fallback_hint: str = "") -> str:
    """
    Return a clean lowercase alphanumeric + underscore slug (max 40 chars).
    For ANY non-ASCII script headword (Chinese, Japanese, Korean, Russian, Thai, Arabic, etc.),
    combines `fallback_hint` (Pinyin/Romaji/Romanization) + a deterministic 6-char hex hash
    so no two words ever collide or overwrite media files in `collection.media`.
    """
    raw_clean = _strip_html_and_tags(text)
    cleaned = raw_clean.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", cleaned)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")

    has_non_latin_script = bool(
        is_chinese_text(raw_clean)
        or _JA_KANA_RE.search(raw_clean)
        or _KO_HANGUL_RE.search(raw_clean)
        or _CYRILLIC_RE.search(raw_clean)
        or _THAI_RE.search(raw_clean)
        or _ARABIC_RE.search(raw_clean)
        or any(ord(ch) > 0x024F for ch in raw_clean)
    )

    if not slug or has_non_latin_script:
        short_hash = hashlib.md5(raw_clean.encode("utf-8", errors="ignore")).hexdigest()[:6] if raw_clean else "000000"
        hint_slug = ""
        if fallback_hint:
            h_clean = _strip_html_and_tags(fallback_hint).lower().replace("đ", "d")
            h_dec = unicodedata.normalize("NFKD", h_clean)
            h_asc = "".join(ch for ch in h_dec if not unicodedata.combining(ch))
            hint_slug = re.sub(r"[^a-z0-9]+", "_", h_asc).strip("_")[:24].rstrip("_")
        base_part = hint_slug or slug or "vocab"
        slug = f"{base_part}_{short_hash}"

    if len(slug) > 40:
        slug = slug[:40].rstrip("_")
    return slug or "vocab"


def build_masked_suggestion(word: str) -> str:
    """
    Build TOEIC-style masked word hint (`s _ _ _ _ _ h` for `stretch`, `p _ _ e` for `pale`):
    shows first & last letter of each alphabetic word, with middle characters as space-separated `_`.
    """
    clean = _strip_html_and_tags(word)
    if not clean:
        return ""

    def _mask_token(tok: str) -> str:
        # Preserve leading/trailing punctuation if any
        m = re.match(r"^([^A-Za-z0-9]*)([A-Za-z0-9'-]+)([^A-Za-z0-9]*)$", tok)
        if not m:
            return tok
        pre, core, post = m.groups()
        if len(core) <= 1:
            masked = "_"
        elif len(core) == 2:
            masked = f"{core[0]} _"
        else:
            middle = " ".join("_" if ch.isalnum() else ch for ch in core[1:-1])
            masked = f"{core[0]} {middle} {core[-1]}"
        return f"{pre}{masked}{post}"

    parts = [p for p in clean.split(" ") if p]
    return "   ".join(_mask_token(p) for p in parts)


def store_anki_media_bytes(filename: str, data: bytes) -> str:
    """
    Save raw media bytes directly into Anki's `collection.media` with the exact `filename`.
    Uses `mw.col.media.dir()` when running inside Anki Desktop, or AnkiConnect `storeMediaFile`
    when running outside Anki.
    """
    clean_name = os.path.basename(str(filename or "").strip())
    if not clean_name or not data:
        return clean_name

    mw = _get_anki_mw()
    if mw is not None and getattr(mw.col, "media", None) is not None:
        try:
            media_dir = mw.col.media.dir()
            if media_dir and os.path.isdir(media_dir):
                target_path = os.path.join(media_dir, clean_name)
                with open(target_path, "wb") as f:
                    f.write(data)
                return clean_name
        except Exception:
            pass
        try:
            written = mw.col.media.write_data(clean_name, data)
            return str(written or clean_name)
        except Exception:
            pass

    # Standalone / CLI fallback via AnkiConnect
    try:
        b64_str = base64.b64encode(data).decode("ascii")
        res = _ankiconnect_invoke(
            "storeMediaFile",
            {"filename": clean_name, "data": b64_str},
            timeout=8,
        )
        if isinstance(res, str) and res.strip():
            return res.strip()
    except Exception:
        pass

    return clean_name


def _http_get_bytes(url: str, user_agent: str = _BROWSER_USER_AGENT, timeout: int = 8) -> Optional[bytes]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "*/*",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _is_valid_mp3_bytes(data: Optional[bytes]) -> bool:
    if not data or len(data) <= 500:
        return False
    head = data[:32].lstrip()
    if head.startswith((b"<!DOCTYPE", b"<!doctype", b"<html", b"<HTML", b"<?xml", b"{")):
        return False
    return True


def _clean_tts_text_for_lang(text: str, lang_code: str) -> str:
    """Strip inline `<span class="ex-pinyin">` or parenthesized Pinyin when speaking Mandarin zh-CN."""
    raw = str(text or "")
    if lang_code.lower().startswith("zh"):
        raw = re.sub(r'<span[^>]*class=["\'][^"\']*ex-pinyin[^"\']*["\'][^>]*>.*?</span>', " ", raw, flags=re.I | re.S)
        raw = _strip_html_and_tags(raw)
        # Drop parenthesized Latin Pinyin annotations like `学习 (xuéxí)` when Hanzi is present
        if is_chinese_text(raw):
            raw = re.sub(r"\([A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF\s,'’.-]+\)", "", raw)
            raw = re.sub(r"\s+", " ", raw).strip()
        return raw
    return _strip_html_and_tags(raw)


def fetch_pronunciation_mp3(
    text: str,
    prefer_dictionary: bool = True,
    timeout: int = 8,
    lang: str = "auto",
) -> Optional[bytes]:
    """
    Fetch real pronunciation MP3 bytes for a vocabulary word or example sentence.
    - Auto-detects target TTS language via `detect_tts_language` (`en`, `zh-CN`, `ja`, `ko`, `fr`, `de`, `es`, etc.).
    - For English (`tl=en`): tries Free Dictionary API human audio (US/UK) for 1–2 word terms,
      then falls back to Google Translate TTS MP3 (`tw-ob` / `gtx`).
    """
    resolved_lang = str(lang or "auto").strip()
    if resolved_lang.lower() in ("", "auto"):
        tl = detect_tts_language(text=text)
    elif resolved_lang.lower().startswith("zh") or resolved_lang.lower() in ("cn", "chinese", "mandarin"):
        tl = "zh-CN"
    else:
        tl = resolved_lang

    clean_text = _clean_tts_text_for_lang(text, tl)
    if not clean_text:
        return None

    words = clean_text.split()
    if tl == "en" and prefer_dictionary and 1 <= len(words) <= 2:
        dict_url = (
            "https://api.dictionaryapi.dev/api/v2/entries/en/"
            + urllib.parse.quote(clean_text.lower())
        )
        try:
            raw_json = _http_get_bytes(dict_url, user_agent=_BROWSER_USER_AGENT, timeout=timeout)
            if raw_json:
                entries = json.loads(raw_json.decode("utf-8", errors="replace"))
                audio_urls: List[str] = []
                if isinstance(entries, list):
                    for entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        for phon in entry.get("phonetics") or []:
                            if not isinstance(phon, dict):
                                continue
                            au = str(phon.get("audio") or "").strip()
                            if not au:
                                continue
                            if au.startswith("//"):
                                au = "https:" + au
                            if au.lower().endswith(".mp3") and au not in audio_urls:
                                audio_urls.append(au)

                def _audio_rank(u: str) -> int:
                    ul = u.lower()
                    if "-us.mp3" in ul or "_us.mp3" in ul or "/us/" in ul:
                        return 0
                    if "-uk.mp3" in ul or "_uk.mp3" in ul or "/uk/" in ul:
                        return 1
                    return 2

                audio_urls.sort(key=_audio_rank)
                for au_url in audio_urls:
                    try:
                        mp3_data = _http_get_bytes(au_url, user_agent=_BROWSER_USER_AGENT, timeout=timeout)
                        if _is_valid_mp3_bytes(mp3_data):
                            return mp3_data
                    except Exception:
                        continue
        except Exception:
            pass

    # Primary for Mandarin zh-CN & multi-word sentences; fallback for English: Google Translate TTS
    tts_snippet = clean_text[:190].strip()
    if not tts_snippet:
        return None
    encoded_q = urllib.parse.quote(tts_snippet)
    tts_urls = [
        f"https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl={tl}&q={encoded_q}",
        f"https://translate.googleapis.com/translate_tts?ie=UTF-8&client=gtx&tl={tl}&q={encoded_q}",
    ]
    for tts_url in tts_urls:
        try:
            mp3_data = _http_get_bytes(tts_url, user_agent="Mozilla/5.0", timeout=timeout)
            if _is_valid_mp3_bytes(mp3_data):
                return mp3_data
        except Exception:
            continue

    return None


def generate_fallback_vocab_svg(word: str, explanation: str = "") -> bytes:
    """
    Generate a clean, modern 480x280 rounded visual vocabulary card SVG (UTF-8 bytes)
    so offline environments still produce a valid illustration image.
    """
    clean_word = _strip_html_and_tags(word) or "Vocabulary"
    clean_exp = _strip_html_and_tags(explanation)

    wrapped_lines = textwrap.wrap(clean_exp, width=46)[:2] if clean_exp else []
    if clean_exp and len(textwrap.wrap(clean_exp, width=46)) > 2 and wrapped_lines:
        wrapped_lines[-1] = wrapped_lines[-1].rstrip(".") + "..."

    word_esc = html.escape(clean_word[:34])
    line1_esc = html.escape(wrapped_lines[0]) if len(wrapped_lines) >= 1 else ""
    line2_esc = html.escape(wrapped_lines[1]) if len(wrapped_lines) >= 2 else ""

    word_font_size = 38 if len(clean_word) <= 14 else (30 if len(clean_word) <= 22 else 24)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="480" height="280" viewBox="0 0 480 280">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a" />
      <stop offset="55%" stop-color="#1e293b" />
      <stop offset="100%" stop-color="#0f766e" />
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#2dd4bf" />
      <stop offset="100%" stop-color="#38bdf8" />
    </linearGradient>
  </defs>
  <rect x="0" y="0" width="480" height="280" rx="20" fill="url(#bgGrad)" />
  <circle cx="430" cy="48" r="76" fill="#38bdf8" fill-opacity="0.10" />
  <circle cx="52" cy="240" r="88" fill="#2dd4bf" fill-opacity="0.10" />
  <rect x="36" y="34" width="136" height="26" rx="13" fill="#ffffff" fill-opacity="0.12" />
  <text x="104" y="51" text-anchor="middle" fill="#5eead4" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="11" font-weight="700" letter-spacing="1.2">ANKI AI VISUAL</text>
  <text x="240" y="136" text-anchor="middle" fill="#f8fafc" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="{word_font_size}" font-weight="800">{word_esc}</text>
  <rect x="190" y="154" width="100" height="4" rx="2" fill="url(#accentGrad)" />
  <text x="240" y="194" text-anchor="middle" fill="#cbd5e1" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="15" font-weight="500">{line1_esc}</text>
  <text x="240" y="218" text-anchor="middle" fill="#94a3b8" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="15" font-weight="500">{line2_esc}</text>
</svg>"""
    return svg.encode("utf-8")


def _has_banned_image_token(name_or_url: str) -> bool:
    low = str(name_or_url or "").lower()
    if any(tok in low for tok in _BANNED_IMAGE_SUBSTRINGS):
        return True
    if low.endswith((".pdf.jpg", ".pdf.png", ".djvu.jpg", ".tif.jpg", ".svg", ".svg.png")):
        return True
    return False


def _detect_raster_image_ext(data: Optional[bytes], declared_mime: str = "") -> Optional[str]:
    if not data or len(data) <= 1500:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    mime_low = (declared_mime or "").lower()
    if mime_low == "image/jpeg" and not data[:20].lstrip().startswith(b"<"):
        return ".jpg"
    if mime_low == "image/png" and not data[:20].lstrip().startswith(b"<"):
        return ".png"
    return None


def fetch_illustration_image_bytes(
    word: str,
    image_query: str = "",
    explanation: str = "",
    timeout: int = 8,
) -> Tuple[bytes, str]:
    """
    Fetch a real illustrative photo (`(bytes, ".jpg"|".png")`) for `word`:
      1. Wikimedia Commons search API (strictly JPEG/PNG, filtering out icons/logos/maps/flags/scans).
      2. English Wikipedia `pageimages` API.
      3. Clean modern `480x280` SVG card fallback (`(svg_bytes, ".svg")`) so offline mode always works.
    """
    clean_word = _strip_html_and_tags(word)
    clean_query = _strip_html_and_tags(image_query)

    # 1. Wikimedia Commons API (use CirrusSearch filetype:bitmap so PDFs/scans never crowd top hits)
    commons_queries: List[str] = []
    for candidate in (
        f"{clean_query} filetype:bitmap" if clean_query else "",
        f"{clean_word} stretching exercise filetype:bitmap" if clean_word.lower() == "stretch" else "",
        f"{clean_word} filetype:bitmap" if clean_word else "",
        clean_query,
        clean_word,
    ):
        c = candidate.strip()
        if c and c.lower() not in [x.lower() for x in commons_queries]:
            commons_queries.append(c)

    for q in commons_queries:
        commons_url = (
            "https://commons.wikimedia.org/w/api.php?action=query"
            f"&generator=search&gsrsearch={urllib.parse.quote(q)}"
            "&gsrnamespace=6&gsrlimit=8&prop=imageinfo&iiprop=url|mime"
            "&iiurlwidth=500&format=json"
        )
        try:
            raw = _http_get_bytes(commons_url, user_agent=_WIKIMEDIA_USER_AGENT, timeout=timeout)
            if not raw:
                continue
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            pages_dict = (payload.get("query") or {}).get("pages") or {}
            pages = sorted(
                (p for p in pages_dict.values() if isinstance(p, dict)),
                key=lambda item: int(item.get("index", 999)),
            )
            for page in pages:
                title = str(page.get("title") or "")
                if _has_banned_image_token(title):
                    continue
                info_list = page.get("imageinfo") or []
                if not info_list or not isinstance(info_list[0], dict):
                    continue
                info = info_list[0]
                mime = str(info.get("mime") or "").strip().lower()
                if mime not in ("image/jpeg", "image/png"):
                    continue
                thumb_url = str(info.get("thumburl") or "").strip()
                orig_url = str(info.get("url") or "").strip()
                if _has_banned_image_token(os.path.basename(orig_url)) or _has_banned_image_token(
                    os.path.basename(thumb_url)
                ):
                    continue
                for dl_url in (thumb_url, orig_url):
                    if not dl_url:
                        continue
                    try:
                        img_bytes = _http_get_bytes(
                            dl_url, user_agent=_WIKIMEDIA_USER_AGENT, timeout=timeout
                        )
                        ext = _detect_raster_image_ext(img_bytes, declared_mime=mime)
                        if img_bytes and ext:
                            return img_bytes, ext
                    except Exception:
                        continue
        except Exception:
            continue

    # 2. Wikipedia pageimages API
    wiki_queries: List[str] = []
    for candidate in (clean_word, clean_query):
        c = candidate.strip()
        if c and c.lower() not in [x.lower() for x in wiki_queries]:
            wiki_queries.append(c)

    for q in wiki_queries:
        wiki_url = (
            "https://en.wikipedia.org/w/api.php?action=query"
            f"&titles={urllib.parse.quote(q)}&prop=pageimages"
            "&pithumbsize=500&format=json&redirects=1"
        )
        try:
            raw = _http_get_bytes(wiki_url, user_agent=_WIKIMEDIA_USER_AGENT, timeout=timeout)
            if not raw:
                continue
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            pages_dict = (payload.get("query") or {}).get("pages") or {}
            for page in pages_dict.values():
                if not isinstance(page, dict):
                    continue
                thumb_src = str((page.get("thumbnail") or {}).get("source") or "").strip()
                if not thumb_src or _has_banned_image_token(os.path.basename(thumb_src)):
                    continue
                try:
                    img_bytes = _http_get_bytes(
                        thumb_src, user_agent=_WIKIMEDIA_USER_AGENT, timeout=timeout
                    )
                    ext = _detect_raster_image_ext(img_bytes)
                    if img_bytes and ext:
                        return img_bytes, ext
                except Exception:
                    continue
        except Exception:
            continue

    # 3. Clean SVG Fallback
    return generate_fallback_vocab_svg(clean_word or "Vocabulary", explanation), ".svg"


def _find_matching_field(field_names: List[str], candidates: Tuple[str, ...]) -> Optional[str]:
    lower_lookup = {f.strip().lower(): f for f in field_names}
    for cand in candidates:
        if cand.lower() in lower_lookup:
            return lower_lookup[cand.lower()]
    return None


def _extract_example_sentences(raw_example: str) -> List[str]:
    """Split HTML/newline formatted `Example` field into individual clean sentences (EN or ZH)."""
    if not raw_example or not str(raw_example).strip():
        return []
    # Strip inline Pinyin spans so TTS reads clean Hanzi sentences
    cleaned_html = re.sub(
        r'<span[^>]*class=["\'][^"\']*ex-pinyin[^"\']*["\'][^>]*>.*?</span>',
        " ",
        str(raw_example),
        flags=re.I | re.S,
    )
    chunks = re.split(r"(?:</?div[^>]*>|<br\s*/?>|</?p[^>]*>|</li>|\r?\n)+", cleaned_html, flags=re.I)
    sentences: List[str] = []
    for chunk in chunks:
        clean = _strip_html_and_tags(chunk)
        clean = re.sub(r"^\s*(?:[-•*]|\d+[.)]|[A-Ba-b][.)])\s*", "", clean).strip()
        if len(clean) >= 2:
            sentences.append(clean)

    if len(sentences) == 1:
        if is_chinese_text(sentences[0]):
            zh_parts = [s.strip() for s in re.split(r"(?<=[。！？!?])\s*", sentences[0]) if len(s.strip()) >= 2]
            if len(zh_parts) >= 2:
                return zh_parts
        sub_parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", sentences[0]) if len(s.strip()) >= 4]
        if len(sub_parts) >= 2:
            return sub_parts

    return sentences


def _resolve_effective_rules(rules: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    effective: Dict[str, Any] = {
        "include_image": True,
        "include_example": True,
        "include_audio": True,
        "include_example_audio": True,
        "auto_apply_on_new_deck": True,
        "chinese_auto_pinyin": True,
        "chinese_include_hanviet": True,
    }
    if rules is None:
        try:
            if hasattr(ConfigManager, "get_default_card_rules"):
                loaded = ConfigManager.get_default_card_rules()  # type: ignore[attr-defined]
                if isinstance(loaded, dict):
                    effective.update(loaded)
            else:
                cfg = ConfigManager.get_config()
                if isinstance(cfg.get("default_card_rules"), dict):
                    effective.update(cfg["default_card_rules"])
        except Exception:
            pass
    elif isinstance(rules, dict):
        effective.update(rules)
    return effective


def enrich_card_with_media(
    card: Dict[str, str],
    field_names: List[str],
    deck_name: str = "TOEIC",
    image_query: str = "",
    rules: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """
    Enrich a generated/autofilled card dictionary with real media files stored into Anki's
    `collection.media`:
      - Illustration image (`<img src="vocab_<deck>_<slug>.jpg" />`)
      - Headword pronunciation audio (`[sound:vocab_<deck>_<slug>.mp3]`, auto `zh-CN` for Chinese)
      - Example sentence audio A & B (`[sound:vocab_<deck>_<slug>_ex_a.mp3]`, `..._ex_b.mp3`)
    """
    if not isinstance(card, dict):
        return {}

    enriched: Dict[str, str] = {f: str(card.get(f, "") or "") for f in field_names}
    for k, v in card.items():
        if k not in enriched and not str(k).startswith("_"):
            enriched[k] = str(v or "")

    effective_rules = _resolve_effective_rules(rules)

    # Identify headword (supports both Hanzi and English fields)
    hw_field = _find_matching_field(
        field_names,
        ("Hanzi", "Target word", "Word", "Front", "Term", "Vocabulary", "Vocab", "Expression"),
    )
    headword = ""
    if hw_field and enriched.get(hw_field, "").strip():
        headword = _strip_html_and_tags(enriched[hw_field])
    if not headword:
        for f in field_names:
            cand = _strip_html_and_tags(enriched.get(f, ""))
            if cand:
                headword = cand
                break
    if not headword:
        return enriched

    pinyin_field = _find_matching_field(
        field_names, ("Pinyin", "Transcription", "Pronunciation", "Phonetic", "Reading")
    )
    pinyin_hint = _strip_html_and_tags(enriched.get(pinyin_field, "")) if pinyin_field else ""
    tts_lang = detect_tts_language(text=headword, deck_name=deck_name, field_names=field_names)

    # Ensure Suggestion field has masked hint if present and empty
    suggestion_field = _find_matching_field(field_names, ("Suggestion", "Hint", "Cloze hint"))
    if suggestion_field and not enriched.get(suggestion_field, "").strip():
        enriched[suggestion_field] = build_masked_suggestion(pinyin_hint or headword)

    prefix = f"vocab_{slugify_vocab(deck_name or 'deck')}_{slugify_vocab(headword, fallback_hint=pinyin_hint)}"
    back_field = _find_matching_field(field_names, ("Back",))

    # 1. Illustration Image
    if effective_rules.get("include_image", True):
        img_field = _find_matching_field(
            field_names,
            ("Image", "Picture", "Photo", "Illustration", "Media"),
        )
        expl_field = _find_matching_field(
            field_names,
            ("Explanation", "Definition", "Vietnamese", "Meaning", "Back"),
        )
        expl_text = enriched.get(expl_field, "") if expl_field else ""
        try:
            img_bytes, ext = fetch_illustration_image_bytes(
                headword,
                image_query=image_query,
                explanation=expl_text,
            )
            if img_bytes:
                stored_img = store_anki_media_bytes(f"{prefix}{ext}", img_bytes)
                if img_field:
                    enriched[img_field] = f'<img src="{stored_img}" />'
                elif back_field and stored_img not in enriched.get(back_field, ""):
                    img_html = (
                        f'<div><img src="{stored_img}" '
                        'style="max-height:200px;border-radius:8px;margin-top:6px;" /></div>'
                    )
                    enriched[back_field] = f"{enriched.get(back_field, '').strip()}{img_html}".strip()
        except Exception:
            pass

    # 2. Headword Voice Pronunciation (auto-detected target language TTS + US/UK Dictionary for English)
    if effective_rules.get("include_audio", True):
        audio_field = _find_matching_field(
            field_names,
            ("Pronouncing", "Audio", "Sound", "Voice", "Word Audio", "Word_Audio"),
        )
        try:
            mp3_bytes = fetch_pronunciation_mp3(
                headword,
                prefer_dictionary=(tts_lang == "en"),
                lang=tts_lang,
            )
            if mp3_bytes:
                stored_mp3 = store_anki_media_bytes(f"{prefix}.mp3", mp3_bytes)
                sound_tag = f"[sound:{stored_mp3}]"
                if audio_field:
                    enriched[audio_field] = sound_tag
                elif back_field and sound_tag not in enriched.get(back_field, ""):
                    enriched[back_field] = (
                        f"{enriched.get(back_field, '').strip()}<div>{sound_tag}</div>"
                    ).strip()
        except Exception:
            pass

    # 3. Example Sentences Voice (Sound_a / Sound_b / Example Audio)
    if effective_rules.get("include_example_audio", True):
        example_field = _find_matching_field(
            field_names,
            ("Example", "Examples", "Sentence", "Sentences", "Context"),
        )
        sound_a_field = _find_matching_field(
            field_names,
            ("Sound_a", "Example Audio", "Example_Audio", "Sentence Audio"),
        )
        sound_b_field = _find_matching_field(
            field_names,
            ("Sound_b", "Example Audio 2", "Example_Audio_2", "Sentence Audio 2"),
        )
        if example_field and (sound_a_field or sound_b_field):
            sentences = _extract_example_sentences(enriched.get(example_field, ""))
            if sound_a_field and len(sentences) >= 1:
                try:
                    ex_lang_a = detect_tts_language(
                        text=sentences[0], deck_name=deck_name, field_names=field_names
                    )
                    ex_a_bytes = fetch_pronunciation_mp3(
                        sentences[0], prefer_dictionary=False, lang=ex_lang_a
                    )
                    if ex_a_bytes:
                        stored_ex_a = store_anki_media_bytes(f"{prefix}_ex_a.mp3", ex_a_bytes)
                        enriched[sound_a_field] = f"[sound:{stored_ex_a}]"
                except Exception:
                    pass
            if sound_b_field and len(sentences) >= 2:
                try:
                    ex_lang_b = detect_tts_language(
                        text=sentences[1], deck_name=deck_name, field_names=field_names
                    )
                    ex_b_bytes = fetch_pronunciation_mp3(
                        sentences[1], prefer_dictionary=False, lang=ex_lang_b
                    )
                    if ex_b_bytes:
                        stored_ex_b = store_anki_media_bytes(f"{prefix}_ex_b.mp3", ex_b_bytes)
                        enriched[sound_b_field] = f"[sound:{stored_ex_b}]"
                except Exception:
                    pass

    return enriched


def _ensure_named_notetype(
    model_name: str,
    fields: List[str],
    front_html: str,
    back_html: str,
    css: str,
) -> Tuple[str, List[str]]:
    """Create or retrieve `model_name` in Anki Desktop (`mw.col.models`) or via AnkiConnect."""
    mw = _get_anki_mw()
    if mw is not None and getattr(mw.col, "models", None) is not None:
        try:
            mm = mw.col.models
            by_name_fn = getattr(mm, "by_name", None) or getattr(mm, "byName", None)
            if callable(by_name_fn):
                existing = by_name_fn(model_name)
                if isinstance(existing, dict):
                    flds = [str(f.get("name", "")) for f in existing.get("flds", []) if f.get("name")]
                    return model_name, (flds or list(fields))

            new_fn = getattr(mm, "new", None)
            new_field_fn = getattr(mm, "new_field", None) or getattr(mm, "newField", None)
            add_field_fn = getattr(mm, "add_field", None) or getattr(mm, "addField", None)
            new_tmpl_fn = getattr(mm, "new_template", None) or getattr(mm, "newTemplate", None)
            add_tmpl_fn = getattr(mm, "add_template", None) or getattr(mm, "addTemplate", None)
            add_model_fn = getattr(mm, "add", None)

            if all(callable(fn) for fn in (new_fn, new_field_fn, add_field_fn, new_tmpl_fn, add_tmpl_fn, add_model_fn)):
                model_obj = new_fn(model_name)
                for fname in fields:
                    fld_obj = new_field_fn(fname)
                    add_field_fn(model_obj, fld_obj)
                tmpl_obj = new_tmpl_fn("Card 1")
                tmpl_obj["qfmt"] = front_html
                tmpl_obj["afmt"] = back_html
                add_tmpl_fn(model_obj, tmpl_obj)
                model_obj["css"] = css
                add_model_fn(model_obj)
                return model_name, list(fields)
        except Exception:
            pass

    try:
        model_names = _ankiconnect_invoke("modelNames") or []
        if model_name in model_names:
            flds = _ankiconnect_invoke("modelFieldNames", {"modelName": model_name}) or list(fields)
            return model_name, [str(x) for x in flds]

        _ankiconnect_invoke(
            "createModel",
            {
                "modelName": model_name,
                "inOrderFields": list(fields),
                "css": css,
                "isCloze": False,
                "cardTemplates": [
                    {
                        "Name": "Card 1",
                        "Front": front_html,
                        "Back": back_html,
                    }
                ],
            },
        )
        return model_name, list(fields)
    except Exception:
        return model_name, list(fields)


def ensure_default_chinese_notetype() -> Tuple[str, List[str]]:
    """Ensure `Anki AI Chinese (Hanzi + Pinyin + Image + Voice)` (14 fields) exists in Anki."""
    return _ensure_named_notetype(
        model_name=DEFAULT_CHINESE_NOTETYPE_NAME,
        fields=DEFAULT_CHINESE_FIELDS,
        front_html=CHINESE_CARD_FRONT_HTML,
        back_html=CHINESE_CARD_BACK_HTML,
        css=CHINESE_CARD_CSS,
    )


def ensure_default_rich_notetype(deck_name: str = "") -> Tuple[str, List[str]]:
    """
    Ensure the appropriate rich default Note Type exists in Anki:
      - If Chinese deck (`Chinese`, `Tiếng Trung`, `HSK`, `中文`, ...) and `chinese_auto_pinyin` rule is enabled:
        returns `Anki AI Chinese (Hanzi + Pinyin + Image + Voice)` (14 fields with Pinyin + Hán-Việt + Example Pinyin).
      - Else if `"toeic"` in `deck_name.lower()` and `TOEIC2-1f46c-18779` exists -> returns it.
      - Else -> returns/creates `Anki AI Vocabulary (Image + Example + Voice)` (12 fields).
    """
    rules = _resolve_effective_rules(None)
    if rules.get("chinese_auto_pinyin", True) and is_chinese_context(deck_name=deck_name):
        return ensure_default_chinese_notetype()

    is_toeic = "toeic" in str(deck_name or "").strip().lower()
    if is_toeic:
        mw = _get_anki_mw()
        if mw is not None and getattr(mw.col, "models", None) is not None:
            try:
                mm = mw.col.models
                by_name_fn = getattr(mm, "by_name", None) or getattr(mm, "byName", None)
                if callable(by_name_fn):
                    toeic_model = by_name_fn(TOEIC_NOTETYPE_NAME)
                    if isinstance(toeic_model, dict):
                        flds = [str(f.get("name", "")) for f in toeic_model.get("flds", []) if f.get("name")]
                        return TOEIC_NOTETYPE_NAME, (flds or list(DEFAULT_RICH_FIELDS))
            except Exception:
                pass
        try:
            model_names = _ankiconnect_invoke("modelNames") or []
            if TOEIC_NOTETYPE_NAME in model_names:
                flds = _ankiconnect_invoke("modelFieldNames", {"modelName": TOEIC_NOTETYPE_NAME}) or list(
                    DEFAULT_RICH_FIELDS
                )
                return TOEIC_NOTETYPE_NAME, [str(x) for x in flds]
        except Exception:
            pass

    return _ensure_named_notetype(
        model_name=DEFAULT_RICH_NOTETYPE_NAME,
        fields=DEFAULT_RICH_FIELDS,
        front_html=RICH_CARD_FRONT_HTML,
        back_html=RICH_CARD_BACK_HTML,
        css=RICH_CARD_CSS,
    )


def apply_default_rules_to_new_deck(deck_name: str) -> Tuple[str, List[str]]:
    """
    Ensure `deck_name` exists in Anki and associate the default rich Note Type:
      - Chinese / HSK / Tiếng Trung decks -> `Anki AI Chinese (Hanzi + Pinyin + Image + Voice)`
      - TOEIC decks -> `TOEIC2-1f46c-18779`
      - Other decks -> `Anki AI Vocabulary (Image + Example + Voice)`
    """
    clean_deck = str(deck_name or "").strip() or "Default"

    mw = _get_anki_mw()
    if mw is not None and getattr(mw.col, "decks", None) is not None:
        try:
            did = mw.col.decks.id(clean_deck)
            nt_name, flds = ensure_default_rich_notetype(clean_deck)
            try:
                by_name_fn = getattr(mw.col.models, "by_name", None) or getattr(mw.col.models, "byName", None)
                deck_obj = mw.col.decks.get(did)
                model_obj = by_name_fn(nt_name) if callable(by_name_fn) else None
                if isinstance(deck_obj, dict) and isinstance(model_obj, dict) and model_obj.get("id"):
                    deck_obj["mid"] = model_obj["id"]
                    mw.col.decks.save(deck_obj)
            except Exception:
                pass
            return nt_name, flds
        except Exception:
            pass

    try:
        _ankiconnect_invoke("createDeck", {"deck": clean_deck})
    except Exception:
        pass

    return ensure_default_rich_notetype(clean_deck)
