# -*- coding: utf-8 -*-
"""
Strict Isolated OAuth2 PKCE Copy-Paste & Loopback Login, Token Refresh,
and Add-on Private Vault for Antigravity (Google Cloud Code) and OpenAI Codex.

SECURITY & ISOLATION GUARANTEE:
- All OAuth sessions are 100% isolated inside the add-on's private vault:
  `anki_ai_supporter/user_files/oauth_vault.json`.
- This module NEVER scans, reads, shares, or mutates any external host directories
  outside `user_files/oauth_vault.json`.
- OAuth login sessions generate a copy-paste PKCE URL (never auto-opening a browser
  unless explicitly requested), enforce explicit account selection, CSRF `state`
  verification, loopback callback + manual URL/code paste fallback, and clean logout.
"""

from __future__ import annotations

import base64
import hashlib
import html
import http.server
import json
import os
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config_manager import ADDON_DIR, USER_FILES_DIR, ConfigManager
from .i18n import get_provider_display_name, tr

# --- Antigravity / Google Cloud Code OAuth Constants ---
# Public OAuth Client ID may use a public default (overridable via env / user_files/config.json / .env).
# Client Secret is NEVER hardcoded in source; supply via env var, .env, or user_files/config.json if required.
DEFAULT_ANTIGRAVITY_CLIENT_ID = "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
DEFAULT_ANTIGRAVITY_BROKER_URL = "https://anki-ai-oauth-broker.anki-oauth.workers.dev"
ANTIGRAVITY_CLIENT_ID = os.environ.get("ANKI_AI_ANTIGRAVITY_CLIENT_ID", "").strip()
ANTIGRAVITY_CLIENT_SECRET = os.environ.get("ANKI_AI_ANTIGRAVITY_CLIENT_SECRET", "").strip()
ANTIGRAVITY_BROKER_URL = os.environ.get("ANKI_AI_ANTIGRAVITY_BROKER_URL", "").strip()
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
ANTIGRAVITY_SCOPES = (
    "openid "
    "https://www.googleapis.com/auth/cloud-platform "
    "https://www.googleapis.com/auth/userinfo.email "
    "https://www.googleapis.com/auth/userinfo.profile "
    "https://www.googleapis.com/auth/cclog "
    "https://www.googleapis.com/auth/experimentsandconfigs "
    "https://www.googleapis.com/auth/aicode"
)
ANTIGRAVITY_OAUTH_USER_AGENT = "vscode/1.X.X (Antigravity/4.3.0)"

# --- OpenAI Codex OAuth Constants ---
DEFAULT_CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_CLIENT_ID = os.environ.get("ANKI_AI_CODEX_CLIENT_ID", "").strip()
CODEX_AUTH_URL = "https://auth.openai.com/oauth/authorize"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
CODEX_DEFAULT_PORT = 1455
CODEX_SCOPES = "openid profile email offline_access"

# Strictly isolated add-on private OAuth vault path (inside user_files only)
ADDON_OAUTH_VAULT_FILE = os.path.join(USER_FILES_DIR, "oauth_vault.json")


def _read_dotenv_vars() -> Dict[str, str]:
    """Read optional KEY=VALUE pairs from .env files inside user_files, add-on dir, or repo root."""
    env_map: Dict[str, str] = {}
    candidates = [
        os.path.join(USER_FILES_DIR, ".env"),
        os.path.join(ADDON_DIR, ".env"),
        os.path.join(os.path.dirname(ADDON_DIR), ".env"),
    ]
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    if line.startswith("export "):
                        line = line[7:].strip()
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip()
                    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                        val = val[1:-1]
                    if key and key not in env_map and val:
                        env_map[key] = val
        except Exception:
            continue
    return env_map


def _resolve_antigravity_client_id() -> str:
    """Resolve Antigravity public OAuth Client ID (env -> config -> .env -> public default)."""
    cfg = ConfigManager.get_config(force_reload=True)
    dotenv = _read_dotenv_vars()
    return (
        os.environ.get("ANKI_AI_ANTIGRAVITY_CLIENT_ID", "").strip()
        or ANTIGRAVITY_CLIENT_ID
        or str(cfg.get("antigravity_client_id") or "").strip()
        or dotenv.get("ANKI_AI_ANTIGRAVITY_CLIENT_ID", "").strip()
        or DEFAULT_ANTIGRAVITY_CLIENT_ID
    )


def _resolve_antigravity_client_secret() -> str:
    """Resolve optional Antigravity OAuth Client Secret from env, isolated config, or .env."""
    cfg = ConfigManager.get_config(force_reload=True)
    dotenv = _read_dotenv_vars()
    secret = (
        os.environ.get("ANKI_AI_ANTIGRAVITY_CLIENT_SECRET", "").strip()
        or ANTIGRAVITY_CLIENT_SECRET
        or str(cfg.get("antigravity_client_secret") or "").strip()
        or dotenv.get("ANKI_AI_ANTIGRAVITY_CLIENT_SECRET", "").strip()
    )
    # Guard against accidentally pasting an OAuth callback URL into the Client Secret field
    if secret.lower().startswith(("http://", "https://")) or "code=" in secret:
        return ""
    return secret


def _resolve_antigravity_broker_url() -> str:
    """Resolve optional Cloudflare Worker OAuth Broker URL (env -> config -> .env -> default)."""
    cfg = ConfigManager.get_config(force_reload=True)
    dotenv = _read_dotenv_vars()
    raw = (
        os.environ.get("ANKI_AI_ANTIGRAVITY_BROKER_URL", "").strip()
        or ANTIGRAVITY_BROKER_URL
        or str(cfg.get("antigravity_oauth_broker_url") or "").strip()
        or dotenv.get("ANKI_AI_ANTIGRAVITY_BROKER_URL", "").strip()
        or DEFAULT_ANTIGRAVITY_BROKER_URL
    ).rstrip("/")
    if raw and not raw.lower().startswith(("http://", "https://")):
        return ""
    return raw


def _resolve_antigravity_oauth_credentials() -> Tuple[str, str]:
    """Resolve Antigravity OAuth client ID & optional client secret."""
    return _resolve_antigravity_client_id(), _resolve_antigravity_client_secret()


def _resolve_codex_client_id() -> str:
    """Resolve OpenAI Codex OAuth public client ID (env -> config -> .env -> public default)."""
    cfg = ConfigManager.get_config(force_reload=True)
    dotenv = _read_dotenv_vars()
    return (
        os.environ.get("ANKI_AI_CODEX_CLIENT_ID", "").strip()
        or CODEX_CLIENT_ID
        or str(cfg.get("codex_client_id") or "").strip()
        or dotenv.get("ANKI_AI_CODEX_CLIENT_ID", "").strip()
        or DEFAULT_CODEX_CLIENT_ID
    )


def _create_ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def _generate_pkce_pair() -> Tuple[str, str]:
    """Generate OAuth2 PKCE (code_verifier, code_challenge) using S256."""
    verifier_bytes = secrets.token_bytes(32)
    code_verifier = base64.urlsafe_b64encode(verifier_bytes).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def _decode_jwt_payload(jwt_token: str) -> Dict[str, Any]:
    """Best-effort decode of a JWT payload without external dependencies."""
    try:
        parts = jwt_token.split(".")
        if len(parts) < 2:
            return {}
        payload_b64 = parts[1]
        padding = "=" * ((4 - len(payload_b64) % 4) % 4)
        raw = base64.urlsafe_b64decode((payload_b64 + padding).encode("ascii"))
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# ============================================================================
# 0. Strictly Isolated Add-on OAuth Vault (`user_files/oauth_vault.json`)
# ============================================================================


def _default_vault_payload() -> Dict[str, Any]:
    return {
        "version": 2,
        "isolated": True,
        "addon_instance_id": str(uuid.uuid4()),
        "antigravity_accounts": [],
        "codex_accounts": [],
    }


def _load_isolated_vault() -> Dict[str, Any]:
    """
    Load the add-on's private OAuth vault from `user_files/oauth_vault.json`.
    Guarantees zero external host credential reads.
    """
    vault = _default_vault_payload()
    if os.path.exists(ADDON_OAUTH_VAULT_FILE):
        try:
            with open(ADDON_OAUTH_VAULT_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                vault["version"] = 2
                vault["isolated"] = True
                if loaded.get("addon_instance_id"):
                    vault["addon_instance_id"] = str(loaded["addon_instance_id"])
                if isinstance(loaded.get("antigravity_accounts"), list):
                    vault["antigravity_accounts"] = [
                        a
                        for a in loaded["antigravity_accounts"]
                        if isinstance(a, dict) and a.get("isolated", True)
                    ]
                if isinstance(loaded.get("codex_accounts"), list):
                    vault["codex_accounts"] = [
                        a
                        for a in loaded["codex_accounts"]
                        if isinstance(a, dict) and a.get("isolated", True)
                    ]
        except Exception:
            pass
    return vault


def _save_isolated_vault(vault: Dict[str, Any]) -> None:
    """Persist the isolated OAuth vault strictly inside `user_files/oauth_vault.json`."""
    os.makedirs(USER_FILES_DIR, exist_ok=True)
    vault["version"] = 2
    vault["isolated"] = True
    if not vault.get("addon_instance_id"):
        vault["addon_instance_id"] = str(uuid.uuid4())
    with open(ADDON_OAUTH_VAULT_FILE, "w", encoding="utf-8") as f:
        json.dump(vault, f, indent=2, ensure_ascii=False)
    try:
        os.chmod(ADDON_OAUTH_VAULT_FILE, 0o600)
    except Exception:
        pass


# ============================================================================
# 1. Antigravity Isolated OAuth Vault, Refresh, Revoke & Browser PKCE Login
# ============================================================================


def discover_antigravity_accounts(include_disabled: bool = False) -> List[Dict[str, Any]]:
    """
    Return Antigravity OAuth accounts logged in specifically on this Anki add-on
    from the isolated `user_files/oauth_vault.json` store.
    Does NOT read or share any external host account files.
    """
    vault = _load_isolated_vault()
    accounts: List[Dict[str, Any]] = []
    for item in vault.get("antigravity_accounts", []):
        if not isinstance(item, dict):
            continue
        token = item.get("token")
        if not isinstance(token, dict):
            continue
        if not token.get("refresh_token") and not token.get("access_token"):
            continue
        is_disabled = bool(item.get("disabled", False))
        if is_disabled and not include_disabled:
            continue

        email = str(item.get("email") or token.get("email") or item.get("id") or "")
        if not email:
            continue
        acc_id = str(item.get("id") or email)
        project_id = str(item.get("project_id") or token.get("project_id") or "")
        accounts.append(
            {
                "id": acc_id,
                "email": email,
                "name": str(item.get("name") or email),
                "project_id": project_id,
                "disabled": is_disabled,
                "isolated": True,
                "addon_session_id": str(item.get("addon_session_id") or acc_id),
                "source_path": ADDON_OAUTH_VAULT_FILE,
                "last_used": int(item.get("last_used") or 0),
                "token": {
                    "access_token": str(token.get("access_token") or ""),
                    "refresh_token": str(token.get("refresh_token") or ""),
                    "expires_in": int(token.get("expires_in") or 3599),
                    "expiry_timestamp": int(token.get("expiry_timestamp") or 0),
                    "token_type": str(token.get("token_type") or "Bearer"),
                    "email": email,
                    "project_id": project_id,
                },
            }
        )

    accounts.sort(key=lambda a: (-int(a.get("last_used", 0)), str(a.get("email", ""))))
    return accounts


def _persist_antigravity_account_update(account: Dict[str, Any]) -> None:
    """Persist refreshed or newly authenticated account strictly into `user_files/oauth_vault.json`."""
    vault = _load_isolated_vault()
    existing = list(vault.get("antigravity_accounts", []))
    account = dict(account)
    account["isolated"] = True
    account["source_path"] = ADDON_OAUTH_VAULT_FILE
    account.setdefault("addon_session_id", str(uuid.uuid4()))

    updated = False
    for idx, item in enumerate(existing):
        if isinstance(item, dict) and (
            item.get("id") == account.get("id")
            or str(item.get("email", "")).lower() == str(account.get("email", "")).lower()
        ):
            existing[idx] = account
            updated = True
            break
    if not updated:
        existing.append(account)

    vault["antigravity_accounts"] = existing
    _save_isolated_vault(vault)


def refresh_antigravity_token(account: Dict[str, Any], timeout: int = 20) -> Dict[str, Any]:
    """
    Refresh an isolated Antigravity OAuth access_token using its refresh_token
    via https://oauth2.googleapis.com/token.
    """
    token_info = account.get("token", {})
    if not isinstance(token_info, dict):
        raise ValueError("Account has no valid token dictionary")

    refresh_token = str(token_info.get("refresh_token") or "").strip()
    if not refresh_token:
        raise ValueError(tr("err_oauth_no_refresh_token", email=account.get("email")))

    client_id, client_secret = _resolve_antigravity_oauth_credentials()
    broker_url = _resolve_antigravity_broker_url()

    if not client_secret and broker_url:
        broker_payload = json.dumps({"refresh_token": refresh_token}).encode("utf-8")
        req = urllib.request.Request(
            f"{broker_url}/oauth/antigravity/refresh",
            data=broker_payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": ANTIGRAVITY_OAUTH_USER_AGENT,
            },
            method="POST",
        )
    else:
        form_fields = {
            "client_id": client_id,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        if client_secret:
            form_fields["client_secret"] = client_secret
        form_data = urllib.parse.urlencode(form_fields).encode("utf-8")

        req = urllib.request.Request(
            GOOGLE_TOKEN_URL,
            data=form_data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": ANTIGRAVITY_OAUTH_USER_AGENT,
            },
            method="POST",
        )

    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_create_ssl_context()) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            resp_data = json.loads(body)
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="replace") if http_err.fp else ""
        if not client_secret and not broker_url and "client_secret" in err_body.lower():
            raise RuntimeError(
                "Missing Antigravity OAuth client_secret or OAuth Broker URL for token refresh. "
                "Set antigravity_oauth_broker_url or antigravity_client_secret in Settings / user_files/config.json."
            ) from http_err
        raise RuntimeError(f"Token refresh failed (HTTP {http_err.code}): {err_body[:240]}") from http_err

    new_access_token = str(resp_data.get("access_token") or "").strip()
    if not new_access_token:
        raise RuntimeError(f"Token refresh response did not contain access_token: {body[:200]}")

    expires_in = int(resp_data.get("expires_in") or 3599)
    expiry_timestamp = int(time.time()) + expires_in

    token_info["access_token"] = new_access_token
    token_info["expires_in"] = expires_in
    token_info["expiry_timestamp"] = expiry_timestamp
    if resp_data.get("refresh_token"):
        token_info["refresh_token"] = str(resp_data["refresh_token"])
    if resp_data.get("id_token"):
        token_info["id_token"] = str(resp_data["id_token"])

    account["token"] = token_info
    account["last_used"] = int(time.time())
    _persist_antigravity_account_update(account)
    return account


def ensure_valid_antigravity_token(account: Dict[str, Any], skew_seconds: int = 120) -> Dict[str, Any]:
    """Ensure the isolated account has a valid, non-expired access_token; refresh if expired."""
    token_info = account.get("token", {})
    access_token = str(token_info.get("access_token") or "").strip()
    expiry_ts = int(token_info.get("expiry_timestamp") or 0)
    now = int(time.time())

    if access_token and expiry_ts > (now + skew_seconds):
        return account
    return refresh_antigravity_token(account)


def resolve_cloudcode_project_id(access_token: str, timeout: int = 15) -> str:
    """Call loadCodeAssist on cloudcode-pa to discover the user's Cloud Code project_id."""
    endpoints = [
        "https://cloudcode-pa.googleapis.com/v1internal:loadCodeAssist",
        "https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:loadCodeAssist",
    ]
    payload = json.dumps(
        {
            "metadata": {
                "ideType": "ANTIGRAVITY",
                "platform": "PLATFORM_UNSPECIFIED",
                "pluginType": "GEMINI",
            }
        }
    ).encode("utf-8")

    for url in endpoints:
        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                    "User-Agent": "antigravity/1.11.3 windows/amd64",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout, context=_create_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            project = data.get("cloudaicompanionProject")
            if isinstance(project, str) and project.strip():
                return project.strip()
            if isinstance(project, dict) and project.get("id"):
                return str(project["id"]).strip()
        except Exception:
            continue
    return ""


class _ReusableLoopbackServer(http.server.HTTPServer):
    allow_reuse_address = True


class OAuthLoginSession:
    """
    Copy-Paste PKCE OAuth2 Login Session with simultaneous loopback HTTP listener
    and manual callback URL / authorization code paste support.
    Never opens a browser automatically unless the caller explicitly requests it.
    """

    def __init__(
        self,
        provider: str,
        timeout: int = 300,
    ) -> None:
        prov = str(provider or "").strip()
        if prov not in ("antigravity_oauth", "codex_oauth"):
            raise ValueError(f"Unsupported OAuth provider: {prov}")

        self.provider: str = prov
        self._timeout: int = max(5, int(timeout or 300))
        self._deadline: float = time.time() + self._timeout
        self._code_verifier, code_challenge = _generate_pkce_pair()
        self.state: str = secrets.token_urlsafe(24)
        self.callback_result: Dict[str, Optional[str]] = {
            "code": None,
            "error": None,
            "state": None,
        }
        self.done_event: threading.Event = threading.Event()
        self._cancelled: bool = False
        self._close_lock: threading.Lock = threading.Lock()
        self._server_closed: bool = False

        session_ref = self

        class _SessionLoopbackHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(parsed.query)

                # Ignore browser favicon probes so they do not prematurely trigger done_event
                if (
                    parsed.path == "/favicon.ico"
                    and "code" not in params
                    and "error" not in params
                ):
                    self.send_response(204)
                    self.end_headers()
                    return

                session_ref.callback_result["code"] = (params.get("code") or [None])[0]
                session_ref.callback_result["error"] = (params.get("error") or [None])[0]
                session_ref.callback_result["state"] = (params.get("state") or [None])[0]

                provider_label = get_provider_display_name(session_ref.provider, short=True)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                heading = html.escape(tr("oauth_cb_page_heading", provider=provider_label))
                isolated_note = html.escape(tr("oauth_cb_page_isolated"))
                close_note = html.escape(tr("oauth_cb_page_close"))
                cb_html = (
                    f"<html><head><meta charset='utf-8'><title>Anki AI Supporter — {html.escape(provider_label)}</title></head>"
                    "<body style='font-family:sans-serif;text-align:center;padding:40px;'>"
                    f"<h2 style='color:#0D9488;'>{heading}</h2>"
                    f"<p>{isolated_note}</p>"
                    f"<p>{close_note}</p>"
                    "</body></html>"
                )
                try:
                    self.wfile.write(cb_html.encode("utf-8"))
                except Exception:
                    pass
                session_ref.done_event.set()

            def log_message(self, format: str, *args: Any) -> None:
                return

        if self.provider == "antigravity_oauth":
            ag_client_id = _resolve_antigravity_client_id()
            self._server = _ReusableLoopbackServer(("127.0.0.1", 0), _SessionLoopbackHandler)
            port = int(self._server.server_address[1])
            self.redirect_uri: str = f"http://127.0.0.1:{port}/oauth-callback"
            auth_params = {
                "client_id": ag_client_id,
                "redirect_uri": self.redirect_uri,
                "response_type": "code",
                "scope": ANTIGRAVITY_SCOPES,
                "access_type": "offline",
                "prompt": "select_account consent",
                "include_granted_scopes": "true",
                "state": self.state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
            self.auth_url: str = f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(auth_params)}"
        else:
            codex_client_id = _resolve_codex_client_id()
            try:
                self._server = _ReusableLoopbackServer(
                    ("127.0.0.1", CODEX_DEFAULT_PORT), _SessionLoopbackHandler
                )
            except OSError:
                self._server = _ReusableLoopbackServer(("127.0.0.1", 0), _SessionLoopbackHandler)
            port = int(self._server.server_address[1])
            self.redirect_uri = f"http://localhost:{port}/auth/callback"
            auth_params = {
                "client_id": codex_client_id,
                "redirect_uri": self.redirect_uri,
                "response_type": "code",
                "scope": CODEX_SCOPES,
                "prompt": "login",
                "state": self.state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "codex_cli_simplified_flow": "true",
            }
            self.auth_url = f"{CODEX_AUTH_URL}?{urllib.parse.urlencode(auth_params)}"

        self._server.timeout = 0.4
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()

    def _serve_loop(self) -> None:
        try:
            while (
                not self.done_event.is_set()
                and not self._cancelled
                and time.time() < self._deadline
            ):
                try:
                    self._server.handle_request()
                except Exception:
                    if self.done_event.is_set() or self._cancelled or self._server_closed:
                        break
        finally:
            self._close_server()

    def _close_server(self) -> None:
        with self._close_lock:
            if self._server_closed:
                return
            self._server_closed = True
            try:
                self._server.server_close()
            except Exception:
                pass

    def submit_callback_url_or_code(self, raw_input: str) -> None:
        """
        Accept either a full redirected callback URL (`http://127.0.0.1:.../oauth-callback?code=...&state=...`
        or `http://localhost:.../auth/callback?code=...&state=...`) OR a raw `code` string.
        Validates `state` when present, populates `callback_result`, and sets `done_event` immediately.
        """
        text = str(raw_input or "").strip()
        if not text:
            raise ValueError(tr("err_oauth_paste_empty"))

        is_url_or_query = (
            text.startswith(("http://", "https://", "/", "?"))
            or "code=" in text
            or "error=" in text
            or "&state=" in text
        )
        if is_url_or_query:
            if "://" in text or text.startswith("/"):
                parsed = urllib.parse.urlparse(text)
                query_str = parsed.query or parsed.fragment
            else:
                query_str = text.lstrip("?#")
            params = urllib.parse.parse_qs(query_str)
            err = (params.get("error") or [None])[0]
            if err:
                self.callback_result["error"] = str(err)
                self.done_event.set()
                self._close_server()
                raise ValueError(tr("err_oauth_callback_err", err=err))

            incoming_state = (params.get("state") or [None])[0]
            if incoming_state is not None and incoming_state != self.state:
                raise ValueError(tr("err_oauth_state_mismatch"))

            code = (params.get("code") or [None])[0]
            if not code or not str(code).strip():
                raise ValueError(tr("err_oauth_no_code"))

            self.callback_result["code"] = str(code).strip()
            self.callback_result["state"] = str(incoming_state or self.state)
            self.callback_result["error"] = None
        else:
            self.callback_result["code"] = text
            self.callback_result["state"] = self.state
            self.callback_result["error"] = None

        self.done_event.set()
        self._close_server()

    def cancel(self) -> None:
        """Cancel this OAuth session, wake any waiting worker immediately, and close loopback socket."""
        self._cancelled = True
        self.done_event.set()
        self._close_server()

    def wait_and_exchange(self, timeout: Optional[int] = None) -> Dict[str, Any]:
        """
        Wait for loopback HTTP callback OR manual URL/code submission, exchange PKCE code
        for tokens, persist strictly into `user_files/oauth_vault.json`, and return the account dict.
        """
        wait_timeout = max(1, int(timeout)) if timeout is not None else self._timeout
        self._deadline = max(self._deadline, time.time() + wait_timeout)

        try:
            self.done_event.wait(timeout=wait_timeout)
            if self._cancelled:
                raise InterruptedError(tr("err_oauth_cancelled"))
            if not self.done_event.is_set():
                raise TimeoutError(tr("err_oauth_timeout"))
            if self.callback_result.get("error"):
                raise RuntimeError(
                    tr("err_oauth_callback_err", err=self.callback_result["error"])
                )

            recv_state = self.callback_result.get("state")
            if recv_state is not None and recv_state != self.state:
                raise RuntimeError("OAuth state mismatch (CSRF protection).")

            code = str(self.callback_result.get("code") or "").strip()
            if not code:
                raise RuntimeError(tr("err_oauth_missing_code"))

            if self.provider == "antigravity_oauth":
                return self._exchange_antigravity(code)
            return self._exchange_codex(code)
        finally:
            self._close_server()

    def _exchange_antigravity(self, code: str) -> Dict[str, Any]:
        client_id, client_secret = _resolve_antigravity_oauth_credentials()
        broker_url = _resolve_antigravity_broker_url()

        if not client_secret and broker_url:
            broker_payload = json.dumps(
                {
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": self._code_verifier,
                    "client_id": client_id,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{broker_url}/oauth/antigravity/exchange",
                data=broker_payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": ANTIGRAVITY_OAUTH_USER_AGENT,
                },
                method="POST",
            )
        else:
            form_fields = {
                "client_id": client_id,
                "code": code,
                "code_verifier": self._code_verifier,
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect_uri,
            }
            if client_secret:
                form_fields["client_secret"] = client_secret
            token_form = urllib.parse.urlencode(form_fields).encode("utf-8")

            req = urllib.request.Request(
                GOOGLE_TOKEN_URL,
                data=token_form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": ANTIGRAVITY_OAUTH_USER_AGENT,
                },
                method="POST",
            )
        try:
            with urllib.request.urlopen(req, timeout=25, context=_create_ssl_context()) as resp:
                token_resp = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as http_err:
            err_body = http_err.read().decode("utf-8", errors="replace") if http_err.fp else ""
            err_lower = err_body.lower()
            if (not client_secret and not broker_url and ("client_secret" in err_lower or "client secret" in err_lower)) or "invalid_client" in err_lower:
                raise RuntimeError(
                    "Google OAuth requires an OAuth Broker URL (Cloudflare Worker) or antigravity_client_secret. "
                    "Configure OAuth Broker URL or Client Secret in Settings / user_files/config.json."
                ) from http_err
            raise RuntimeError(f"OAuth token exchange failed (HTTP {http_err.code}): {err_body[:240]}") from http_err

        if self._cancelled:
            raise InterruptedError(tr("err_oauth_cancelled"))

        access_token = str(token_resp.get("access_token") or "")
        refresh_token = str(token_resp.get("refresh_token") or "")
        expires_in = int(token_resp.get("expires_in") or 3599)
        expiry_timestamp = int(time.time()) + expires_in

        email = "antigravity_addon@gmail.com"
        name = "Antigravity Add-on User"
        try:
            u_req = urllib.request.Request(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                method="GET",
            )
            with urllib.request.urlopen(u_req, timeout=15, context=_create_ssl_context()) as u_resp:
                u_info = json.loads(u_resp.read().decode("utf-8", errors="replace"))
            email = str(u_info.get("email") or email)
            name = str(u_info.get("name") or email)
        except Exception:
            jwt_claims = _decode_jwt_payload(str(token_resp.get("id_token") or ""))
            email = str(jwt_claims.get("email") or email)
            name = str(jwt_claims.get("name") or email)

        project_id = resolve_cloudcode_project_id(access_token)
        session_id = str(uuid.uuid4())

        account = {
            "id": session_id,
            "addon_session_id": session_id,
            "email": email,
            "name": name,
            "project_id": project_id,
            "disabled": False,
            "isolated": True,
            "source_path": ADDON_OAUTH_VAULT_FILE,
            "last_used": int(time.time()),
            "token": {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_in": expires_in,
                "expiry_timestamp": expiry_timestamp,
                "token_type": "Bearer",
                "email": email,
                "project_id": project_id,
            },
        }
        _persist_antigravity_account_update(account)
        return account

    def _exchange_codex(self, code: str) -> Dict[str, Any]:
        codex_client_id = _resolve_codex_client_id()
        token_payload = json.dumps(
            {
                "client_id": codex_client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": self._code_verifier,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            CODEX_TOKEN_URL,
            data=token_payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25, context=_create_ssl_context()) as resp:
            token_resp = json.loads(resp.read().decode("utf-8", errors="replace"))

        if self._cancelled:
            raise InterruptedError(tr("err_oauth_cancelled"))

        access_token = str(token_resp.get("access_token") or "")
        refresh_token = str(token_resp.get("refresh_token") or "")
        expires_in = int(token_resp.get("expires_in") or 3600)
        expiry_timestamp = int(time.time()) + expires_in

        claims = _decode_jwt_payload(str(token_resp.get("id_token") or access_token))
        email = str(claims.get("email") or "codex_addon@openai.com")
        session_id = str(uuid.uuid4())

        saved = {
            "id": session_id,
            "account_id": session_id,
            "addon_session_id": session_id,
            "email": email,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": expires_in,
            "expiry_timestamp": expiry_timestamp,
            "isolated": True,
            "updated_at": int(time.time()),
        }
        _persist_codex_account_update(saved)
        return saved


def prepare_oauth_login_session(provider: str, timeout: int = 300) -> OAuthLoginSession:
    """Create a non-blocking Copy-Paste OAuth2 PKCE session without opening any browser."""
    return OAuthLoginSession(provider=provider, timeout=timeout)


def start_antigravity_browser_login(
    timeout: int = 300,
    open_browser: bool = False,
    on_auth_url: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Prepare an isolated Antigravity OAuth2 PKCE session (only opening browser if
    `open_browser=True` is explicitly passed) and wait for completion.
    """
    session = prepare_oauth_login_session("antigravity_oauth", timeout=timeout)
    if callable(on_auth_url):
        on_auth_url(session.auth_url)
    if open_browser:
        webbrowser.open(session.auth_url)
    return session.wait_and_exchange(timeout=timeout)


# ============================================================================
# 2. Codex Isolated OAuth Vault, Refresh, Revoke & Copy-Paste PKCE Login
# ============================================================================


def discover_codex_config() -> Dict[str, Any]:
    """
    Read isolated Codex OAuth sessions strictly from `user_files/oauth_vault.json`.
    Does NOT read any external host configuration or auth files.
    """
    vault = _load_isolated_vault()
    codex_accounts = [
        a for a in vault.get("codex_accounts", []) if isinstance(a, dict) and a.get("isolated", True)
    ]

    cached_models = ConfigManager.get_cached_models("codex_oauth")
    default_model = ConfigManager.get_model("codex_oauth")

    info: Dict[str, Any] = {
        "discovered": bool(codex_accounts),
        "isolated": True,
        "auth_mode": "addon_isolated_oauth" if codex_accounts else "",
        "email": "",
        "account_id": "",
        "access_token": "",
        "refresh_token": "",
        "expiry_timestamp": 0,
        "default_model": default_model,
        "models": list(cached_models),
        "accounts": codex_accounts,
    }

    if codex_accounts:
        primary = codex_accounts[0]
        info["email"] = str(primary.get("email") or "codex_addon@openai.com")
        info["account_id"] = str(primary.get("id") or primary.get("account_id") or "")
        info["access_token"] = str(primary.get("access_token") or "")
        info["refresh_token"] = str(primary.get("refresh_token") or "")
        info["expiry_timestamp"] = int(primary.get("expiry_timestamp") or 0)

    return info


def _persist_codex_account_update(account: Dict[str, Any]) -> None:
    """Save an isolated Codex OAuth account into `user_files/oauth_vault.json`."""
    vault = _load_isolated_vault()
    existing = list(vault.get("codex_accounts", []))
    account = dict(account)
    account["isolated"] = True
    account["source_path"] = ADDON_OAUTH_VAULT_FILE
    account.setdefault("addon_session_id", str(uuid.uuid4()))

    updated = False
    for idx, item in enumerate(existing):
        if isinstance(item, dict) and (
            item.get("id") == account.get("id")
            or str(item.get("email", "")).lower() == str(account.get("email", "")).lower()
        ):
            existing[idx] = account
            updated = True
            break
    if not updated:
        existing.append(account)

    vault["codex_accounts"] = existing
    _save_isolated_vault(vault)


def refresh_codex_token(refresh_token: Optional[str] = None, timeout: int = 20) -> Dict[str, Any]:
    """Refresh an isolated OpenAI Codex OAuth token at https://auth.openai.com/oauth/token."""
    codex_info = discover_codex_config()
    if not refresh_token:
        refresh_token = str(codex_info.get("refresh_token") or "").strip()
    if not refresh_token:
        raise ValueError(tr("err_codex_no_session_refresh"))

    codex_client_id = _resolve_codex_client_id()
    payload = json.dumps(
        {
            "client_id": codex_client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        CODEX_TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_create_ssl_context()) as resp:
        token_data = json.loads(resp.read().decode("utf-8", errors="replace"))

    access_token = str(token_data.get("access_token") or "")
    new_refresh = str(token_data.get("refresh_token") or refresh_token)
    expires_in = int(token_data.get("expires_in") or 3600)
    expiry_timestamp = int(time.time()) + expires_in

    claims = _decode_jwt_payload(str(token_data.get("id_token") or access_token))
    email = str(claims.get("email") or codex_info.get("email") or "codex_addon@openai.com")
    acc_id = str(claims.get("sub") or codex_info.get("account_id") or str(uuid.uuid4()))

    saved = {
        "id": acc_id,
        "account_id": acc_id,
        "addon_session_id": acc_id,
        "email": email,
        "access_token": access_token,
        "refresh_token": new_refresh,
        "expires_in": expires_in,
        "expiry_timestamp": expiry_timestamp,
        "isolated": True,
        "updated_at": int(time.time()),
    }
    _persist_codex_account_update(saved)
    return saved


def start_codex_browser_login(
    timeout: int = 300,
    open_browser: bool = False,
    on_auth_url: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """
    Prepare an isolated OpenAI Codex OAuth2 PKCE session (only opening browser if
    `open_browser=True` is explicitly passed) and wait for completion.
    """
    session = prepare_oauth_login_session("codex_oauth", timeout=timeout)
    if callable(on_auth_url):
        on_auth_url(session.auth_url)
    if open_browser:
        webbrowser.open(session.auth_url)
    return session.wait_and_exchange(timeout=timeout)


# ============================================================================
# 3. Account Logout / Revocation & Vault Cleanup
# ============================================================================


def logout_oauth_account(
    provider: str,
    account_id: Optional[str] = None,
    revoke_remote: bool = True,
) -> int:
    """
    Remove an isolated OAuth session (or all sessions if account_id is None/'all')
    for `provider` from `user_files/oauth_vault.json`, optionally revoking tokens remotely.
    Returns the number of removed sessions.
    """
    vault = _load_isolated_vault()
    removed = 0

    if provider == "antigravity_oauth":
        kept: List[Dict[str, Any]] = []
        for acc in vault.get("antigravity_accounts", []):
            if not isinstance(acc, dict):
                continue
            match = (
                not account_id
                or account_id in ("all", "auto", "auto_rotate")
                or acc.get("id") == account_id
                or str(acc.get("email", "")).lower() == str(account_id).lower()
            )
            if match:
                removed += 1
                if revoke_remote:
                    tok = (acc.get("token") or {}).get("refresh_token") or (
                        acc.get("token") or {}
                    ).get("access_token")
                    if tok:
                        try:
                            rev_url = f"{GOOGLE_REVOKE_URL}?{urllib.parse.urlencode({'token': str(tok)})}"
                            req = urllib.request.Request(
                                rev_url,
                                data=b"",
                                headers={"Content-Type": "application/x-www-form-urlencoded"},
                                method="POST",
                            )
                            urllib.request.urlopen(req, timeout=6, context=_create_ssl_context()).close()
                        except Exception:
                            pass
            else:
                kept.append(acc)
        vault["antigravity_accounts"] = kept

    elif provider == "codex_oauth":
        kept_codex: List[Dict[str, Any]] = []
        for acc in vault.get("codex_accounts", []):
            if not isinstance(acc, dict):
                continue
            match = (
                not account_id
                or account_id in ("all", "auto", "auto_rotate")
                or acc.get("id") == account_id
                or acc.get("account_id") == account_id
                or str(acc.get("email", "")).lower() == str(account_id).lower()
            )
            if match:
                removed += 1
            else:
                kept_codex.append(acc)
        vault["codex_accounts"] = kept_codex

    _save_isolated_vault(vault)
    return removed


# ============================================================================
# 4. Unified OAuthManager Facade for UI & AI Client
# ============================================================================


class OAuthManager:
    """High-level isolated OAuth session manager used by UI dialogs and AIClient."""

    def __init__(self, config_manager: Optional[ConfigManager] = None) -> None:
        self.config = config_manager or ConfigManager()

    @classmethod
    def get_vault_path(cls) -> str:
        return ADDON_OAUTH_VAULT_FILE

    @classmethod
    def is_strictly_isolated(cls) -> bool:
        vault = _load_isolated_vault()
        return bool(vault.get("isolated", True))

    # --- Antigravity isolated methods ---

    @classmethod
    def get_antigravity_accounts(cls, include_disabled: bool = False) -> List[Dict[str, Any]]:
        return discover_antigravity_accounts(include_disabled=include_disabled)

    @classmethod
    def discover_antigravity_accounts(cls, include_disabled: bool = False) -> List[Dict[str, Any]]:
        return discover_antigravity_accounts(include_disabled=include_disabled)

    @classmethod
    def list_antigravity_accounts(cls, include_disabled: bool = False) -> List[Dict[str, Any]]:
        return discover_antigravity_accounts(include_disabled=include_disabled)

    @classmethod
    def refresh_antigravity_account(cls, account: Dict[str, Any]) -> Dict[str, Any]:
        return refresh_antigravity_token(account)

    @classmethod
    def get_valid_antigravity_account(
        cls,
        preferred_id: Optional[str] = None,
        exclude_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Return an isolated Antigravity account from the add-on vault with a fresh access_token.
        """
        accounts = discover_antigravity_accounts(include_disabled=False)
        if not accounts:
            raise RuntimeError(tr("err_ag_no_session"))

        excluded = set(exclude_ids or [])
        pref = (preferred_id or ConfigManager.get_active_account_id() or "").strip()

        ordered: List[Dict[str, Any]] = []
        if pref and pref not in ("auto", "auto_rotate"):
            for acc in accounts:
                if (
                    acc.get("id") == pref
                    or str(acc.get("email", "")).lower() == pref.lower()
                ) and acc.get("id") not in excluded:
                    ordered.append(acc)
        for acc in accounts:
            if acc not in ordered and acc.get("id") not in excluded and acc.get("email") not in excluded:
                ordered.append(acc)

        if not ordered:
            ordered = list(accounts)

        last_err: Optional[Exception] = None
        for acc in ordered:
            try:
                return ensure_valid_antigravity_token(acc)
            except Exception as e:
                last_err = e
                continue

        raise RuntimeError(tr("err_ag_token_refresh_failed", err=last_err))

    @classmethod
    def prepare_oauth_login_session(cls, provider: str, timeout: int = 300) -> OAuthLoginSession:
        return prepare_oauth_login_session(provider=provider, timeout=timeout)

    @classmethod
    def start_antigravity_browser_login(
        cls,
        timeout: int = 300,
        open_browser: bool = False,
        on_auth_url: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        return start_antigravity_browser_login(
            timeout=timeout, open_browser=open_browser, on_auth_url=on_auth_url
        )

    # --- Codex isolated methods ---

    @classmethod
    def get_codex_config(cls) -> Dict[str, Any]:
        return discover_codex_config()

    @classmethod
    def discover_codex_config(cls) -> Dict[str, Any]:
        return discover_codex_config()

    @classmethod
    def get_codex_accounts(cls) -> List[Dict[str, Any]]:
        info = discover_codex_config()
        raw_accounts = info.get("accounts") or []
        result: List[Dict[str, Any]] = []
        for acc in raw_accounts:
            if not isinstance(acc, dict):
                continue
            acc_id = str(acc.get("id") or acc.get("account_id") or "")
            email = str(acc.get("email") or "codex_addon@openai.com")
            result.append(
                {
                    "id": acc_id,
                    "account_id": acc_id,
                    "email": email,
                    "name": f"{email} (Phiên Add-on Riêng)",
                    "auth_mode": "Isolated OAuth",
                    "isolated": True,
                    "has_token": bool(acc.get("access_token")),
                }
            )
        return result

    @classmethod
    def discover_codex_accounts(cls) -> List[Dict[str, Any]]:
        return cls.get_codex_accounts()

    @classmethod
    def list_codex_accounts(cls) -> List[Dict[str, Any]]:
        return cls.get_codex_accounts()

    @classmethod
    def get_codex_status(cls) -> Dict[str, Any]:
        return discover_codex_config()

    @classmethod
    def get_codex_models(cls) -> List[str]:
        return ConfigManager.get_cached_models("codex_oauth")

    @classmethod
    def start_codex_browser_login(
        cls,
        timeout: int = 300,
        open_browser: bool = False,
        on_auth_url: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        return start_codex_browser_login(
            timeout=timeout, open_browser=open_browser, on_auth_url=on_auth_url
        )

    @classmethod
    def refresh_codex_token(cls, refresh_token: Optional[str] = None) -> Dict[str, Any]:
        return refresh_codex_token(refresh_token=refresh_token)

    @classmethod
    def logout_account(
        cls,
        provider: str,
        account_id: Optional[str] = None,
        revoke_remote: bool = True,
    ) -> int:
        return logout_oauth_account(
            provider=provider, account_id=account_id, revoke_remote=revoke_remote
        )

    @classmethod
    def get_accounts_for_provider(cls, provider: Optional[str] = None) -> List[Dict[str, Any]]:
        prov = provider or ConfigManager.get_provider()
        if prov == "antigravity_oauth":
            return cls.get_antigravity_accounts()
        if prov == "codex_oauth":
            return cls.get_codex_accounts()
        return [
            {
                "id": "custom_endpoint",
                "email": ConfigManager.get_custom_base_url(),
                "name": f"Endpoint: {ConfigManager.get_custom_base_url()}",
            }
        ]
