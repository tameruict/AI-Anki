/**
 * Cloudflare Worker OAuth Broker for Anki AI Supporter (Antigravity OAuth).
 *
 * Keeps ANTIGRAVITY_CLIENT_SECRET strictly in Cloudflare Worker Secrets
 * (`wrangler secret put ANTIGRAVITY_CLIENT_SECRET`) so the Anki add-on and
 * public GitHub repository contain zero embedded OAuth client secrets.
 */

const GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";
const DEFAULT_CLIENT_ID =
  "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com";
const NATIVE_OAUTH_USER_AGENT = "vscode/1.X.X (Antigravity/4.3.0)";
const MAX_BODY_BYTES = 16 * 1024;

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

async function readBoundedJson(request) {
  const contentLength = Number(request.headers.get("content-length") || "0");
  if (Number.isFinite(contentLength) && contentLength > MAX_BODY_BYTES) {
    throw new Error("payload_too_large");
  }
  const reader = request.body?.getReader();
  if (!reader) {
    return {};
  }
  const chunks = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > MAX_BODY_BYTES) {
      await reader.cancel();
      throw new Error("payload_too_large");
    }
    chunks.push(value);
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  const text = new TextDecoder().decode(merged).trim();
  if (!text) return {};
  return JSON.parse(text);
}

function isAllowedLoopbackRedirectUri(rawUri) {
  try {
    const parsed = new URL(String(rawUri || ""));
    if (parsed.protocol !== "http:") return false;
    if (parsed.hostname !== "127.0.0.1" && parsed.hostname !== "localhost") {
      return false;
    }
    return parsed.pathname === "/oauth-callback";
  } catch {
    return false;
  }
}

async function forwardGoogleTokenRequest(params) {
  const upstream = await fetch(GOOGLE_TOKEN_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
      Accept: "application/json",
      "User-Agent": NATIVE_OAUTH_USER_AGENT,
    },
    body: new URLSearchParams(params).toString(),
  });

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type":
        upstream.headers.get("content-type") || "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "GET" && (path === "/" || path === "/health")) {
      return jsonResponse({
        ok: true,
        service: "anki-ai-oauth-broker",
        configured: Boolean(env.ANTIGRAVITY_CLIENT_SECRET),
        client_id_configured: Boolean(env.ANTIGRAVITY_CLIENT_ID || DEFAULT_CLIENT_ID),
      });
    }

    if (request.method !== "POST") {
      return jsonResponse({ error: "method_not_allowed" }, 405);
    }

    const clientId = String(env.ANTIGRAVITY_CLIENT_ID || DEFAULT_CLIENT_ID).trim();
    const clientSecret = String(env.ANTIGRAVITY_CLIENT_SECRET || "").trim();
    if (!clientSecret) {
      return jsonResponse(
        {
          error: "broker_not_configured",
          error_description:
            "ANTIGRAVITY_CLIENT_SECRET is not set on this Worker. Run: wrangler secret put ANTIGRAVITY_CLIENT_SECRET",
        },
        503
      );
    }

    let body;
    try {
      body = await readBoundedJson(request);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "invalid_json";
      return jsonResponse(
        { error: msg === "payload_too_large" ? "payload_too_large" : "invalid_json" },
        msg === "payload_too_large" ? 413 : 400
      );
    }

    if (path === "/oauth/antigravity/exchange") {
      const code = String(body.code || "").trim();
      const redirectUri = String(body.redirect_uri || "").trim();
      const codeVerifier = String(body.code_verifier || "").trim();

      if (!code || !isAllowedLoopbackRedirectUri(redirectUri)) {
        return jsonResponse(
          {
            error: "invalid_request",
            error_description:
              "code and a loopback http://127.0.0.1:<port>/oauth-callback redirect_uri are required.",
          },
          400
        );
      }

      const params = {
        client_id: clientId,
        client_secret: clientSecret,
        code,
        redirect_uri: redirectUri,
        grant_type: "authorization_code",
      };
      if (codeVerifier) {
        params.code_verifier = codeVerifier;
      }

      console.log(JSON.stringify({ event: "oauth_exchange", has_pkce: Boolean(codeVerifier) }));
      return forwardGoogleTokenRequest(params);
    }

    if (path === "/oauth/antigravity/refresh") {
      const refreshToken = String(body.refresh_token || "").trim();
      if (!refreshToken) {
        return jsonResponse(
          { error: "invalid_request", error_description: "refresh_token is required." },
          400
        );
      }

      console.log(JSON.stringify({ event: "oauth_refresh" }));
      return forwardGoogleTokenRequest({
        client_id: clientId,
        client_secret: clientSecret,
        refresh_token: refreshToken,
        grant_type: "refresh_token",
      });
    }

    return jsonResponse({ error: "not_found" }, 404);
  },
};
