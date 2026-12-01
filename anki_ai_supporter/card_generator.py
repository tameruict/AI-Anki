# -*- coding: utf-8 -*-
"""
AI Card Generator & Smart Note-Type Field Mapper for Anki AI Supporter.
Provides:
  - generate_cards_batch(topic_or_text, note_type_name, field_names, count=5, language="Vietnamese", ..., enrich_media=True)
  - autofill_note_fields(note_type_name, current_fields_dict, language="Vietnamese", ..., enrich_media=True)
  - Robust JSON extraction, Default Rich Card Rules (Image + Contextual Examples + Voice Pronunciation),
    and real media enrichment saved directly into Anki's `collection.media`.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .ai_client import AIClient
from .config_manager import ConfigManager
from .i18n import tr
from .media_enrichment import (
    build_masked_suggestion,
    detect_tts_language,
    enrich_card_with_media,
    is_chinese_context,
    is_chinese_text,
)


def extract_json_payload(raw_text: str) -> Any:
    """
    Robustly extract and parse JSON (array or object) from LLM output,
    stripping markdown fences (```json ... ```) and surrounding prose if present.
    """
    if not isinstance(raw_text, str):
        raise ValueError("AI response is not a string.")

    cleaned = raw_text.strip()

    # 1. Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1).strip()
        try:
            return json.loads(candidate)
        except Exception:
            cleaned = candidate

    # 2. Direct JSON parse attempt
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    # 3. Locate first '[' ... last ']' or first '{' ... last '}'
    first_bracket = cleaned.find("[")
    last_bracket = cleaned.rfind("]")
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")

    candidates: List[str] = []
    if first_bracket != -1 and last_bracket > first_bracket:
        candidates.append(cleaned[first_bracket : last_bracket + 1])
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])

    # Sort candidates by whichever started earliest in the text
    if (
        first_brace != -1
        and first_bracket != -1
        and first_brace < first_bracket
        and len(candidates) == 2
    ):
        candidates.reverse()

    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception:
            # Try removing trailing commas before ] or }
            fixed = re.sub(r",\s*([\]}])", r"\1", cand)
            try:
                return json.loads(fixed)
            except Exception:
                continue

    raise ValueError(tr("err_invalid_json_resp", preview=cleaned[:240]))


_DEDICATED_MEDIA_FIELD_NAMES = {
    "image",
    "picture",
    "photo",
    "illustration",
    "media",
    "pronouncing",
    "audio",
    "sound",
    "voice",
    "word audio",
    "word_audio",
    "sound_a",
    "sound_b",
    "example audio",
    "example_audio",
    "sentence audio",
}


def _strip_hallucinated_media_tags(val: str, field_name: str) -> str:
    """
    Prevent LLM-hallucinated fake `<img src="...">` or `[sound:...]` tags that are not backed
    by real files in `collection.media`. Real tags are attached afterward by `enrich_card_with_media`.
    """
    if not val:
        return ""
    if field_name.strip().lower() in _DEDICATED_MEDIA_FIELD_NAMES:
        return ""
    cleaned = re.sub(r"<img\b[^>]*>", "", val, flags=re.IGNORECASE)
    cleaned = re.sub(r"\[sound:[^\]]+\]", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _extract_headword_from_card(card: Dict[str, str], field_names: List[str]) -> str:
    preferred = ("hanzi", "target word", "word", "front", "term", "vocabulary", "vocab", "expression")
    lower_map = {f.strip().lower(): f for f in field_names}
    for cand in preferred:
        if cand in lower_map:
            raw = card.get(lower_map[cand], "")
            clean = re.sub(r"<[^>]+>", "", raw).strip()
            if clean:
                return clean
    for f in field_names:
        clean = re.sub(r"<[^>]+>", "", card.get(f, "")).strip()
        if clean:
            return clean
    return ""


def _ensure_suggestion_and_examples(card: Dict[str, str], field_names: List[str]) -> Dict[str, str]:
    """Ensure masked `Suggestion` (`s _ _ _ _ _ h`) follows the exact space-separated convention."""
    headword = _extract_headword_from_card(card, field_names)
    if not headword:
        return card

    # For Chinese Hanzi headwords, build masked suggestion from Pinyin/Transcription instead of Hanzi
    pinyin_val = ""
    if is_chinese_text(headword):
        for f in field_names:
            if f.strip().lower() in ("pinyin", "transcription", "pronunciation"):
                v = re.sub(r"<[^>]+>", "", card.get(f, "")).strip()
                if v:
                    pinyin_val = v
                    break

    mask_source = pinyin_val or headword
    for f in field_names:
        if f.strip().lower() in ("suggestion", "cloze hint"):
            cur = card.get(f, "").strip()
            if not cur or "_" not in cur or ("_ _" not in cur and len(mask_source) >= 4 and not is_chinese_text(mask_source)):
                card[f] = build_masked_suggestion(mask_source)
    return card


def _build_chinese_rule_instructions(field_names: List[str], language: str, include_hanviet: bool = True) -> str:
    """Build strict Chinese + Pinyin + Meaning + Contextual Example prompt directives."""
    lower_fields = {f.strip().lower() for f in field_names}
    has_ex_pinyin = "example pinyin" in lower_fields
    has_hanviet = "hanviet" in lower_fields or "hán việt" in lower_fields or "han viet" in lower_fields
    wants_viet = "viet" in str(language or "").lower()

    example_rule = (
        "   - Example: ALWAYS provide 2 practical, natural Mandarin Chinese sentences (Simplified Hanzi) separated by `<div>...</div>` "
        "(e.g. `我每天学习中文。<div>她正在努力学习新技能。</div>`).\n"
        "   - Example Pinyin: ALWAYS provide accurate tone-marked Unicode Pinyin for the 2 example sentences in the exact same "
        "`Pinyin 1.<div>Pinyin 2.</div>` structure (e.g. `Wǒ měitiān xuéxí Zhōngwén.<div>Tā zhèngzài nǔlì xuéxí xīn jìnéng.</div>`).\n"
        if has_ex_pinyin
        else (
            "   - Example: ALWAYS provide 2 practical, natural Mandarin Chinese sentences (Simplified Hanzi) with inline tone-marked Pinyin "
            "under each sentence using `<br><span class=\"ex-pinyin\">...</span>` and separated by `<div>...</div>` "
            "(e.g. `我每天学习中文。<br><span class=\"ex-pinyin\">Wǒ měitiān xuéxí Zhōngwén.</span><div>她正在努力学习新技能。<br><span class=\"ex-pinyin\">Tā zhèngzài nǔlì xuéxí xīn jìnéng.</span></div>`).\n"
        )
    )
    if include_hanviet and has_hanviet and wants_viet:
        hanviet_rule = "   - HanViet: accurate Sino-Vietnamese reading (Âm Hán-Việt, e.g. `Học tập`, `Bang trợ`, `Kiên trì`).\n"
    elif has_hanviet and wants_viet:
        hanviet_rule = "   - HanViet: optional brief Sino-Vietnamese reading or character root note.\n"
    elif has_hanviet:
        hanviet_rule = (
            f"   - HanViet / Radical note: if `{language}` is Vietnamese give Sino-Vietnamese reading; "
            f"otherwise leave concise character/etymology key in `{language}` (or empty string).\n"
        )
    else:
        hanviet_rule = f"   - Explanation: concise usage, nuance, and character/radical memory note in {language}.\n"

    return (
        "\n\nCHINESE + PINYIN MANDATORY RULES (ACTIVE FOR THIS DECK/CARD):\n"
        "   - Hanzi / Target word / Word / Front: Simplified Chinese characters ONLY (e.g. `学习`, `帮助`, `坚持`).\n"
        "   - Pinyin / Transcription / Pronunciation / IPA: ALWAYS write accurate Unicode tone-marked Pinyin "
        "(e.g. `xuéxí`, `bāngzhù`, `jiānchí`) — NEVER English IPA or numeric tones (`xue2xi2`)!\n"
        + hanviet_rule
        + f"   - Word type: concise part of speech in {language} / standard abbreviation (e.g. `(v)`, `(n)`, `(adj)`).\n"
        + f"   - Vietnamese / Meaning: clear, natural meaning in {language}.\n"
        + "   - Suggestion: masked Pinyin hint keeping first & last character (e.g. `x _ _ x í`).\n"
        + example_rule
        + f"   - Translation: accurate {language} translation of the 2 Chinese example sentences in the exact same `Sentence 1.<div>Sentence 2.</div>` structure.\n"
        + "   - `_image_query`: STILL write 2-4 concrete ENGLISH words describing a real-world photographable scene illustrating the Chinese word's meaning (e.g. `\"student studying notebook desk\"` for `学习`).\n"
        + "   - If choosing a new Chinese vocabulary word without user input, select practical HSK 1–6 vocabulary appropriate for this deck that is NOT in the existing words list."
    )


def _build_target_language_guidance(tts_lang: str, language: str) -> str:
    """Provide script & phonetic guidance for non-English target decks (Japanese, Korean, European, etc.)."""
    if tts_lang == "ja":
        return (
            "\n\nJAPANESE CARD RULES:\n"
            "   - Put the Japanese headword (Kanji/Kana) in the headword field, Hiragana reading + Romaji in `Transcription`, "
            f"natural Japanese example sentences in `Example`, and clear {language} meanings/translations."
        )
    if tts_lang == "ko":
        return (
            "\n\nKOREAN CARD RULES:\n"
            "   - Put the Hangul headword in the headword field, Revised Romanization in `Transcription`, "
            f"natural Korean example sentences in `Example`, and clear {language} meanings/translations."
        )
    if tts_lang in ("fr", "de", "es", "it", "pt", "ru"):
        return (
            f"\n\nTARGET LANGUAGE ({tts_lang.upper()}) CARD RULES:\n"
            f"   - Write the headword and 2 contextual `Example` sentences in the target language (`{tts_lang}`), "
            f"put IPA in `Transcription`, and put clear `{language}` meanings/translations in `Vietnamese`/`Meaning`/`Translation`."
        )
    return ""


def _sanitize_samples_for_prompt(sample_notes: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Keep authentic text formatting in few-shot samples while clearing media filenames."""
    sanitized: List[Dict[str, str]] = []
    for note in sample_notes[:2]:
        if not isinstance(note, dict):
            continue
        row: Dict[str, str] = {}
        for k, v in note.items():
            if str(k).strip().lower() in _DEDICATED_MEDIA_FIELD_NAMES:
                row[str(k)] = ""
            else:
                row[str(k)] = str(v or "")
        sanitized.append(row)
    return sanitized


def _normalize_card_dict(raw_item: Dict[str, Any], field_names: List[str]) -> Dict[str, str]:
    """Ensure returned card dict has exact keys matching field_names with clean string values."""
    lower_map: Dict[str, Any] = {str(k).strip().lower(): v for k, v in raw_item.items()}
    normalized: Dict[str, str] = {}

    for field in field_names:
        val: Any = None
        if field in raw_item:
            val = raw_item[field]
        elif field.strip().lower() in lower_map:
            val = lower_map[field.strip().lower()]

        if val is None:
            normalized[field] = ""
        elif isinstance(val, (dict, list)):
            normalized[field] = json.dumps(val, ensure_ascii=False)
        else:
            normalized[field] = _strip_hallucinated_media_tags(str(val).strip(), field)

    return _ensure_suggestion_and_examples(normalized, field_names)


def _extract_image_query(raw_item: Dict[str, Any]) -> str:
    for key in ("_image_query", "image_query", "_visual_query"):
        val = raw_item.get(key)
        if val and str(val).strip():
            return str(val).strip()
    return ""


class CardGenerator:
    """High-level generator for batch Anki card creation and single-note auto-fill."""

    def __init__(
        self,
        ai_client: Optional[AIClient] = None,
        config_manager: Optional[ConfigManager] = None,
    ) -> None:
        self.config = config_manager or ConfigManager()
        self.client = ai_client or AIClient(self.config)

    def generate_cards_batch(
        self,
        topic_or_text: str,
        note_type_name: str,
        field_names: List[str],
        count: int = 5,
        language: str = "English",
        extra_instructions: str = "",
        provider: Optional[str] = None,
        model: Optional[str] = None,
        deck_name: str = "",
        sample_notes: Optional[List[Dict[str, str]]] = None,
        existing_words: Optional[List[str]] = None,
        enrich_media: bool = True,
        cancel_check: Optional[Callable[[], bool]] = None,
        timeout: Optional[int] = None,
    ) -> List[Dict[str, str]]:
        """
        Prompt AI to generate `count` flashcards for `note_type_name` whose JSON keys
        match `field_names` exactly, enforcing the Default Rich Card Rule (contextual
        examples, masked suggestion hint, and real downloaded Illustration Image + Voice MP3s).
        """
        if not field_names:
            raise ValueError("field_names cannot be empty.")
        topic_clean = str(topic_or_text or "").strip()
        if not topic_clean:
            topic_clean = (
                f"Generate {count} new high-value vocabulary cards suitable for deck '{deck_name or note_type_name}'"
            )

        count = max(1, min(100, int(count or 5)))
        fields_json = json.dumps(field_names, ensure_ascii=False)

        system_prompt = (
            "You are an expert Anki flashcard designer and linguist.\n"
            f"Target Deck: \"{deck_name or 'Default'}\"\n"
            f"Target Note Type: \"{note_type_name}\"\n"
            f"Required exact JSON field keys for every card: {fields_json}\n"
            f"Explanation / meaning language: {language}\n\n"
            "DEFAULT RICH CARD RULES (MANDATORY):\n"
            "1. Output ONLY a valid JSON array of objects (`[{\"Field1\": \"...\", \"_image_query\": \"...\"}, ...]`). "
            "Do NOT wrap in markdown fences or add commentary.\n"
            f"2. Every object MUST contain all exact keys in {fields_json} PLUS an extra key `\"_image_query\"` "
            "(2-4 English words describing a concrete, photographable real-world scene illustrating the word's meaning, "
            "e.g. `\"person stretching muscles exercise\"` for `\"stretch\"`).\n"
            "3. Fill every text field with pedagogically rich, accurate content:\n"
            "   - Target word / Word / Front: the exact vocabulary headword or phrase.\n"
            "   - Word type / Part of speech: e.g. `(v)`, `(n)`, `(adj)`, `(adv)`.\n"
            "   - Transcription / IPA / Phonetic: accurate pronunciation transcription (e.g. `/stretʃ/`).\n"
            "   - Suggestion / Hint: masked letters hint showing ONLY first & last letter of each word with space-separated underscores "
            "(e.g. `s _ _ _ _ _ h` for `stretch`, `p _ _ e` for `pale`).\n"
            f"   - Explanation / Definition: concise, natural explanation in {language} (or English for learners).\n"
            f"   - Vietnamese / Meaning: ALWAYS write the clear, natural meaning in `{language}` (use `{language}` even if the field key is literally named `Vietnamese`).\n"
            "   - Example: ALWAYS provide 2 practical, natural contextual sentences in the target study language separated by `<div>...</div>` "
            "(e.g. `Sentence 1.<div>Sentence 2.</div>`). If the Note Type only has `Front` and `Back`, include both meaning and "
            "clear contextual example sentence(s) inside `Back`.\n"
            f"   - Translation: accurate {language} translation (or usage paraphrase when {language} matches target) of the 2 example sentences using the exact same `Sentence 1.<div>Sentence 2.</div>` structure.\n"
            "4. NEVER invent or hallucinate `<img src=\"...\">` or `[sound:...]` filenames! Leave `Image`, `Pronouncing`, `Sound_a`, `Sound_b`, `Audio` as `\"\"` (empty string) — real media files are downloaded and attached automatically.\n"
            "5. If the user asks for a new vocabulary word without naming one, select high-value vocabulary appropriate for the deck theme (e.g. TOEIC Business/Daily/Office English, or HSK Chinese if Chinese deck) that is NOT in the existing words list."
        )

        card_rules = (
            self.config.get_default_card_rules()
            if hasattr(self.config, "get_default_card_rules")
            else {}
        )
        if card_rules.get("chinese_auto_pinyin", True) and is_chinese_context(
            deck_name=deck_name,
            note_type_name=note_type_name,
            text=topic_clean,
            language=language,
            field_names=field_names,
        ):
            system_prompt += _build_chinese_rule_instructions(
                field_names=field_names,
                language=language,
                include_hanviet=bool(card_rules.get("chinese_include_hanviet", True)),
            )
        else:
            tts_target = detect_tts_language(
                text=topic_clean, deck_name=deck_name, note_type_name=note_type_name, field_names=field_names
            )
            system_prompt += _build_target_language_guidance(tts_target, language)

        if sample_notes:
            trimmed_samples = _sanitize_samples_for_prompt(sample_notes)
            system_prompt += (
                "\n\nEXISTING SAMPLE CARDS FROM THIS DECK (mirror this exact text formatting style):\n"
                + json.dumps(trimmed_samples, ensure_ascii=False, indent=2)
            )

        if existing_words:
            dedup_preview = ", ".join(existing_words[:120])
            system_prompt += (
                f"\n\nEXISTING WORDS ALREADY IN DECK (do NOT duplicate these when choosing new words): {dedup_preview}"
            )

        user_prompt = (
            f"Create {count} Anki flashcards for Deck \"{deck_name or 'Default'}\" "
            f"(Note Type \"{note_type_name}\") with exact fields {fields_json} plus \"_image_query\".\n"
            f"Explanation & translation language: {language}.\n"
        )
        if extra_instructions.strip():
            user_prompt += f"Additional instructions: {extra_instructions.strip()}\n"
        user_prompt += f"\nUser Request / Input:\n{topic_clean}"

        if cancel_check and cancel_check():
            raise InterruptedError(tr("err_oauth_cancelled"))

        raw_response = self.client.chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=True,
            provider=provider,
            model=model,
            timeout=timeout,
            cancel_check=cancel_check,
        )

        parsed = extract_json_payload(raw_response)

        items: List[Any] = []
        if isinstance(parsed, list):
            items = parsed
        elif isinstance(parsed, dict):
            for wrapper_key in ("cards", "notes", "items", "data", "flashcards", "results"):
                if isinstance(parsed.get(wrapper_key), list):
                    items = parsed[wrapper_key]
                    break
            if not items:
                items = [parsed]

        cards: List[Dict[str, str]] = []
        target_deck = deck_name or note_type_name or "TOEIC"
        for item in items:
            if cancel_check and cancel_check():
                raise InterruptedError(tr("err_oauth_cancelled"))
            if isinstance(item, dict):
                normalized = _normalize_card_dict(item, field_names)
                if any(v.strip() for v in normalized.values()):
                    if enrich_media:
                        normalized = enrich_card_with_media(
                            normalized,
                            field_names,
                            deck_name=target_deck,
                            image_query=_extract_image_query(item),
                        )
                    cards.append(normalized)

        return cards

    def autofill_note_fields(
        self,
        note_type_name: str,
        current_fields_dict: Dict[str, str],
        language: str = "English",
        provider: Optional[str] = None,
        model: Optional[str] = None,
        overwrite_existing: bool = False,
        deck_name: str = "",
        sample_notes: Optional[List[Dict[str, str]]] = None,
        existing_words: Optional[List[str]] = None,
        enrich_media: bool = True,
        extra_instructions: str = "",
        cancel_check: Optional[Callable[[], bool]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, str]:
        """
        Take existing populated fields of an Anki note (e.g. `Word`, `Target word`, or `Front`)
        and fill all empty fields of that note type, attaching real Illustration Image + Voice MP3s.
        """
        if not isinstance(current_fields_dict, dict) or not current_fields_dict:
            raise ValueError("current_fields_dict must be a non-empty dictionary of note fields.")

        field_names = list(current_fields_dict.keys())
        populated = {
            k: str(v).strip()
            for k, v in current_fields_dict.items()
            if str(v or "").strip()
        }

        empty_fields = [
            k for k, v in current_fields_dict.items() if not str(v or "").strip()
        ]
        target_fields = field_names if overwrite_existing or not empty_fields or not populated else empty_fields

        system_prompt = (
            "You are an intelligent Anki note auto-fill assistant.\n"
            f"Target Deck: \"{deck_name or 'Default'}\"\n"
            f"Note Type: \"{note_type_name}\"\n"
            f"All Note Fields: {json.dumps(field_names, ensure_ascii=False)}\n"
            f"Fields to generate/fill: {json.dumps(target_fields, ensure_ascii=False)}\n"
            f"Explanation language: {language}\n\n"
            "DEFAULT RICH CARD RULES (MANDATORY):\n"
            "1. Output ONLY a single valid JSON object containing all note field keys plus `\"_image_query\"` "
            "(2-4 English words describing a concrete photographable scene illustrating the word's meaning, "
            "e.g. `\"person stretching muscles exercise\"` for `\"stretch\"`).\n"
            "2. Keep existing non-empty fields consistent with the user's input and accurately fill all remaining text fields:\n"
            "   - Target word / Word / Front: vocabulary headword.\n"
            "   - Word type: part of speech, e.g. `(n)`, `(v)`, `(adj)`, `(adv)`.\n"
            "   - Transcription / IPA / Phonetic: accurate pronunciation transcription (e.g. `/stretʃ/`).\n"
            "   - Suggestion: masked word hint showing first & last letter with space-separated underscores (`s _ _ _ _ _ h`).\n"
            f"   - Explanation / Definition: concise explanation in {language} (or English for learners).\n"
            f"   - Vietnamese / Meaning: clear meaning written in `{language}` (even if the key is named `Vietnamese`).\n"
            "   - Example: ALWAYS provide 2 natural, practical contextual sentences in the target study language separated by `<div>...</div>` "
            "(e.g. `Sentence 1.<div>Sentence 2.</div>`), or clear example sentence(s) in `Back` if 2-field Basic.\n"
            f"   - Translation: accurate {language} translation (or usage paraphrase) of the 2 example sentences separated by `<div>...</div>`.\n"
            "3. NEVER invent fake `<img src=\"...\">` or `[sound:...]` filenames — leave `Image`, `Pronouncing`, `Sound_a`, `Sound_b`, `Audio` as `\"\"`.\n"
            "4. Do NOT wrap the JSON in markdown fences or include any commentary outside the JSON object."
        )

        card_rules = (
            self.config.get_default_card_rules()
            if hasattr(self.config, "get_default_card_rules")
            else {}
        )
        populated_text = " ".join(populated.values())
        if card_rules.get("chinese_auto_pinyin", True) and is_chinese_context(
            deck_name=deck_name,
            note_type_name=note_type_name,
            text=populated_text,
            language=language,
            field_names=field_names,
        ):
            system_prompt += _build_chinese_rule_instructions(
                field_names=field_names,
                language=language,
                include_hanviet=bool(card_rules.get("chinese_include_hanviet", True)),
            )
        else:
            tts_target = detect_tts_language(
                text=populated_text, deck_name=deck_name, note_type_name=note_type_name, field_names=field_names
            )
            system_prompt += _build_target_language_guidance(tts_target, language)

        if sample_notes:
            system_prompt += (
                "\n\nEXISTING SAMPLE CARDS FROM THIS DECK (mirror this exact text style):\n"
                + json.dumps(_sanitize_samples_for_prompt(sample_notes), ensure_ascii=False, indent=2)
            )
        if existing_words:
            system_prompt += (
                "\n\nEXISTING WORDS ALREADY IN DECK (do NOT duplicate): "
                + ", ".join(existing_words[:120])
            )

        if populated:
            user_prompt = (
                f"Existing populated fields for Note Type \"{note_type_name}\" (Deck \"{deck_name or 'Default'}\"):\n"
                f"{json.dumps(populated, ensure_ascii=False, indent=2)}\n\n"
                f"Please fill the remaining fields {json.dumps(target_fields, ensure_ascii=False)} plus \"_image_query\" "
                f"(using {language} for meanings/translations) and return the complete JSON object."
            )
        else:
            user_prompt = (
                f"No fields were pre-filled. Pick 1 brand-new, high-value vocabulary word appropriate for "
                f"Deck \"{deck_name or note_type_name}\" that is not already in the deck, and populate all fields "
                f"{json.dumps(field_names, ensure_ascii=False)} plus \"_image_query\" in the exact style of the deck."
            )

        if str(extra_instructions or "").strip():
            user_prompt += f"\n\nAdditional context / sense guidance:\n{str(extra_instructions).strip()}"

        if cancel_check and cancel_check():
            raise InterruptedError(tr("err_oauth_cancelled"))

        raw_response = self.client.chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=True,
            provider=provider,
            model=model,
            timeout=timeout,
            cancel_check=cancel_check,
        )

        parsed = extract_json_payload(raw_response)
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            parsed = parsed[0]
        if not isinstance(parsed, dict):
            raise ValueError("AI did not return a JSON object for autofill_note_fields.")

        ai_filled = _normalize_card_dict(parsed, field_names)
        merged: Dict[str, str] = {}
        for f_name in field_names:
            orig_val = str(current_fields_dict.get(f_name) or "").strip()
            if orig_val and not overwrite_existing:
                merged[f_name] = orig_val
            else:
                merged[f_name] = ai_filled.get(f_name) or orig_val

        merged = _ensure_suggestion_and_examples(merged, field_names)

        if enrich_media:
            enriched = enrich_card_with_media(
                merged,
                field_names,
                deck_name=deck_name or note_type_name or "TOEIC",
                image_query=_extract_image_query(parsed),
            )
            if not overwrite_existing:
                for f_name in field_names:
                    orig_val = str(current_fields_dict.get(f_name) or "").strip()
                    if orig_val and f_name.strip().lower() in _DEDICATED_MEDIA_FIELD_NAMES:
                        enriched[f_name] = orig_val
            merged = enriched

        return merged


# Module-level convenience functions so callers can import either `CardGenerator` or direct functions
def generate_cards_batch(
    topic_or_text: str,
    note_type_name: str,
    field_names: List[str],
    count: int = 5,
    language: str = "English",
    extra_instructions: str = "",
    provider: Optional[str] = None,
    model: Optional[str] = None,
    deck_name: str = "",
    sample_notes: Optional[List[Dict[str, str]]] = None,
    existing_words: Optional[List[str]] = None,
    enrich_media: bool = True,
) -> List[Dict[str, str]]:
    return CardGenerator().generate_cards_batch(
        topic_or_text=topic_or_text,
        note_type_name=note_type_name,
        field_names=field_names,
        count=count,
        language=language,
        extra_instructions=extra_instructions,
        provider=provider,
        model=model,
        deck_name=deck_name,
        sample_notes=sample_notes,
        existing_words=existing_words,
        enrich_media=enrich_media,
    )


def autofill_note_fields(
    note_type_name: str,
    current_fields_dict: Dict[str, str],
    language: str = "English",
    provider: Optional[str] = None,
    model: Optional[str] = None,
    overwrite_existing: bool = False,
    deck_name: str = "",
    sample_notes: Optional[List[Dict[str, str]]] = None,
    existing_words: Optional[List[str]] = None,
    enrich_media: bool = True,
    extra_instructions: str = "",
) -> Dict[str, str]:
    return CardGenerator().autofill_note_fields(
        note_type_name=note_type_name,
        current_fields_dict=current_fields_dict,
        language=language,
        provider=provider,
        model=model,
        overwrite_existing=overwrite_existing,
        deck_name=deck_name,
        sample_notes=sample_notes,
        existing_words=existing_words,
        enrich_media=enrich_media,
        extra_instructions=extra_instructions,
    )


_LOOKUP_PREFIX_RE = re.compile(
    r"^(?:"
    r"nghĩa\s+của\s+từ|nghia\s+cua\s+tu|nghĩa\s+của|nghia\s+cua|từ\s+|tu\s+|"
    r"tra\s+từ|tra\s+tu|hỏi\s+nghĩa|hoi\s+nghia|giải\s+thích\s+từ|giải\s+thích|"
    r"what\s+does|what\s+is\s+the\s+meaning\s+of|meaning\s+of|define|explain|"
    r"how\s+to\s+use|difference\s+between"
    r")\s+",
    re.IGNORECASE,
)
_LOOKUP_SUFFIX_RE = re.compile(
    r"\s*(?:là\s+gì\??|la\s+gi\??|nghĩa\s+là\s+gì\??|mean\??|means\s+what\??|\?+)$",
    re.IGNORECASE,
)
_LOOKUP_FOLLOWUP_RE = re.compile(
    r"\b(more\s+examples?|another\s+example|synonym|antonym|difference|compare|"
    r"thêm\s+ví\s+dụ|ví\s+dụ\s+khác|phân\s+biệt|so\s+sánh|cách\s+dùng)\b",
    re.IGNORECASE,
)
_ANCHOR_TAG_RE = re.compile(r"<!--\s*anki_words\s*:\s*(\[.*?\])\s*-->", re.DOTALL)
_ACTION_TAG_RE = re.compile(r"<!--\s*anki_action\s*:\s*(\{.*?\})\s*-->", re.DOTALL)
_SLASH_CARD_CMD_RE = re.compile(r"^/(?:card|add|tao|create)\b(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
_IMPERATIVE_CREATE_RE = re.compile(
    r"^\s*(?:please\s+|anh\s+muốn\s+|giúp\s+anh\s+|hãy\s+)?"
    r"(?:tạo|làm|thêm|lưu|create|make|add|generate|save)"
    r"(?:\s+(?:giúp|cho\s+(?:anh|mình|tôi)|me|some))?"
    r"(?:\s+(\d{1,2}))?"
    r"\s+(?:thẻ(?:\s+từ\s+vựng|\s+mới)?|flashcard(?:s)?|card(?:s)?|note(?:s)?)\b(.*)$",
    re.IGNORECASE | re.DOTALL,
)
_QUESTION_INTERCEPT_RE = re.compile(
    r"(\?\s*$|^(?:tại\s+sao|vì\s+sao|cách\s+dùng|nghĩa\s+của|why|how\s+to|what\s+(?:is|does)|explain)\b)",
    re.IGNORECASE,
)


def build_meaning_lookup_system_prompt(
    card_language: str,
    deck_name: str = "",
    note_type_name: str = "",
    field_names: Optional[List[str]] = None,
    query_text: str = "",
    chinese_rules: Optional[Dict[str, bool]] = None,
    available_decks: Optional[List[str]] = None,
) -> str:
    """Build a concise, deck-aware dictionary, Q&A, and card-command system prompt for Chat Box."""
    lang = str(card_language or "English").strip() or "English"
    f_names = list(field_names or [])
    rules = chinese_rules or {}
    zh_enabled = bool(rules.get("chinese_auto_pinyin", True))
    hanviet_enabled = bool(rules.get("chinese_include_hanviet", True))

    is_zh = zh_enabled and is_chinese_context(
        deck_name=deck_name,
        note_type_name=note_type_name,
        text=query_text,
        language=lang,
        field_names=f_names,
    )
    tts_lang = "zh-CN" if is_zh else detect_tts_language(
        text=query_text,
        deck_name=deck_name,
        note_type_name=note_type_name,
        field_names=f_names,
    )

    extra_lang_block = ""
    if is_zh:
        hv_line = (
            "- Include **Sino-Vietnamese (Hán-Việt)** reading when relevant.\n"
            if (hanviet_enabled and "viet" in lang.lower())
            else ""
        )
        extra_lang_block = (
            "\nCHINESE LOOKUP RULES:\n"
            "- Show Simplified Hanzi + accurate Unicode tone-marked Pinyin (never numeric tones like `xue2`).\n"
            + hv_line
            + "- Include tone-marked Pinyin and translation for every Chinese example sentence.\n"
        )
    elif tts_lang == "en" and "toeic" in f"{deck_name} {note_type_name}".lower():
        extra_lang_block = (
            "\nTOEIC / BUSINESS ENGLISH RULES:\n"
            "- Include IPA pronunciation, business/workplace register, and common TOEIC collocations.\n"
        )
    elif tts_lang in ("ja", "ko", "fr", "de", "es", "it", "pt", "ru"):
        extra_lang_block = (
            f"\nTARGET LANGUAGE ({tts_lang.upper()}) RULES:\n"
            "- Show headword in native script + reading/IPA/romanization, and natural target-language examples.\n"
        )

    decks_hint = ""
    if available_decks:
        decks_sample = ", ".join(f'"{d}"' for d in available_decks[:30] if str(d).strip())
        if decks_sample:
            decks_hint = f"Available Decks: [{decks_sample}]\n"

    return (
        "You are a concise, accurate bilingual dictionary, language coach, and Anki flashcard assistant.\n"
        f"Active Deck: \"{deck_name or 'Default'}\" (Note Type: \"{note_type_name or 'Basic'}\")\n"
        + decks_hint
        + f"Explanation language: {lang}\n\n"
        "MODE 1 — VOCABULARY / GRAMMAR Q&A (default):\n"
        "When the user asks a meaning, nuance, pronunciation, grammar, or usage question:\n"
        "1. **Headword** `pronunciation/IPA/Pinyin` *(part of speech)*\n"
        f"2. **Meaning ({lang})**: concise numbered senses (1–3 max).\n"
        f"3. **Usage & Nuance ({lang})**: key collocations, register, or contrast with confusable words.\n"
        f"4. **Examples**: 2 short natural sentences + {lang} translations.\n"
        "- For follow-ups, answer directly and concisely.\n"
        "- Optionally append at the end: `<!--anki_words:[\"word\"]-->`.\n\n"
        "MODE 2 — FLASHCARD CREATION COMMANDS:\n"
        "ONLY when the user gives a direct imperative command to create/add/save Anki flashcards right now "
        "(e.g., 'tạo thẻ từ này', 'tạo flashcard allocate', 'tạo 3 thẻ về hợp đồng vào deck TOEIC', "
        "'save these words as cards', 'create 2 Chinese flashcards'):\n"
        "- Write ONE short confirmation line in the user's language.\n"
        "- Append EXACTLY ONE hidden JSON tag on the final line:\n"
        "  `<!--anki_action:{\"action\":\"create_cards\",\"source\":\"context|words|topic\",\"words\":[\"...\"],\"topic\":\"...\",\"count\":1,\"deck\":\"\"}-->`\n"
        "  Rules for the tag:\n"
        "  - `source`: `\"context\"` if saving the previously discussed word(s), `\"words\"` if specific word(s) are named, `\"topic\"` if generating N cards by topic.\n"
        "  - `count`: integer 1..20 (match requested count or len(words), default 1).\n"
        "  - `deck`: exact deck name if user specified a deck, otherwise `\"\"` (uses Active Deck).\n"
        "- NEVER emit `<!--anki_action:...-->` for questions about words, usage, or questions mentioning flashcards!"
        + extra_lang_block
    )


def extract_lookup_metadata_and_action(
    reply_text: str,
) -> Tuple[str, List[str], Optional[Dict[str, Any]]]:
    """Strip hidden `<!--anki_words:...-->` and `<!--anki_action:...-->` tags and return parsed payload."""
    text = str(reply_text or "")
    words: List[str] = []
    action: Optional[Dict[str, Any]] = None

    for m in _ANCHOR_TAG_RE.finditer(text):
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, list):
                words = [str(w).strip() for w in parsed if str(w).strip()]
        except Exception:
            pass
    text = _ANCHOR_TAG_RE.sub("", text)

    for m in _ACTION_TAG_RE.finditer(text):
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, dict) and str(parsed.get("action") or "").strip():
                action = parsed
        except Exception:
            pass
    text = _ACTION_TAG_RE.sub("", text).strip()
    return text, words, action


def strip_lookup_metadata_tags(reply_text: str) -> Tuple[str, List[str]]:
    """Strip hidden metadata tags from AI chat reply and return (visible_text, extracted_words)."""
    visible, words, _ = extract_lookup_metadata_and_action(reply_text)
    return visible, words


def resolve_target_deck_name(
    requested_deck: str,
    available_decks: List[str],
    fallback_deck: str,
) -> Tuple[Optional[str], List[str]]:
    """
    Resolve an explicit deck name against `available_decks` without creating typo ghost decks.
    Returns `(resolved_deck, suggestions)`. If `requested_deck` is empty, returns `(fallback_deck, [])`.
    """
    req = str(requested_deck or "").strip().strip("\"'")
    clean_decks = [str(d).strip() for d in (available_decks or []) if str(d).strip()]
    if not req:
        return (fallback_deck or (clean_decks[0] if clean_decks else "TOEIC"), [])

    for d in clean_decks:
        if d == req:
            return (d, [])
    req_low = req.lower()
    for d in clean_decks:
        if d.lower() == req_low:
            return (d, [])

    partial = [d for d in clean_decks if req_low in d.lower() or d.lower() in req_low]
    if len(partial) == 1:
        return (partial[0], [])
    if len(partial) > 1:
        return (None, partial[:5])

    req_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", req_low))
    scored: List[Tuple[int, str]] = []
    for d in clean_decks:
        d_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", d.lower()))
        overlap = len(req_tokens & d_tokens)
        if overlap > 0 or (len(req_low) >= 3 and d.lower().startswith(req_low[:3])):
            scored.append((overlap + (1 if d.lower().startswith(req_low[:3]) else 0), d))
    scored.sort(key=lambda x: -x[0])
    return (None, [d for _, d in scored[:5]] or clean_decks[:5])


def parse_slash_or_imperative_card_command(
    query: str,
    available_decks: Optional[List[str]] = None,
    fallback_term: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Parse explicit slash command (`/card ...`, `/add ...`) or clear imperative command fallback.
    Returns normalized action dict or None if `query` is a normal question.
    """
    raw = str(query or "").strip()
    if not raw:
        return None

    body = ""
    is_slash = False
    m_slash = _SLASH_CARD_CMD_RE.match(raw)
    if m_slash:
        is_slash = True
        body = str(m_slash.group(1) or "").strip()
    else:
        if _QUESTION_INTERCEPT_RE.search(raw):
            return None
        m_imp = _IMPERATIVE_CREATE_RE.match(raw)
        if not m_imp:
            return None
        cnt_str = m_imp.group(1)
        rest = str(m_imp.group(2) or "").strip()
        body = f"{cnt_str} {rest}".strip() if cnt_str else rest

    count = 1
    m_cnt = re.match(r"^(\d{1,2})\b(.*)$", body)
    if m_cnt:
        count = max(1, min(20, int(m_cnt.group(1))))
        body = str(m_cnt.group(2) or "").strip()

    deck_req = ""
    m_deck = re.search(
        r"\s+(?:vào|trong|cho|to|in|into)\s+(?:deck|bộ\s*thẻ)?\s*[\"']?([^\"']+?)[\"']?\s*$",
        body,
        re.IGNORECASE,
    )
    if m_deck:
        cand_deck = m_deck.group(1).strip()
        if available_decks:
            resolved, _ = resolve_target_deck_name(cand_deck, available_decks, "")
            if resolved:
                deck_req = resolved
                body = body[: m_deck.start()].strip()
            elif re.search(r"\b(?:deck|bộ\s*thẻ)\b", m_deck.group(0), re.IGNORECASE):
                deck_req = cand_deck
                body = body[: m_deck.start()].strip()
        elif re.search(r"\b(?:deck|bộ\s*thẻ)\b", m_deck.group(0), re.IGNORECASE):
            deck_req = cand_deck
            body = body[: m_deck.start()].strip()

    body_with_prep = body
    body = re.sub(
        r"^(?:cho\s+(?:từ|những\s+từ|các\s+từ)|với\s+từ|từ|for|about|on|về|chủ\s+đề)\s+",
        "",
        body,
        flags=re.IGNORECASE,
    ).strip(" \"'“”‘’.,!?;:")

    if not body or re.fullmatch(r"(?:này|đó|vừa\s*(?:hỏi|rồi|xong)|this|that|it|them)", body, re.IGNORECASE):
        words = [fallback_term] if fallback_term.strip() else []
        return {
            "action": "create_cards",
            "source": "context",
            "words": words,
            "topic": "",
            "count": max(1, len(words)) if words else count,
            "deck": deck_req,
            "is_slash": is_slash,
        }

    is_topic = bool(
        ("," not in body and re.search(r"\b(?:về|chủ\s+đề|topic|theme|about|hsk\s*\d|toeic|ielts)\b", body_with_prep, re.IGNORECASE))
        or (count > 1 and "," not in body)
    )
    if not is_topic and ("," in body or len(body.split()) <= 4):
        if "," in body:
            words = [w.strip(" \"'") for w in body.split(",") if w.strip(" \"'")]
        else:
            words = [body]
        return {
            "action": "create_cards",
            "source": "words",
            "words": words[:20],
            "topic": "",
            "count": max(1, min(20, len(words))),
            "deck": deck_req,
            "is_slash": is_slash,
        }

    return {
        "action": "create_cards",
        "source": "topic",
        "words": [],
        "topic": body,
        "count": count,
        "deck": deck_req,
        "is_slash": is_slash,
    }


def extract_card_headword(card: Dict[str, Any]) -> str:
    """Extract normalized display headword from a card dict."""
    if not isinstance(card, dict):
        return ""
    for k in ("Hanzi", "Target word", "Word", "Front", "Term", "Vocabulary"):
        val = card.get(k)
        if val and str(val).strip():
            return re.sub(r"<[^>]+>", "", str(val)).strip()
    for v in card.values():
        s = re.sub(r"<[^>]+>", "", str(v or "")).strip()
        if s and not s.startswith("[sound:") and not s.startswith("<img"):
            return s[:60]
    return ""


def generate_cards_from_chat_spec(
    card_gen: "CardGenerator",
    action_spec: Dict[str, Any],
    deck_name: str,
    note_type_name: str,
    field_names: List[str],
    language: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    sample_notes: Optional[List[Dict[str, str]]] = None,
    existing_words: Optional[List[str]] = None,
    context_note: str = "",
    cancel_check: Optional[Callable[[], bool]] = None,
) -> List[Dict[str, str]]:
    """
    Unified card-generation entrypoint shared by Chat Box, Side Dock, and Studio chat.
    Handles single-word autofill, explicit word list, and topic batch (clamped 1..20).
    """
    source = str(action_spec.get("source") or "words").strip().lower()
    raw_words = [
        str(w).strip() for w in (action_spec.get("words") or []) if str(w or "").strip()
    ]
    topic = str(action_spec.get("topic") or "").strip()
    count = max(1, min(20, int(action_spec.get("count") or len(raw_words) or 1)))
    timeout_sec = max(60, 30 + count * 5)

    extra = (
        f"Match the exact word sense and nuance explained in this lookup note:\n{context_note[:1000]}"
        if context_note and source in ("context", "words")
        else ""
    )

    if source in ("context", "words") and len(raw_words) == 1 and len(raw_words[0].split()) <= 4:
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
        seed[hw_key] = raw_words[0]
        card = card_gen.autofill_note_fields(
            note_type_name=note_type_name,
            current_fields_dict=seed,
            language=language,
            provider=provider,
            model=model,
            overwrite_existing=False,
            deck_name=deck_name,
            sample_notes=sample_notes,
            existing_words=existing_words,
            extra_instructions=extra,
            cancel_check=cancel_check,
            timeout=timeout_sec,
        )
        return [card] if card else []

    if raw_words:
        target_count = max(1, min(20, len(raw_words)))
        topic_prompt = "Create 1 flashcard for EACH of these exact target words (in order): " + ", ".join(
            raw_words[:20]
        )
        return card_gen.generate_cards_batch(
            topic_or_text=topic_prompt,
            note_type_name=note_type_name,
            field_names=field_names,
            count=target_count,
            language=language,
            extra_instructions=extra,
            provider=provider,
            model=model,
            deck_name=deck_name,
            sample_notes=sample_notes,
            existing_words=existing_words,
            cancel_check=cancel_check,
            timeout=timeout_sec,
        )

    batch_prompt = (
        topic
        if topic
        else f"Generate {count} high-value non-duplicate vocabulary cards for '{deck_name}'."
    )
    return card_gen.generate_cards_batch(
        topic_or_text=batch_prompt,
        note_type_name=note_type_name,
        field_names=field_names,
        count=count,
        language=language,
        extra_instructions=extra,
        provider=provider,
        model=model,
        deck_name=deck_name,
        sample_notes=sample_notes,
        existing_words=existing_words,
        cancel_check=cancel_check,
        timeout=timeout_sec,
    )


def get_all_deck_headwords(deck_name: str) -> List[str]:
    """Return normalized headwords for ALL notes in `deck_name` (unbounded duplicate guard)."""
    import urllib.request

    deck_clean = str(deck_name or "").strip()
    if not deck_clean:
        return []

    headword_candidates = (
        "hanzi",
        "target word",
        "word",
        "front",
        "term",
        "vocabulary",
        "vocab",
        "expression",
        "kanji",
        "text",
    )

    try:
        from aqt import mw as _mw
    except Exception:
        _mw = None

    seen: List[str] = []
    seen_low: set[str] = set()

    def _add_hw(val: str) -> None:
        clean = re.sub(r"<[^>]+>", "", str(val or "")).strip()
        low = clean.lower()
        if clean and low not in seen_low:
            seen_low.add(low)
            seen.append(clean)

    if _mw is not None and getattr(_mw, "col", None) is not None:
        try:
            nids = list(_mw.col.find_notes(f'deck:"{deck_clean}"'))
            for nid in nids:
                note = _mw.col.get_note(nid) if hasattr(_mw.col, "get_note") else _mw.col.getNote(nid)
                hw = ""
                for k in note.keys():
                    if str(k).strip().lower() in headword_candidates and str(note[k] or "").strip():
                        hw = str(note[k])
                        break
                if not hw:
                    for k in note.keys():
                        if str(note[k] or "").strip():
                            hw = str(note[k])
                            break
                _add_hw(hw)
            return seen
        except Exception:
            pass

    try:
        def _ac(action: str, params: Dict[str, Any]) -> Any:
            payload = json.dumps({"action": action, "version": 6, "params": params}).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0.1:8765",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("result")

        nids = _ac("findNotes", {"query": f'deck:"{deck_clean}"'}) or []
        for idx in range(0, len(nids), 200):
            info_list = _ac("notesInfo", {"notes": nids[idx : idx + 200]}) or []
            for info in info_list:
                if not isinstance(info, dict):
                    continue
                raw_fields = info.get("fields") or {}
                hw = ""
                for k, v_obj in raw_fields.items():
                    val_str = str(v_obj.get("value", "") if isinstance(v_obj, dict) else v_obj)
                    if str(k).strip().lower() in headword_candidates and val_str.strip():
                        hw = val_str
                        break
                if not hw:
                    for v_obj in raw_fields.values():
                        val_str = str(v_obj.get("value", "") if isinstance(v_obj, dict) else v_obj)
                        if val_str.strip():
                            hw = val_str
                            break
                _add_hw(hw)
        return seen
    except Exception:
        return seen


def extract_lookup_headword(
    chat_history: List[Dict[str, str]],
    fallback_query: str = "",
) -> str:
    """Extract the most likely target vocabulary word/phrase from a meaning-lookup chat exchange."""
    for msg in reversed(chat_history or []):
        if msg.get("role") == "assistant":
            _, tag_words = strip_lookup_metadata_tags(str(msg.get("content") or ""))
            if tag_words:
                return tag_words[0]
            break

    candidate_queries: List[str] = []
    for msg in reversed(chat_history or []):
        if msg.get("role") == "user":
            q = str(msg.get("content") or "").strip()
            if q:
                candidate_queries.append(q)
    if fallback_query and str(fallback_query).strip():
        candidate_queries.append(str(fallback_query).strip())

    for raw_q in candidate_queries:
        if _LOOKUP_FOLLOWUP_RE.search(raw_q) and len(candidate_queries) > 1:
            continue
        cleaned = _LOOKUP_PREFIX_RE.sub("", raw_q).strip()
        cleaned = _LOOKUP_SUFFIX_RE.sub("", cleaned).strip(" \"'“”‘’`.,!?;:")
        if cleaned and len(cleaned.split()) <= 6:
            return cleaned

    for msg in reversed(chat_history or []):
        if msg.get("role") == "assistant":
            visible, _ = strip_lookup_metadata_tags(str(msg.get("content") or ""))
            m = re.search(r"\*\*([^*]{1,48})\*\*|`([^`]{1,48})`", visible)
            if m:
                tok = (m.group(1) or m.group(2) or "").strip()
                if tok:
                    return tok
            break

    return str(fallback_query or "").strip()


def inspect_deck_context(deck_name: str, max_samples: int = 2) -> Dict[str, Any]:
    """
    Inspect an existing Anki deck (either directly via `mw.col` inside Anki or via
    AnkiConnect `http://127.0.0.1:8765` in standalone mode) to discover:
      - `note_type_name`: the dominant Note Type used by existing cards in `deck_name`
      - `field_names`: list of field names for that Note Type
      - `sample_notes`: up to `max_samples` existing cards `{field: value}` as few-shot examples
      - `existing_words`: list of existing vocabulary headwords in the deck to prevent duplicates
      - `tags`: common tags used in the deck
      - `total_notes`: total number of notes in the deck
    """
    import urllib.request

    result: Dict[str, Any] = {
        "deck_name": deck_name,
        "note_type_name": "",
        "field_names": [],
        "sample_notes": [],
        "existing_words": [],
        "tags": [],
        "total_notes": 0,
    }
    if not deck_name or not str(deck_name).strip():
        return result

    deck_clean = str(deck_name).strip()
    headword_candidates = (
        "hanzi",
        "target word",
        "word",
        "front",
        "term",
        "vocabulary",
        "vocab",
        "expression",
        "kanji",
        "text",
    )

    try:
        from aqt import mw as _mw
    except Exception:
        _mw = None

    # 1. Inside Anki via mw.col
    if _mw is not None and getattr(_mw, "col", None) is not None:
        try:
            query = f'deck:"{deck_clean}"'
            nids = list(_mw.col.find_notes(query))
            result["total_notes"] = len(nids)
            if not nids:
                return result

            sample_notes: List[Dict[str, str]] = []
            existing_words: List[str] = []
            tags_seen: List[str] = []
            note_type_name = ""
            field_names: List[str] = []

            for idx, nid in enumerate(nids[:150]):
                note = _mw.col.get_note(nid) if hasattr(_mw.col, "get_note") else _mw.col.getNote(nid)
                if idx == 0:
                    nt = note.note_type() if hasattr(note, "note_type") else note.model()
                    if isinstance(nt, dict):
                        note_type_name = str(nt.get("name") or "")
                        field_names = [str(f.get("name", "")) for f in nt.get("flds", [])]
                f_map: Dict[str, str] = {}
                for k in note.keys():
                    f_map[str(k)] = str(note[k] or "")
                if len(sample_notes) < max_samples:
                    sample_notes.append(f_map)

                for t in getattr(note, "tags", []) or []:
                    if t not in tags_seen:
                        tags_seen.append(str(t))

                # Extract headword for deduplication
                hw = ""
                for k, v in f_map.items():
                    if k.strip().lower() in headword_candidates and v.strip():
                        hw = re.sub(r"<[^>]+>", "", v).strip()
                        break
                if not hw and f_map:
                    first_val = next((v for v in f_map.values() if v.strip()), "")
                    hw = re.sub(r"<[^>]+>", "", first_val).strip()[:40]
                if hw and hw not in existing_words:
                    existing_words.append(hw)

            result["note_type_name"] = note_type_name
            result["field_names"] = field_names
            result["sample_notes"] = sample_notes
            result["existing_words"] = existing_words
            result["tags"] = tags_seen[:5]
            return result
        except Exception:
            pass

    # 2. Standalone / Fallback via AnkiConnect (http://127.0.0.1:8765)
    try:
        def _ac(action: str, params: Dict[str, Any]) -> Any:
            payload = json.dumps({"action": action, "version": 6, "params": params}).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0.1:8765",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("result")

        nids = _ac("findNotes", {"query": f'deck:"{deck_clean}"'}) or []
        result["total_notes"] = len(nids)
        if not nids:
            return result

        info_list = _ac("notesInfo", {"notes": nids[:100]}) or []
        sample_notes = []
        existing_words = []
        tags_seen = []
        note_type_name = ""
        field_names = []

        for idx, info in enumerate(info_list):
            if not isinstance(info, dict):
                continue
            if idx == 0:
                note_type_name = str(info.get("modelName") or "")
            raw_fields = info.get("fields") or {}
            f_map = {}
            for k, v_obj in raw_fields.items():
                val_str = str(v_obj.get("value", "") if isinstance(v_obj, dict) else v_obj)
                f_map[str(k)] = val_str
            if idx == 0:
                field_names = list(f_map.keys())
            if len(sample_notes) < max_samples:
                sample_notes.append(f_map)

            for t in info.get("tags") or []:
                if t and t not in tags_seen:
                    tags_seen.append(str(t))

            hw = ""
            for k, v in f_map.items():
                if k.strip().lower() in headword_candidates and v.strip():
                    hw = re.sub(r"<[^>]+>", "", v).strip()
                    break
            if not hw and f_map:
                first_val = next((v for v in f_map.values() if v.strip()), "")
                hw = re.sub(r"<[^>]+>", "", first_val).strip()[:40]
            if hw and hw not in existing_words:
                existing_words.append(hw)

        result["note_type_name"] = note_type_name
        result["field_names"] = field_names
        result["sample_notes"] = sample_notes
        result["existing_words"] = existing_words
        result["tags"] = tags_seen[:5]
    except Exception:
        pass

    return result
