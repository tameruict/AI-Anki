<div align="center">

# ✨ Anki AI Supporter

**Ultra-compact AI flashcard generator, 1-click auto-fill engine & deck studio for Anki Desktop (Qt6)**  
*Isolated OAuth2 PKCE vault · Multi-provider LLMs · Smart deck schema learning · Auto images & multilingual voice audio*

<p>
  <a href="https://github.com/tameruict/AI-Anki/releases/latest">
    <img src="https://img.shields.io/github/v/release/tameruict/AI-Anki?style=for-the-badge&color=14b8a6&label=Release" alt="Latest Release" />
  </a>
  <a href="https://github.com/tameruict/AI-Anki/stargazers">
    <img src="https://img.shields.io/github/stars/tameruict/AI-Anki?style=for-the-badge&color=f59e0b&label=Stars" alt="GitHub Stars" />
  </a>
  <a href="https://apps.ankiweb.net/">
    <img src="https://img.shields.io/badge/Anki-Qt6%20%7C%2023.10%2B-0284c7?style=for-the-badge&logo=anki&logoColor=white" alt="Anki Qt6" />
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-22c55e?style=for-the-badge" alt="MIT License" />
  </a>
  <a href="https://buymeacoffee.com/tameruict">
    <img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-tameruict-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black" alt="Buy Me a Coffee" />
  </a>
</p>

<p>
  <a href="#-showcase">Showcase</a> ·
  <a href="#-features">Features</a> ·
  <a href="#-installation">Installation</a> ·
  <a href="#%EF%B8%8F-keyboard-shortcuts">Shortcuts</a> ·
  <a href="#-architecture">Architecture</a> ·
  <a href="#-star-history">Star History</a> ·
  <a href="#-support">Support</a>
</p>

</div>

---

## 📸 Showcase

<table>
  <tr>
    <td align="center" width="52%">
      <img src="docs/assets/deck-browser-bar.png" alt="Slim 1-Row Deck Browser Pill Bar" />
      <br />
      <sub><b>Slim 1-Row Deck Browser Pill Bar</b> — Pick a deck, type a word (or leave blank), press <code>Enter</code> or click <b>⚡ +1 Word</b> to generate & save immediately.</sub>
    </td>
    <td align="center" width="48%">
      <img src="docs/assets/settings-dialog.png" alt="Anki AI Settings — Isolated OAuth & Rules" />
      <br />
      <sub><b>Isolated OAuth Vault & Card Rules</b> — Separate Antigravity OAuth, Codex OAuth & Custom Base URL sessions, live model discovery, and language rules.</sub>
    </td>
  </tr>
</table>

---

## 🚀 Features

| Capability | What It Does |
| :--- | :--- |
| **1-Row Minimal Footprint** | Adds a slim pill bar directly inside Anki's Deck Browser (`max-width: 680px`) and a `34px` toolbar strip in the Add/Edit Editor — zero startup dock clutter. |
| **1-Click Card Creation & Auto-Fill** | Type a word and hit `Enter` (or leave empty and click **⚡ +1 Word**) to generate a complete, non-duplicate flashcard straight into your target deck. |
| **AI Deck Studio (`Ctrl+Shift+A`)** | Batch-generate multiple cards by topic, target language, or deck context with a preview table and **1-Click Generate & Save**. |
| **Modeless Chat Box & In-Chat Cards (`Ctrl+Shift+C`)** | Ask vocabulary meanings in multi-turn chat (`MeaningChatPane`) and create flashcards directly via `/card`, `/add`, or natural language with full-deck duplicate guard & 1-click **Undo**. |
| **100% Isolated OAuth Vault** | Private PKCE OAuth2 sessions for **Antigravity** and **OpenAI Codex** stored exclusively in `anki_ai_supporter/user_files/oauth_vault.json`. Never reads or overwrites external CLI/IDE credentials, never forces browser auto-open (copyable OAuth link + loopback/manual callback). |
| **Custom OpenAI-Compatible Endpoint** | Connect any local or remote `/v1/chat/completions` or `/v1/responses` provider with zero credential leakage and instant `0ms` tab switching + async model discovery. |
| **Smart Deck Schema & Duplicate Guard** | Inspects each deck's Note Type (from 2-field Basic up to 12-field TOEIC or custom schemas), matches existing card style, and checks existing notes to skip duplicates. |
| **Rich Media & Multilingual Voice** | Automatically fetches illustrations and native TTS `.mp3` audio for both headwords and example sentences directly into Anki's `collection.media` (`EN`, `ZH`, `JA`, `KO`, `FR`, `DE`, `ES`, `VI`, etc.). |
| **Chinese + Pinyin + Han-Viet Engine** | Dedicated 14-field template (`Anki AI Chinese`) with large Hanzi, tone-marked Pinyin, Han-Viet badges, per-sentence Pinyin, and collision-free `zh-CN` audio slugs. |
| **8 UI Languages & WCAG 2.1 AA Themes** | Instant live switching between **English, Tiếng Việt, 中文, 日本語, 한국어, Español, Français, Deutsch** across Light and Dark palettes. |

---

## 📦 Installation

### Option 1 — One-Click `.ankiaddon` (Recommended)
1. Download `anki_ai_supporter.ankiaddon` from the [**Latest GitHub Release**](https://github.com/tameruict/AI-Anki/releases/latest).
2. Double-click the file (or open Anki → `Tools` → `Add-ons` → `Install from file...`).
3. Restart Anki. You will see the **AI Pill Bar** on the Deck Browser and **Tools → AI Deck Studio / Docked AI Box / Anki AI Settings**.

### Option 2 — Windows PowerShell Installer (From Source)
```powershell
git clone https://github.com/tameruict/AI-Anki.git
cd AI-Anki
.\scripts\install_to_anki.ps1
```
> Existing `user_files/config.json` and `user_files/oauth_vault.json` are preserved across updates.

### Option 3 — Build `.ankiaddon` Archive Yourself
```bash
python scripts/package_addon.py
# Output: dist/anki_ai_supporter.ankiaddon
```

### 🔐 OAuth Configuration & Zero Embedded Secrets
This repository ships with **zero embedded OAuth client secrets**.
- **Antigravity OAuth** uses the public OAuth Client ID together with the companion [Cloudflare Worker OAuth Broker](cloudflare-oauth-broker/README.md) (or your own broker URL / `ANKI_AI_ANTIGRAVITY_CLIENT_SECRET` via `.env` / Settings).
- **OpenAI Codex OAuth** uses public PKCE login out of the box (overridable via `ANKI_AI_CODEX_CLIENT_ID`).
- **Custom Base URL** works out of the box with any OpenAI-compatible local or remote endpoint.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Surface | Action |
| :--- | :--- | :--- |
| `Enter` | Deck Browser Pill Bar | Generate & add 1 new card to selected deck (auto-picks a word if empty) |
| `Ctrl+Shift+G` | Add / Edit Card Editor | **⚡ AI Fill** — populate all remaining fields from the headword |
| `Ctrl+Shift+A` | Global (Anki Main Window) | Open **AI Deck Studio** for batch generation & preview |
| `Ctrl+Shift+C` | Global (Anki Main Window) | Open modeless **Vocabulary Chat & In-Chat Card Box** |
| `Ctrl+Shift+B` | Global (Anki Main Window) | Toggle opt-in **Docked AI Box** side panel |

---

## 🧩 Architecture

```mermaid
flowchart TD
    subgraph UI["Ultra-Compact UI Layer (PyQt6 / aqt)"]
        DeckBar["Deck Browser 1-Row Pill Bar"]
        EditorStrip["Editor 1-Row Strip (Ctrl+Shift+G)"]
        StudioDlg["AI Deck Studio (Ctrl+Shift+A)"]
        DockWidget["Opt-in Side Dock (Ctrl+Shift+B)"]
        SettingsDlg["OAuth, Model & Rule Settings"]
    end

    subgraph Core["Card Generation & Media Engine"]
        Worker["QThread Async Worker"]
        CardGen["CardGenerator (Schema Detection & Duplicate Guard)"]
        Media["MediaEnrichment (Images + Multilingual TTS Audio)"]
    end

    subgraph Auth["Isolated Auth Vault (user_files/oauth_vault.json)"]
        AgOAuth["Antigravity OAuth2 PKCE"]
        CodexOAuth["Codex OAuth2 PKCE"]
        CustomUrl["Custom Base URL Client"]
    end

    DeckBar --> Worker
    EditorStrip --> Worker
    StudioDlg --> Worker
    DockWidget --> Worker
    Worker --> CardGen
    CardGen --> Media
    CardGen --> AgOAuth
    CardGen --> CodexOAuth
    CardGen --> CustomUrl
    SettingsDlg <--> Auth
```

---

## ⭐ Star History

If **Anki AI Supporter** saves you time building decks, consider giving the repo a ⭐ — it helps others discover the project!

<div align="center">
  <a href="https://www.star-history.com/#tameruict/AI-Anki&Date">
   <picture>
     <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=tameruict/AI-Anki&type=Date&theme=dark" />
     <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=tameruict/AI-Anki&type=Date" />
     <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=tameruict/AI-Anki&type=Date" />
   </picture>
  </a>
</div>

---

## ☕ Support

Building and maintaining Anki add-ons, multi-provider OAuth flows, and media pipelines takes time. If this tool levels up your spaced-repetition workflow, you can support future updates with a coffee:

<div align="center">
  <a href="https://buymeacoffee.com/tameruict" target="_blank">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="50" />
  </a>
  <br /><br />
  <sub><a href="https://buymeacoffee.com/tameruict">buymeacoffee.com/tameruict</a></sub>
</div>

---

## 📚 Additional Docs & License

- [Technical & UX Specification (EGM v2.0 – v2.6)](docs/EGM_SPEC.md)
- [Cloudflare Worker OAuth Broker Guide](cloudflare-oauth-broker/README.md)
- [Design System Tokens](design-system/anki-ai-supporter/MASTER.md)
- Licensed under the [MIT License](LICENSE).
