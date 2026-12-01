# -*- coding: utf-8 -*-
"""
Configuration Manager for Anki AI Supporter.
Seamlessly reads/writes config inside Anki (mw.addonManager) with standalone JSON fallback
(user_files/config.json) so it works identically inside Anki Desktop and standalone CLI tests.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, List, Optional

ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_PATH = os.path.join(ADDON_DIR, "config.json")
USER_FILES_DIR = os.path.join(ADDON_DIR, "user_files")
USER_CONFIG_PATH = os.path.join(USER_FILES_DIR, "config.json")

VALID_PROVIDERS = ("antigravity_oauth", "codex_oauth", "custom_base_url")
VALID_UI_LANGUAGES = ("en", "vi", "zh", "ja", "ko", "es", "fr", "de")
DEFAULT_UI_LANGUAGE = "en"
DEFAULT_ANTIGRAVITY_MODEL = "gemini-4-hydrogen-sonar-high"

DEFAULT_CARD_RULES: Dict[str, bool] = {
    "include_image": True,
    "include_example": True,
    "include_audio": True,
    "include_example_audio": True,
    "auto_apply_on_new_deck": True,
    "chinese_auto_pinyin": True,
    "chinese_include_hanviet": True,
}

FALLBACK_DEFAULT_CONFIG: Dict[str, Any] = {
    "provider": "antigravity_oauth",
    "active_provider": "antigravity_oauth",
    "model": DEFAULT_ANTIGRAVITY_MODEL,
    "active_model": DEFAULT_ANTIGRAVITY_MODEL,
    "active_account_id": "auto_rotate",
    "antigravity_account_id": "auto",
    "codex_account_id": "auto",
    "provider_models": {
        "antigravity_oauth": DEFAULT_ANTIGRAVITY_MODEL,
        "codex_oauth": "",
        "custom_base_url": "",
    },
    "provider_fetched_models": {
        "antigravity_oauth": [],
        "codex_oauth": [],
        "custom_base_url": [],
    },
    "default_card_rules": copy.deepcopy(DEFAULT_CARD_RULES),
    "custom_base_url": "http://localhost:50298/v1",
    "base_url": "http://localhost:50298/v1",
    "custom_api_key": "",
    "api_key": "",
    "antigravity_client_id": "",
    "antigravity_client_secret": "",
    "antigravity_oauth_broker_url": "",
    "codex_client_id": "",
    "codex_base_url": "http://localhost:50298/v1",
    "ui_language": DEFAULT_UI_LANGUAGE,
    "temperature": 0.3,
    "language": "English",
    "default_language": "English",
    "default_card_count": 5,
    "auto_rotate_accounts": True,
    "request_timeout_sec": 60,
    "recent_models": [],
}


def _is_legacy_fake_model(model_name: Any) -> bool:
    """Return True if `model_name` is a legacy placeholder string (-sol / -astra)."""
    s = str(model_name or "").strip().lower()
    if not s:
        return False
    return "-sol" in s or "-astra" in s


def _sanitize_model_list(raw_models: Any) -> List[str]:
    """Deduplicate and remove empty or legacy fake model names."""
    if not isinstance(raw_models, list):
        return []
    cleaned: List[str] = []
    for item in raw_models:
        m = str(item or "").strip()
        if m and not _is_legacy_fake_model(m) and m not in cleaned:
            cleaned.append(m)
    return cleaned


def _get_anki_mw() -> Any:
    """Return aqt.mw if running inside an active Anki instance, else None."""
    try:
        import aqt  # type: ignore

        mw = getattr(aqt, "mw", None)
        if mw is not None and getattr(mw, "addonManager", None) is not None:
            return mw
    except Exception:
        pass
    return None


class ConfigManager:
    """Unified configuration manager supporting both class-level and instance-level calls."""

    _cache: Optional[Dict[str, Any]] = None

    def __init__(self, config_path: Optional[str] = None) -> None:
        self._custom_path = config_path

    @classmethod
    def _load_default_config(cls) -> Dict[str, Any]:
        cfg = copy.deepcopy(FALLBACK_DEFAULT_CONFIG)
        if os.path.exists(DEFAULT_CONFIG_PATH):
            try:
                with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    cfg.update(loaded)
            except Exception:
                pass
        return cfg

    @classmethod
    def _normalize_config_dict(cls, cfg: Dict[str, Any]) -> Dict[str, Any]:
        # 1. Normalize provider_fetched_models
        raw_fetched = cfg.get("provider_fetched_models")
        normalized_fetched: Dict[str, List[str]] = {
            p: [] for p in VALID_PROVIDERS
        }
        if isinstance(raw_fetched, dict):
            for prov_key, m_list in raw_fetched.items():
                normalized_fetched[str(prov_key)] = _sanitize_model_list(m_list)
        cfg["provider_fetched_models"] = normalized_fetched

        # 2. Normalize provider_models (strip legacy fake models)
        raw_prov_models = cfg.get("provider_models")
        normalized_prov_models: Dict[str, str] = {p: "" for p in VALID_PROVIDERS}
        if isinstance(raw_prov_models, dict):
            for prov_key, m_val in raw_prov_models.items():
                m_str = str(m_val or "").strip()
                if m_str and not _is_legacy_fake_model(m_str):
                    normalized_prov_models[str(prov_key)] = m_str
                else:
                    cached_for_prov = normalized_fetched.get(str(prov_key), [])
                    normalized_prov_models[str(prov_key)] = cached_for_prov[0] if cached_for_prov else ""
        cfg["provider_models"] = normalized_prov_models

        # 3. Normalize active model / model
        active_prov = str(cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth").strip()
        if active_prov not in VALID_PROVIDERS:
            active_prov = "antigravity_oauth"
        for key in ("model", "active_model"):
            val = str(cfg.get(key) or "").strip()
            if _is_legacy_fake_model(val):
                fallback_list = normalized_fetched.get(active_prov, [])
                cfg[key] = normalized_prov_models.get(active_prov) or (
                    fallback_list[0] if fallback_list else ""
                )

        # 4. Normalize recent_models
        cfg["recent_models"] = _sanitize_model_list(cfg.get("recent_models"))

        # 5. Normalize default_card_rules
        raw_rules = cfg.get("default_card_rules")
        merged_rules = dict(DEFAULT_CARD_RULES)
        if isinstance(raw_rules, dict):
            for rk, rv in raw_rules.items():
                if rk in DEFAULT_CARD_RULES or isinstance(rv, bool):
                    merged_rules[str(rk)] = bool(rv)
        cfg["default_card_rules"] = merged_rules

        # 6. Normalize ui_language (default 'en')
        raw_ui = str(cfg.get("ui_language") or DEFAULT_UI_LANGUAGE).strip().lower().replace("_", "-")
        base_ui = raw_ui.split("-", 1)[0]
        cfg["ui_language"] = base_ui if base_ui in VALID_UI_LANGUAGES else DEFAULT_UI_LANGUAGE

        if not str(cfg.get("language") or "").strip():
            cfg["language"] = str(cfg.get("default_language") or "English")
        if not str(cfg.get("default_language") or "").strip():
            cfg["default_language"] = str(cfg.get("language") or "English")
        return cfg

    @classmethod
    def get_config(cls, force_reload: bool = False) -> Dict[str, Any]:
        if cls._cache is not None and not force_reload:
            return copy.deepcopy(cls._cache)

        cfg = cls._load_default_config()

        # 1. Load from user_files/config.json if present
        if os.path.exists(USER_CONFIG_PATH):
            try:
                with open(USER_CONFIG_PATH, "r", encoding="utf-8") as f:
                    user_cfg = json.load(f)
                if isinstance(user_cfg, dict):
                    cfg.update(user_cfg)
            except Exception:
                pass

        # 2. Load from Anki addonManager if inside Anki
        # Never let empty strings in Anki meta.json clobber non-empty credentials from user_files/config.json
        mw = _get_anki_mw()
        if mw is not None:
            try:
                addon_name = __name__.split(".")[0]
                anki_cfg = mw.addonManager.getConfig(addon_name)
                if isinstance(anki_cfg, dict):
                    credential_keys = {
                        "antigravity_client_id",
                        "antigravity_client_secret",
                        "antigravity_oauth_broker_url",
                        "codex_client_id",
                        "custom_api_key",
                        "api_key",
                    }
                    for k, v in anki_cfg.items():
                        if k in credential_keys and not str(v or "").strip() and str(cfg.get(k) or "").strip():
                            continue
                        cfg[k] = v
            except Exception:
                pass

        cfg = cls._normalize_config_dict(cfg)
        cls._cache = copy.deepcopy(cfg)
        return copy.deepcopy(cfg)

    @classmethod
    def save_config(cls, new_config: Dict[str, Any]) -> Dict[str, Any]:
        cfg = cls._load_default_config()
        if cls._cache:
            cfg.update(cls._cache)
        if isinstance(new_config, dict):
            cfg.update(new_config)

        cfg = cls._normalize_config_dict(cfg)
        cls._cache = copy.deepcopy(cfg)

        # 1. Always persist to user_files/config.json for standalone & reliable persistence
        try:
            os.makedirs(USER_FILES_DIR, exist_ok=True)
            with open(USER_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

        # 2. Also persist via Anki's addonManager if running inside Anki
        mw = _get_anki_mw()
        if mw is not None:
            try:
                addon_name = __name__.split(".")[0]
                mw.addonManager.writeConfig(addon_name, cfg)
            except Exception:
                pass

        return copy.deepcopy(cfg)

    @classmethod
    def load(cls) -> Dict[str, Any]:
        return cls.get_config()

    @classmethod
    def save(cls, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if cfg is None:
            cfg = cls.get_config()
        return cls.save_config(cfg)

    @classmethod
    def get(cls, key: str, default: Any = None) -> Any:
        cfg = cls.get_config()
        return cfg.get(key, default)

    @classmethod
    def set(cls, key: str, value: Any) -> Dict[str, Any]:
        cfg = cls.get_config()
        cfg[key] = value
        return cls.save_config(cfg)

    @classmethod
    def update(cls, updates: Dict[str, Any]) -> Dict[str, Any]:
        cfg = cls.get_config()
        if isinstance(updates, dict):
            cfg.update(updates)
            # Keep aliased keys synchronized
            if "provider" in updates and "active_provider" not in updates:
                cfg["active_provider"] = updates["provider"]
            elif "active_provider" in updates and "provider" not in updates:
                cfg["provider"] = updates["active_provider"]
            if "model" in updates and "active_model" not in updates:
                cfg["active_model"] = updates["model"]
            elif "active_model" in updates and "model" not in updates:
                cfg["model"] = updates["active_model"]
        return cls.save_config(cfg)

    @classmethod
    def update_config(cls, updates: Dict[str, Any]) -> Dict[str, Any]:
        return cls.update(updates)

    # --- Provider, Cached Models & Default Card Rule Helpers ---

    @classmethod
    def get_ui_language(cls) -> str:
        """Return configured UI language code (default: 'en')."""
        cfg = cls.get_config()
        raw = str(cfg.get("ui_language") or DEFAULT_UI_LANGUAGE).strip().lower().replace("_", "-")
        base = raw.split("-", 1)[0]
        return base if base in VALID_UI_LANGUAGES else DEFAULT_UI_LANGUAGE

    @classmethod
    def set_ui_language(cls, lang: str) -> str:
        """Persist UI language code ('en', 'vi', 'zh', 'ja', 'ko', 'es', 'fr', 'de')."""
        raw = str(lang or DEFAULT_UI_LANGUAGE).strip().lower().replace("_", "-")
        base = raw.split("-", 1)[0]
        clean = base if base in VALID_UI_LANGUAGES else DEFAULT_UI_LANGUAGE
        cls.update({"ui_language": clean})
        return clean

    @classmethod
    def get_card_language(cls) -> str:
        """Return configured card meaning/explanation language (default: 'English')."""
        cfg = cls.get_config()
        lang = str(cfg.get("language") or cfg.get("default_language") or "English").strip()
        return lang or "English"

    @classmethod
    def get_provider(cls) -> str:
        cfg = cls.get_config()
        provider = str(cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth").strip()
        if provider not in VALID_PROVIDERS:
            provider = "antigravity_oauth"
        return provider

    @classmethod
    def set_provider(cls, provider: str) -> Dict[str, Any]:
        provider = str(provider).strip()
        if provider not in VALID_PROVIDERS:
            provider = "antigravity_oauth"
        cfg = cls.get_config()
        cfg["active_provider"] = provider
        cfg["provider"] = provider
        provider_models = cfg.get("provider_models", {})
        prov_m = ""
        if isinstance(provider_models, dict):
            prov_m = str(provider_models.get(provider) or "").strip()
        if _is_legacy_fake_model(prov_m):
            prov_m = ""
        if not prov_m:
            cached = _sanitize_model_list(
                (cfg.get("provider_fetched_models") or {}).get(provider, [])
            )
            prov_m = cached[0] if cached else ""
        cfg["active_model"] = prov_m
        cfg["model"] = prov_m
        return cls.save_config(cfg)

    @classmethod
    def get_cached_models(cls, provider: Optional[str] = None) -> List[str]:
        """Return cached fetched models for `provider`, filtering out any legacy fake names."""
        cfg = cls.get_config()
        target_provider = str(
            provider or cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth"
        ).strip()
        fetched_map = cfg.get("provider_fetched_models", {})
        if not isinstance(fetched_map, dict):
            return []
        return _sanitize_model_list(fetched_map.get(target_provider, []))

    @classmethod
    def set_cached_models(cls, provider: str, models: List[str]) -> List[str]:
        """
        Persist live-fetched model IDs for `provider`.
        If the saved model for `provider` (or active model when `provider` is active)
        is empty or a legacy fake name, automatically promote `models[0]`.
        """
        target_provider = str(provider or cls.get_provider()).strip()
        clean_models = _sanitize_model_list(models)
        cfg = cls.get_config()

        if not isinstance(cfg.get("provider_fetched_models"), dict):
            cfg["provider_fetched_models"] = {p: [] for p in VALID_PROVIDERS}
        cfg["provider_fetched_models"][target_provider] = list(clean_models)

        if not isinstance(cfg.get("provider_models"), dict):
            cfg["provider_models"] = {p: "" for p in VALID_PROVIDERS}
        cur_prov_model = str(cfg["provider_models"].get(target_provider) or "").strip()
        if (not cur_prov_model or _is_legacy_fake_model(cur_prov_model)) and clean_models:
            cfg["provider_models"][target_provider] = clean_models[0]

        active_prov = str(
            cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth"
        ).strip()
        if target_provider == active_prov:
            cur_active = str(cfg.get("active_model") or cfg.get("model") or "").strip()
            if (not cur_active or _is_legacy_fake_model(cur_active)) and clean_models:
                cfg["active_model"] = clean_models[0]
                cfg["model"] = clean_models[0]

        cls.save_config(cfg)
        return list(clean_models)

    @classmethod
    def get_default_card_rules(cls) -> Dict[str, bool]:
        """Return default card/deck enrichment rules (Image + Example + Voice)."""
        cfg = cls.get_config()
        raw = cfg.get("default_card_rules")
        rules = dict(DEFAULT_CARD_RULES)
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k in DEFAULT_CARD_RULES or isinstance(v, bool):
                    rules[str(k)] = bool(v)
        return rules

    @classmethod
    def set_default_card_rules(cls, rules: Dict[str, Any]) -> Dict[str, Any]:
        """Persist updated default card/deck enrichment rules."""
        cfg = cls.get_config()
        merged = cls.get_default_card_rules()
        if isinstance(rules, dict):
            for k, v in rules.items():
                if k in DEFAULT_CARD_RULES or isinstance(v, bool):
                    merged[str(k)] = bool(v)
        cfg["default_card_rules"] = dict(merged)
        cls.save_config(cfg)
        return dict(merged)

    @classmethod
    def get_model(cls, provider: Optional[str] = None) -> str:
        cfg = cls.get_config()
        active_prov = str(
            cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth"
        ).strip()
        target_provider = str(provider or active_prov).strip()
        provider_models = cfg.get("provider_models", {})

        candidate = ""
        if provider is not None:
            if isinstance(provider_models, dict):
                candidate = str(provider_models.get(target_provider) or "").strip()
            if (not candidate or _is_legacy_fake_model(candidate)) and target_provider == active_prov:
                candidate = str(cfg.get("active_model") or cfg.get("model") or "").strip()
        else:
            candidate = str(cfg.get("active_model") or cfg.get("model") or "").strip()
            if (not candidate or _is_legacy_fake_model(candidate)) and isinstance(provider_models, dict):
                candidate = str(provider_models.get(target_provider) or "").strip()

        if candidate and not _is_legacy_fake_model(candidate):
            return candidate

        cached = cls.get_cached_models(target_provider)
        if cached:
            return cached[0]
        return ""

    @classmethod
    def set_model(cls, model: str, provider: Optional[str] = None) -> Dict[str, Any]:
        model = str(model or "").strip()
        if not model or _is_legacy_fake_model(model):
            return cls.get_config()
        cfg = cls.get_config()
        active_prov = str(
            cfg.get("active_provider") or cfg.get("provider") or "antigravity_oauth"
        ).strip()
        target_provider = str(provider or active_prov).strip()
        if provider is None or target_provider == active_prov:
            cfg["active_model"] = model
            cfg["model"] = model
        if not isinstance(cfg.get("provider_models"), dict):
            cfg["provider_models"] = {}
        cfg["provider_models"][target_provider] = model

        recent = _sanitize_model_list(cfg.get("recent_models", []))
        if model in recent:
            recent.remove(model)
        recent.insert(0, model)
        cfg["recent_models"] = recent[:25]
        return cls.save_config(cfg)

    @classmethod
    def get_active_account_id(cls) -> str:
        return str(cls.get("active_account_id", "auto_rotate")).strip() or "auto_rotate"

    @classmethod
    def set_active_account_id(cls, account_id: str) -> Dict[str, Any]:
        return cls.set("active_account_id", str(account_id).strip() or "auto_rotate")

    @classmethod
    def get_custom_base_url(cls) -> str:
        url = str(cls.get("custom_base_url", "http://localhost:50298/v1")).strip()
        return url.rstrip("/") if url else "http://localhost:50298/v1"

    @classmethod
    def set_custom_base_url(cls, url: str) -> Dict[str, Any]:
        return cls.set("custom_base_url", str(url).strip().rstrip("/"))

    @classmethod
    def get_custom_api_key(cls) -> str:
        return str(cls.get("custom_api_key", "")).strip()

    @classmethod
    def set_custom_api_key(cls, api_key: str) -> Dict[str, Any]:
        return cls.set("custom_api_key", str(api_key).strip())

    @classmethod
    def get_temperature(cls) -> float:
        try:
            val = float(cls.get("temperature", 0.4))
            return max(0.0, min(2.0, val))
        except Exception:
            return 0.4

    @classmethod
    def set_temperature(cls, temperature: float) -> Dict[str, Any]:
        try:
            val = max(0.0, min(2.0, float(temperature)))
        except Exception:
            val = 0.4
        return cls.set("temperature", val)

    @classmethod
    def get_recent_models(cls) -> List[str]:
        return _sanitize_model_list(cls.get("recent_models", []))

    @classmethod
    def add_recent_model(cls, model: str) -> List[str]:
        model = str(model or "").strip()
        if not model or _is_legacy_fake_model(model):
            return cls.get_recent_models()
        cfg = cls.get_config()
        recent = _sanitize_model_list(cfg.get("recent_models", []))
        if model in recent:
            recent.remove(model)
        recent.insert(0, model)
        cfg["recent_models"] = recent[:25]
        cls.save_config(cfg)
        return list(cfg["recent_models"])

    # Instance-level properties for flexible usage
    @property
    def active_provider(self) -> str:
        return self.get_provider()

    @active_provider.setter
    def active_provider(self, value: str) -> None:
        self.set_provider(value)

    @property
    def active_model(self) -> str:
        return self.get_model()

    @active_model.setter
    def active_model(self, value: str) -> None:
        self.set_model(value)

    @property
    def active_account_id(self) -> str:
        return self.get_active_account_id()

    @active_account_id.setter
    def active_account_id(self, value: str) -> None:
        self.set_active_account_id(value)
