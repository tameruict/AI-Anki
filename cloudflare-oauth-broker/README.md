# Anki AI Supporter — Cloudflare Worker OAuth Broker

A tiny zero-dependency Cloudflare Worker that holds `ANTIGRAVITY_CLIENT_SECRET` strictly as an encrypted Cloudflare Worker Secret so the Anki add-on and public GitHub repository contain **zero embedded client secrets**.

## Endpoints
- `GET /health` — Readiness check (`configured: true` once secret is set)
- `POST /oauth/antigravity/exchange` — Exchanges a loopback OAuth2 PKCE `code` for Google tokens
- `POST /oauth/antigravity/refresh` — Refreshes an expired `access_token` using `refresh_token`

## Deploy (2 commands)
```powershell
cd cloudflare-oauth-broker
wrangler deploy
wrangler secret put ANTIGRAVITY_CLIENT_SECRET
```

Then copy your deployed Worker URL (`https://anki-ai-oauth-broker.<your-subdomain>.workers.dev`) into:
- Anki **Settings → 1. Antigravity OAuth → OAuth Client ID / Secret → OAuth Broker URL**, OR
- `ANKI_AI_ANTIGRAVITY_BROKER_URL` environment variable / `.env`, OR
- `DEFAULT_ANTIGRAVITY_BROKER_URL` in `anki_ai_supporter/oauth_providers.py` if you want `.ankiaddon` builds to use your public Worker URL by default.
