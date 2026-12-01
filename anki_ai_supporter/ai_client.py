# -*- coding: utf-8 -*-
"""
Unified AI Client for Anki AI Supporter.
Zero external dependencies — uses only Python standard library (urllib.request, json, ssl, socket).
Supports 3 strictly isolated connection modes:
  1. antigravity_oauth : Google Cloud Code / Antigravity v1internal endpoints using ONLY the add-on's isolated OAuth vault (`user_files/oauth_vault.json`)
  2. codex_oauth       : ChatGPT Codex backend (`https://chatgpt.com/backend-api/codex`) using ONLY the add-on's isolated Codex OAuth token
  3. custom_base_url   : Any OpenAI-compatible `/chat/completions`, `/responses`, or `/models` endpoint using ONLY the add-on's configured Base URL & API Key
"""

from __future__ import annotations

import concurrent.futures
import json
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .config_manager import ConfigManager, _is_legacy_fake_model
from .i18n import get_provider_display_name, tr
from .oauth_providers import OAuthManager

CLOUDCODE_ENDPOINTS: List[str] = [
    "https://cloudcode-pa.googleapis.com/v1internal:generateContent",
    "https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:generateContent",
]

CLOUDCODE_MODELS_ENDPOINTS: List[str] = [
    "https://cloudcode-pa.googleapis.com/v1internal:fetchAvailableModels",
    "https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:fetchAvailableModels",
]

DEFAULT_ANTIGRAVITY_MODEL = "gemini-4-hydrogen-sonar-high"
HYDROGEN_BASE_MODEL = "gemini-4-hydrogen-sonar"
HYDROGEN_EFFORT_VARIANTS: Dict[str, Tuple[str, str]] = {
    "gemini-4-hydrogen-sonar-high": (HYDROGEN_BASE_MODEL, "HIGH"),
    "gemini-4-hydrogen-sonar-medium": (HYDROGEN_BASE_MODEL, "MEDIUM"),
    "gemini-4-hydrogen-sonar-low": (HYDROGEN_BASE_MODEL, "LOW"),
}
DAILY_CLOUDCODE_HOST = "daily-cloudcode-pa.sandbox.googleapis.com"

CODEX_MODELS_ENDPOINTS: List[str] = [
    "https://chatgpt.com/backend-api/codex/models?client_version=0.1.0",
    "https://chatgpt.com/backend-api/models",
    "https://api.openai.com/v1/models",
]


class ConnectionResult(dict):
    """
    Hybrid return value for test_connection() that works as:
      - dict check:      `isinstance(res, dict)`, `res.get("ok")`, `res.get("message")`, `res.get("error")`
      - tuple unpacking: `ok, msg = client.test_connection()`
      - attributes:      `res.ok`, `res.message`
      - boolean check:   `if client.test_connection():`
    """

    def __init__(
        self,
        ok: bool,
        message: str,
        provider: str = "",
        model: str = "",
        error: str = "",
    ) -> None:
        super().__init__(
            ok=bool(ok),
            success=bool(ok),
            message=str(message),
            response=str(message),
            error=str(error or ("" if ok else message)),
            status="ok" if ok else "error",
            provider=provider,
            model=model,
        )
        self.ok = bool(ok)
        self.message = str(message)
        self.provider = provider
        self.model = model
        self.error = str(error or ("" if ok else message))

    def __iter__(self):
        yield self.ok
        yield self.message

    def __bool__(self) -> bool:
        return self.ok

    def __str__(self) -> str:
        return self.message


def _ssl_ctx() -> ssl.SSLContext:
    return ssl.create_default_context()


def _fast_prepare_url(url: str, probe_timeout: float = 0.25) -> str:
    """
    Eliminate the Windows 2.1s-4.1s `[::1]` localhost SYN freeze:
    - When hostname is `localhost`, `127.0.0.1`, or `::1`, probe `127.0.0.1` first
      (then `::1` for `localhost` if IPv4 is refused).
    - Rewrite `localhost` -> `127.0.0.1` when IPv4 succeeds so `urllib` connects in ~1ms.
    - Raise `ConnectionRefusedError` in <0.3s when neither loopback address accepts TCP.
    """
    raw_url = str(url or "").strip()
    if not raw_url:
        return raw_url

    parsed = urllib.parse.urlsplit(raw_url)
    host = (parsed.hostname or "").strip().lower()
    if host not in ("localhost", "127.0.0.1", "::1"):
        return raw_url

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    if host == "::1":
        candidates = [("::1", port)]
    elif host == "127.0.0.1":
        candidates = [("127.0.0.1", port)]
    else:
        candidates = [("127.0.0.1", port), ("::1", port)]

    per_try = max(0.05, float(probe_timeout) / max(1, len(candidates)))
    for target_ip, target_port in candidates:
        try:
            with socket.create_connection((target_ip, target_port), timeout=per_try):
                if host == "localhost" and target_ip == "127.0.0.1":
                    userinfo = ""
                    if parsed.username:
                        userinfo = parsed.username
                        if parsed.password:
                            userinfo += f":{parsed.password}"
                        userinfo += "@"
                    new_netloc = f"{userinfo}127.0.0.1"
                    if parsed.port:
                        new_netloc += f":{parsed.port}"
                    return urllib.parse.urlunsplit(
                        (parsed.scheme, new_netloc, parsed.path, parsed.query, parsed.fragment)
                    )
                return raw_url
        except OSError:
            continue

    raise ConnectionRefusedError(
        tr("err_local_server_refused", host=parsed.hostname, port=port)
    )


def _http_json_request(
    url: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 60,
) -> Tuple[int, Dict[str, Any], str]:
    """Perform an HTTP request using urllib.request and return (status_code, parsed_json, raw_text)."""
    prepared_url = _fast_prepare_url(url)

    req_hdrs = {
        "Accept": "application/json",
        "User-Agent": "AnkiAISupporter/2.1 (Python-urllib; IsolatedOAuth)",
    }
    if headers:
        req_hdrs.update(headers)

    data_bytes: Optional[bytes] = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_hdrs.setdefault("Content-Type", "application/json; charset=utf-8")

    req = urllib.request.Request(prepared_url, data=data_bytes, headers=req_hdrs, method=method)
    ctx = _ssl_ctx() if prepared_url.lower().startswith("https://") else None

    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = int(getattr(resp, "status", 200))
            raw_text = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw_text) if raw_text.strip() else {}
            except Exception:
                parsed = {}
            return status, parsed if isinstance(parsed, dict) else {"data": parsed}, raw_text
    except urllib.error.HTTPError as e:
        status = int(e.code)
        try:
            err_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            err_body = str(e)
        try:
            parsed_err = json.loads(err_body) if err_body.strip() else {}
        except Exception:
            parsed_err = {}
        return status, parsed_err if isinstance(parsed_err, dict) else {}, err_body


def _extract_text_from_openai_or_responses(data: Dict[str, Any], raw_text: str = "") -> str:
    """Extract assistant text from either OpenAI /chat/completions, /responses, or SSE stream body."""
    if not isinstance(data, dict):
        data = {}

    # 1. Standard /v1/chat/completions
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            msg = first.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                return msg["content"].strip()
            if isinstance(first.get("text"), str):
                return first["text"].strip()

    # 2. OpenAI / Codex /v1/responses top-level output_text
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()

    # 3. OpenAI / Codex /v1/responses output array
    output = data.get("output")
    if isinstance(output, list):
        chunks: List[str] = []
        for item in output:
            if not isinstance(item, dict):
                continue
            content_list = item.get("content")
            if isinstance(content_list, list):
                for part in content_list:
                    if isinstance(part, dict):
                        txt = part.get("text") or part.get("output_text")
                        if isinstance(txt, str) and txt:
                            chunks.append(txt)
            elif isinstance(item.get("text"), str):
                chunks.append(item["text"])
        if chunks:
            return "\n".join(chunks).strip()

    # 4. Gemini / Cloud Code candidates response
    inner_resp = data.get("response") if isinstance(data.get("response"), dict) else data
    candidates = inner_resp.get("candidates") if isinstance(inner_resp, dict) else None
    if isinstance(candidates, list) and candidates:
        cand0 = candidates[0]
        if isinstance(cand0, dict):
            content = cand0.get("content")
            if isinstance(content, dict) and isinstance(content.get("parts"), list):
                parts_text: List[str] = []
                for p in content["parts"]:
                    if isinstance(p, dict) and not p.get("thought", False) and isinstance(p.get("text"), str):
                        parts_text.append(p["text"])
                if not parts_text:
                    for p in content["parts"]:
                        if isinstance(p, dict) and isinstance(p.get("text"), str):
                            parts_text.append(p["text"])
                if parts_text:
                    return "\n".join(parts_text).strip()

    # 5. If the server returned SSE lines (data: {...}), parse delta/text chunks or surface SSE errors
    if raw_text and "data:" in raw_text:
        sse_chunks: List[str] = []
        sse_error: str = ""
        for line in raw_text.splitlines():
            s = line.strip()
            if not s.startswith("data:"):
                continue
            payload_str = s[5:].strip()
            if not payload_str or payload_str == "[DONE]":
                continue
            try:
                ev = json.loads(payload_str)
                if isinstance(ev, dict):
                    ev_type = str(ev.get("type") or "")
                    if ev_type == "error":
                        err_obj = ev.get("error")
                        if isinstance(err_obj, dict):
                            sse_error = str(err_obj.get("message") or err_obj)
                        else:
                            sse_error = str(ev.get("message") or ev)
                    elif ev_type == "response.failed":
                        resp_obj = ev.get("response") if isinstance(ev.get("response"), dict) else {}
                        err_obj = resp_obj.get("error")
                        if isinstance(err_obj, dict):
                            sse_error = str(err_obj.get("message") or err_obj)
                        elif err_obj:
                            sse_error = str(err_obj)
                    elif ev_type == "response.output_text.delta" and isinstance(ev.get("delta"), str):
                        sse_chunks.append(ev["delta"])
                    elif ev_type == "response.completed" and isinstance(ev.get("response"), dict):
                        completed_txt = _extract_text_from_openai_or_responses(ev["response"], "")
                        if completed_txt:
                            return completed_txt
                    elif isinstance(ev.get("choices"), list) and ev["choices"]:
                        delta = ev["choices"][0].get("delta", {})
                        if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                            sse_chunks.append(delta["content"])
            except Exception:
                continue
        if sse_chunks:
            return "".join(sse_chunks).strip()
        if sse_error:
            raise RuntimeError(sse_error[:240])

    return ""


def _build_custom_model_endpoints(base_url: str) -> List[str]:
    """Build deduplicated candidate model-listing endpoints for an OpenAI/Ollama/OpenRouter Base URL."""
    clean = str(base_url or "").strip().rstrip("/")
    if not clean:
        return []

    candidates: List[str] = []

    def _add(u: str) -> None:
        if u and u not in candidates:
            candidates.append(u)

    low = clean.lower()
    if low.endswith("/models") or low.endswith("/api/tags"):
        _add(clean)
        return candidates

    if low.endswith("/v1") or "/v1/" in low:
        _add(f"{clean}/models")
        if low.endswith("/v1"):
            root = clean[:-3].rstrip("/")
            parsed_root = urllib.parse.urlsplit(root)
            if parsed_root.scheme and parsed_root.netloc:
                _add(f"{root}/models")
                _add(f"{root}/api/tags")
    else:
        _add(f"{clean}/v1/models")
        _add(f"{clean}/models")
        _add(f"{clean}/api/tags")

    return candidates


def _extract_model_ids(data: Any, strip_models_prefix: bool = False) -> List[str]:
    """Extract clean model IDs from Cloud Code, Codex, OpenAI, OpenRouter, or Ollama payloads."""
    found: List[str] = []

    def _push(raw_val: Any) -> None:
        m = str(raw_val or "").strip()
        if strip_models_prefix and m.startswith("models/"):
            m = m[len("models/") :].strip()
        if m and not _is_legacy_fake_model(m) and m not in found:
            found.append(m)

    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                _push(item)
            elif isinstance(item, dict):
                _push(
                    item.get("slug")
                    or item.get("id")
                    or item.get("name")
                    or item.get("model")
                )
        return found

    if not isinstance(data, dict):
        return found

    raw_models = data.get("models")
    if isinstance(raw_models, dict):
        for key, info in raw_models.items():
            if isinstance(info, dict):
                _push(key or info.get("id") or info.get("name") or info.get("model"))
            else:
                _push(key)
    elif isinstance(raw_models, list):
        for item in raw_models:
            if isinstance(item, str):
                _push(item)
            elif isinstance(item, dict):
                _push(
                    item.get("slug")
                    or item.get("id")
                    or item.get("name")
                    or item.get("model")
                )

    raw_data = data.get("data")
    if isinstance(raw_data, list):
        for item in raw_data:
            if isinstance(item, str):
                _push(item)
            elif isinstance(item, dict):
                _push(
                    item.get("id")
                    or item.get("slug")
                    or item.get("name")
                    or item.get("model")
                )

    return found


def _expand_antigravity_model_variants(models: List[str]) -> List[str]:
    """Expand synthetic thinking-effort variants for Hydrogen when the base model is available."""
    expanded: List[str] = []
    has_hydrogen = False
    for raw in models:
        m = str(raw or "").strip()
        if not m:
            continue
        if m.lower() == HYDROGEN_BASE_MODEL:
            has_hydrogen = True
        if m not in expanded:
            expanded.append(m)

    if has_hydrogen:
        for variant in (
            "gemini-4-hydrogen-sonar-high",
            "gemini-4-hydrogen-sonar-medium",
            "gemini-4-hydrogen-sonar-low",
            HYDROGEN_BASE_MODEL,
        ):
            if variant not in expanded:
                expanded.append(variant)
    return expanded


def _resolve_antigravity_request_target(
    model: str, daily_only_models: Optional[Set[str]] = None
) -> Tuple[str, Optional[str], List[str]]:
    """Map synthetic effort model IDs to backend model + thinkingLevel + ordered endpoints."""
    clean = str(model or "").strip()
    low = clean.lower()
    thinking_level: Optional[str] = None
    api_model = clean
    if low in HYDROGEN_EFFORT_VARIANTS:
        api_model, thinking_level = HYDROGEN_EFFORT_VARIANTS[low]

    daily_set = daily_only_models or set()
    prefer_daily = "hydrogen" in api_model.lower() or api_model in daily_set
    if prefer_daily:
        ordered = [ep for ep in CLOUDCODE_ENDPOINTS if DAILY_CLOUDCODE_HOST in ep]
        ordered.extend(ep for ep in CLOUDCODE_ENDPOINTS if DAILY_CLOUDCODE_HOST not in ep)
    else:
        ordered = list(CLOUDCODE_ENDPOINTS)
    return api_model, thinking_level, ordered


def _sort_antigravity_models(models: List[str]) -> List[str]:
    """Sort Cloud Code / Antigravity chat models cleanly with Hydrogen High, Gemini & Claude first."""

    def _rank(m: str) -> Tuple[int, str]:
        low = m.lower()
        if "embedding" in low or low.startswith(("tab_", "chat_")):
            return (9, low)
        if low == "gemini-4-hydrogen-sonar-high":
            return (0, low)
        if low == "gemini-4-hydrogen-sonar-medium":
            return (1, low)
        if low == "gemini-4-hydrogen-sonar-low":
            return (2, low)
        if low == "gemini-4-hydrogen-sonar":
            return (3, low)
        if low.startswith("gemini-4"):
            return (4, low)
        if low.startswith("gemini-3"):
            return (5, low)
        if low.startswith("gemini-"):
            return (6, low)
        if low.startswith("claude-"):
            return (7, low)
        return (8, low)

    return sorted(models, key=_rank)


class AIClient:
    """Unified AI Client with strict add-on OAuth session isolation."""

    _daily_only_models: Set[str] = set()

    def __init__(
        self,
        config_manager: Optional[ConfigManager] = None,
        oauth_manager: Optional[OAuthManager] = None,
    ) -> None:
        self.config = config_manager or ConfigManager()
        self.oauth = oauth_manager or OAuthManager(self.config)

    @classmethod
    def get_cached_models(cls, provider: Optional[str] = None) -> List[str]:
        """
        Pure 0ms in-memory/config lookup of cached models for `provider` (ZERO network I/O).
        """
        prov = (provider or ConfigManager.get_provider()).strip()
        models = list(ConfigManager.get_cached_models(prov))
        saved_model = ConfigManager.get_model(prov)
        if saved_model and not _is_legacy_fake_model(saved_model) and saved_model not in models:
            models.insert(0, saved_model)
        return models

    @classmethod
    def fetch_models_live(
        cls,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 8,
    ) -> List[str]:
        """
        Query real live models from the selected provider's API, persist them into
        `ConfigManager.set_cached_models`, and return the fetched list.
        Raises `RuntimeError` on auth/network failure (never returns fake placeholder models).
        """
        prov = (provider or ConfigManager.get_provider()).strip()
        req_timeout = max(2, int(timeout or 8))

        if prov == "antigravity_oauth":
            acc = OAuthManager.get_valid_antigravity_account()
            token_info = acc.get("token", {})
            access_token = str(token_info.get("access_token") or "").strip()
            project_id = str(token_info.get("project_id") or acc.get("project_id") or "").strip()
            if not access_token:
                raise RuntimeError(tr("err_ag_no_access_token"))

            payload: Dict[str, Any] = {"project": project_id} if project_id else {}
            req_hdrs = {
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "User-Agent": "antigravity/1.11.3 windows/amd64",
            }
            errors: List[str] = []
            merged_models: List[str] = []
            prod_models: Set[str] = set()
            daily_models: Set[str] = set()

            def _query_models(ep: str) -> Tuple[str, List[str], str]:
                try:
                    st, d, raw = _http_json_request(
                        ep,
                        method="POST",
                        payload=payload,
                        headers=req_hdrs,
                        timeout=req_timeout,
                    )
                    if 200 <= st < 300:
                        return ep, _extract_model_ids(d, strip_models_prefix=True), ""
                    return ep, [], f"HTTP {st}: {raw[:140]}"
                except Exception as exc:
                    return ep, [], str(exc)

            with concurrent.futures.ThreadPoolExecutor(
                max_workers=max(1, len(CLOUDCODE_MODELS_ENDPOINTS))
            ) as executor:
                results = list(executor.map(_query_models, CLOUDCODE_MODELS_ENDPOINTS))

            for endpoint, ep_models, err in results:
                if err:
                    errors.append(err)
                    continue
                if DAILY_CLOUDCODE_HOST in endpoint:
                    daily_models.update(ep_models)
                else:
                    prod_models.update(ep_models)
                for m in ep_models:
                    if m not in merged_models:
                        merged_models.append(m)

            if prod_models:
                cls._daily_only_models = daily_models - prod_models

            if merged_models:
                models = _sort_antigravity_models(
                    _expand_antigravity_model_variants(merged_models)
                )
                ConfigManager.set_cached_models("antigravity_oauth", models)
                return models

            raise RuntimeError(
                tr("err_ag_fetch_models", err=" | ".join(errors[:2]))
            )

        if prov == "codex_oauth":
            codex_cfg = OAuthManager.get_codex_config()
            access_token = str(codex_cfg.get("access_token") or "").strip()
            expiry_ts = int(codex_cfg.get("expiry_timestamp") or 0)
            if not access_token:
                raise RuntimeError(tr("err_codex_no_session_models"))

            if expiry_ts and expiry_ts <= int(time.time()) + 120 and codex_cfg.get("refresh_token"):
                try:
                    refreshed = OAuthManager.refresh_codex_token(str(codex_cfg.get("refresh_token")))
                    access_token = str(refreshed.get("access_token") or access_token).strip()
                except Exception:
                    pass

            req_hdrs = {"Authorization": f"Bearer {access_token}"}
            errors = []
            for endpoint in CODEX_MODELS_ENDPOINTS:
                try:
                    status, data, raw_text = _http_json_request(
                        endpoint,
                        method="GET",
                        headers=req_hdrs,
                        timeout=req_timeout,
                    )
                    if 200 <= status < 300:
                        models = _extract_model_ids(data, strip_models_prefix=False)
                        if models:
                            ConfigManager.set_cached_models("codex_oauth", models)
                            return models
                    errors.append(f"{endpoint.split('/')[2]} -> HTTP {status}")
                except Exception as e:
                    errors.append(str(e))

            raise RuntimeError(
                tr("err_codex_fetch_models", err=" | ".join(errors[:3]))
            )

        # custom_base_url mode
        target_url = (
            base_url if base_url is not None else ConfigManager.get_custom_base_url()
        ).strip().rstrip("/")
        target_key = (
            api_key if api_key is not None else ConfigManager.get_custom_api_key()
        ).strip()

        if not target_url or not target_url.lower().startswith(("http://", "https://")):
            raise RuntimeError(tr("url_invalid_banner"))

        endpoints = _build_custom_model_endpoints(target_url)
        req_hdrs = {}
        if target_key:
            req_hdrs["Authorization"] = f"Bearer {target_key}"

        errors = []
        for candidate_url in endpoints:
            try:
                status, data, raw_text = _http_json_request(
                    candidate_url,
                    method="GET",
                    headers=req_hdrs,
                    timeout=req_timeout,
                )
                if 200 <= status < 300:
                    discovered = _extract_model_ids(data, strip_models_prefix=False)
                    if discovered:
                        ConfigManager.set_cached_models("custom_base_url", discovered)
                        return discovered
                errors.append(f"{candidate_url} -> HTTP {status}")
            except ConnectionRefusedError as e:
                raise RuntimeError(str(e)) from e
            except Exception as e:
                errors.append(f"{candidate_url} -> {e}")

        raise RuntimeError(
            tr(
                "err_custom_no_models",
                err="; ".join(errors[:2]) if errors else target_url,
            )
        )

    @classmethod
    def list_models(
        cls,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        live: bool = False,
    ) -> List[str]:
        """
        Return cached model names in 0ms by default (`live=False`, ZERO network block),
        or query live provider endpoints when `live=True`.
        """
        if live:
            return cls.fetch_models_live(
                provider=provider,
                base_url=base_url,
                api_key=api_key,
            )
        return cls.get_cached_models(provider=provider)

    def _resolve_active_model(self, provider: str, requested_model: Optional[str], timeout: int) -> str:
        candidate = str(requested_model or self.config.get_model(provider) or "").strip()
        if candidate and not _is_legacy_fake_model(candidate):
            return candidate
        cached = self.get_cached_models(provider)
        if cached:
            return cached[0]
        fetched = self.fetch_models_live(provider=provider, timeout=min(max(timeout, 4), 10))
        if fetched:
            return fetched[0]
        raise RuntimeError(
            tr("err_no_model_selected", provider=get_provider_display_name(provider))
        )

    @staticmethod
    def _normalize_chat_turns(
        messages: List[Dict[str, str]],
        system_prompt: str = "",
    ) -> Tuple[str, List[Dict[str, str]]]:
        """Normalize multi-turn chat messages into merged system prompt + alternating user/assistant turns."""
        sys_parts: List[str] = []
        if str(system_prompt or "").strip():
            sys_parts.append(str(system_prompt).strip())

        turns: List[Dict[str, str]] = []
        for item in messages or []:
            if not isinstance(item, dict):
                continue
            raw_role = str(item.get("role") or "user").strip().lower()
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            if raw_role == "system":
                sys_parts.append(content)
                continue
            role = "assistant" if raw_role in ("assistant", "model") else "user"
            if turns and turns[-1]["role"] == role:
                turns[-1]["content"] = f"{turns[-1]['content']}\n\n{content}"
            else:
                turns.append({"role": role, "content": content})

        while turns and turns[0]["role"] != "user":
            turns.pop(0)
        if not turns:
            raise ValueError("messages must contain at least one non-empty user turn.")

        return "\n\n".join(sys_parts).strip(), turns

    def chat_messages(
        self,
        messages: List[Dict[str, str]],
        system_prompt: str = "",
        json_mode: bool = False,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout: Optional[int] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        """Execute a multi-turn chat request across the active provider and return the reply text."""
        if cancel_check and cancel_check():
            raise InterruptedError(tr("err_oauth_cancelled"))

        merged_system, clean_turns = self._normalize_chat_turns(messages, system_prompt)
        prov = (provider or self.config.get_provider()).strip()
        req_timeout = int(timeout or self.config.get("request_timeout_sec", 60) or 60)
        active_model = self._resolve_active_model(prov, model, req_timeout)
        temp = temperature if temperature is not None else self.config.get_temperature()

        if prov == "antigravity_oauth":
            return self._chat_antigravity_oauth(
                system_prompt=merged_system,
                messages=clean_turns,
                model=active_model,
                temperature=temp,
                json_mode=json_mode,
                timeout=req_timeout,
                cancel_check=cancel_check,
            )
        if prov == "codex_oauth":
            return self._chat_codex_oauth(
                system_prompt=merged_system,
                messages=clean_turns,
                model=active_model,
                temperature=temp,
                json_mode=json_mode,
                timeout=req_timeout,
                cancel_check=cancel_check,
            )
        return self._chat_custom_base_url(
            system_prompt=merged_system,
            messages=clean_turns,
            model=active_model,
            temperature=temp,
            json_mode=json_mode,
            timeout=req_timeout,
            cancel_check=cancel_check,
        )

    def chat_completion(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = True,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout: Optional[int] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        """Execute single-turn chat completion across the active provider and return text."""
        return self.chat_messages(
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=system_prompt,
            json_mode=json_mode,
            provider=provider,
            model=model,
            temperature=temperature,
            timeout=timeout,
            cancel_check=cancel_check,
        )

    # -------------------------------------------------------------------------
    # Mode 1: Antigravity Isolated OAuth (Add-on Vault Only)
    # -------------------------------------------------------------------------
    def _chat_antigravity_oauth(
        self,
        system_prompt: str,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        json_mode: bool,
        timeout: int,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        accounts = OAuthManager.get_antigravity_accounts(include_disabled=False)
        if not accounts:
            raise RuntimeError(tr("err_ag_no_session"))

        preferred_id = self.config.get_active_account_id()
        auto_rotate = bool(self.config.get("auto_rotate_accounts", True)) or preferred_id in (
            "auto",
            "auto_rotate",
        )

        ordered_accounts: List[Dict[str, Any]] = []
        if preferred_id and preferred_id not in ("auto", "auto_rotate"):
            for acc in accounts:
                if acc.get("id") == preferred_id or str(acc.get("email", "")).lower() == preferred_id.lower():
                    ordered_accounts.append(acc)
        for acc in accounts:
            if acc not in ordered_accounts:
                ordered_accounts.append(acc)
                if not auto_rotate and ordered_accounts:
                    break

        api_model, thinking_level, endpoints = _resolve_antigravity_request_target(
            model, self._daily_only_models
        )

        generation_config: Dict[str, Any] = {
            "temperature": temperature,
        }
        if thinking_level:
            generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}
        if json_mode and "gemini" in api_model.lower():
            generation_config["responseMimeType"] = "application/json"

        contents = [
            {
                "role": "model" if turn["role"] == "assistant" else "user",
                "parts": [{"text": turn["content"]}],
            }
            for turn in messages
        ]

        inner_request: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_prompt.strip():
            inner_request["systemInstruction"] = {
                "parts": [{"text": system_prompt}],
            }

        errors: List[str] = []
        for acc in ordered_accounts:
            if cancel_check and cancel_check():
                raise InterruptedError(tr("err_oauth_cancelled"))
            try:
                refreshed_acc = OAuthManager.get_valid_antigravity_account(
                    preferred_id=acc.get("id")
                )
            except Exception as e:
                errors.append(f"{acc.get('email')}: refresh error ({e})")
                continue

            token_info = refreshed_acc.get("token", {})
            access_token = str(token_info.get("access_token") or "")
            project_id = str(token_info.get("project_id") or "")

            envelope: Dict[str, Any] = {
                "model": api_model,
                "userAgent": "antigravity",
                "request": inner_request,
            }
            if project_id:
                envelope["project"] = project_id

            headers = {
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "User-Agent": "antigravity/1.11.3 windows/amd64",
            }

            for endpoint in endpoints:
                if cancel_check and cancel_check():
                    raise InterruptedError(tr("err_oauth_cancelled"))
                status, data, raw_text = _http_json_request(
                    endpoint,
                    method="POST",
                    payload=envelope,
                    headers=headers,
                    timeout=timeout,
                )
                if 200 <= status < 300:
                    text = _extract_text_from_openai_or_responses(data, raw_text)
                    if text:
                        return text
                if status == 400:
                    raise RuntimeError(
                        tr("err_ag_api_failed", err=f"{acc.get('email')}: HTTP 400 {raw_text[:180]}")
                    )
                if status in (429, 403, 500, 502, 503):
                    errors.append(f"{acc.get('email')} ({endpoint.split('/')[2]}): HTTP {status}")
                    continue
                errors.append(f"{acc.get('email')}: HTTP {status} {raw_text[:160]}")

        raise RuntimeError(
            tr("err_ag_api_failed", err=" | ".join(errors[:4]))
        )

    # -------------------------------------------------------------------------
    # Mode 2: Codex Isolated OAuth (Add-on Vault Only)
    # -------------------------------------------------------------------------
    def _chat_codex_oauth(
        self,
        system_prompt: str,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        json_mode: bool,
        timeout: int,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        codex_cfg = OAuthManager.get_codex_config()
        access_token = str(codex_cfg.get("access_token") or "").strip()
        expiry_ts = int(codex_cfg.get("expiry_timestamp") or 0)

        if not access_token:
            raise RuntimeError(tr("err_codex_no_session"))

        if expiry_ts and expiry_ts <= int(time.time()) + 120 and codex_cfg.get("refresh_token"):
            try:
                refreshed = OAuthManager.refresh_codex_token(str(codex_cfg.get("refresh_token")))
                access_token = str(refreshed.get("access_token") or access_token).strip()
            except Exception:
                pass

        codex_model = model or str(codex_cfg.get("default_model") or "").strip()
        if not codex_model:
            raise RuntimeError(tr("err_codex_no_model"))
        chatgpt_url = "https://chatgpt.com/backend-api/codex"
        return self._call_openai_compatible_endpoints(
            base_url=chatgpt_url,
            model=codex_model,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            json_mode=json_mode,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=timeout,
            prefer_responses=True,
            cancel_check=cancel_check,
        )

    # -------------------------------------------------------------------------
    # Mode 3: Custom Base URL (Strict Add-on Config Only, Zero Credential Leakage)
    # -------------------------------------------------------------------------
    def _chat_custom_base_url(
        self,
        system_prompt: str,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float,
        json_mode: bool,
        timeout: int,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        base_url = self.config.get_custom_base_url().rstrip("/")
        api_key = self.config.get_custom_api_key()

        headers: Dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        return self._call_openai_compatible_endpoints(
            base_url=base_url,
            model=model,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            json_mode=json_mode,
            headers=headers,
            timeout=timeout,
            prefer_responses=False,
            cancel_check=cancel_check,
        )

    def _call_openai_compatible_endpoints(
        self,
        base_url: str,
        model: str,
        system_prompt: str,
        messages: List[Dict[str, str]],
        temperature: float,
        json_mode: bool,
        headers: Dict[str, str],
        timeout: int,
        prefer_responses: bool = False,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> str:
        """
        Call an OpenAI-compatible base_url with automatic fallback between
        `/chat/completions` and `/responses`.
        """
        clean_base = base_url.rstrip("/")
        chat_url = f"{clean_base}/chat/completions"
        resp_url = f"{clean_base}/responses"

        chat_messages_list: List[Dict[str, str]] = []
        if system_prompt.strip():
            chat_messages_list.append({"role": "system", "content": system_prompt})
        for turn in messages:
            chat_messages_list.append({"role": turn["role"], "content": turn["content"]})

        chat_payload: Dict[str, Any] = {
            "model": model,
            "messages": chat_messages_list,
            "temperature": temperature,
        }

        responses_input: List[Dict[str, Any]] = []
        for turn in messages:
            content_type = "output_text" if turn["role"] == "assistant" else "input_text"
            responses_input.append(
                {
                    "role": turn["role"],
                    "content": [{"type": content_type, "text": turn["content"]}],
                }
            )

        responses_payload: Dict[str, Any] = {
            "model": model,
            "instructions": system_prompt or "You are a helpful assistant.",
            "input": responses_input,
        }

        attempts = (
            [(resp_url, responses_payload), (chat_url, chat_payload)]
            if prefer_responses
            else [(chat_url, chat_payload), (resp_url, responses_payload)]
        )

        errors: List[str] = []
        for url, payload in attempts:
            if cancel_check and cancel_check():
                raise InterruptedError(tr("err_oauth_cancelled"))
            try:
                status, data, raw_text = _http_json_request(
                    url,
                    method="POST",
                    payload=payload,
                    headers=headers,
                    timeout=timeout,
                )
            except ConnectionRefusedError as e:
                raise RuntimeError(str(e)) from e
            if 200 <= status < 300:
                text = _extract_text_from_openai_or_responses(data, raw_text)
                if text:
                    return text
            errors.append(f"{url} -> HTTP {status}: {raw_text[:180]}")
            if status in (400, 401):
                break

        raise RuntimeError(tr("err_ai_endpoint_failed", err=" | ".join(errors)))

    def test_connection(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ) -> ConnectionResult:
        """
        Test connectivity for the selected provider and model.
        Returns a ConnectionResult (unpackable as `(ok, message)` and indexable as `res['ok']`).
        """
        prov = (provider or self.config.get_provider()).strip()
        prov_label = get_provider_display_name(prov)
        active_model = (model or self.config.get_model(prov)).strip()
        try:
            reply = self.chat_completion(
                system_prompt='You are a diagnostic assistant. Reply strictly with valid JSON: {"status": "ok"}',
                user_prompt='Ping test. Output {"status": "ok"}.',
                json_mode=False,
                provider=prov,
                model=active_model,
                timeout=25,
            )
            preview = reply.strip().replace("\n", " ")[:80]
            return ConnectionResult(
                True,
                tr("conn_test_ok", provider=prov_label, model=active_model, preview=preview),
                provider=prov,
                model=active_model,
            )
        except Exception as e:
            return ConnectionResult(
                False,
                tr("conn_test_fail", provider=prov_label, model=active_model, err=e),
                provider=prov,
                model=active_model,
            )
