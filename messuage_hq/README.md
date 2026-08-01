# Messuage HQ

> *Messuage* (pronounced like *message*) is Middle English for a dwelling house and its grounds. The name is deliberate: a messaging app for your house.

A graphical AI chat interface for Home Assistant. Talk to Claude, Gemini, or OpenAI from your phone with a proper messaging UI — right inside the HA companion app.

> ⚠️ **Migrating from Claude Code Messages?** This is a new addon — you must **uninstall Claude Code Messages and install Messuage HQ** from the store. It cannot be delivered as an automatic update. Your conversations are safe. See [MIGRATION.md](MIGRATION.md) for the full step-by-step guide.

![icon](logo.png)

> **Transparency:** this app was built with the help of Claude Code itself. Flagging upfront because I know some people prefer to avoid AI-assisted projects. The architecture and the security rules are mine; a lot of the implementation was a collaboration with the AI. The full security model is in [SECURITY.md](SECURITY.md) and all the code is open in this repo.

## Why

The existing terminal-based Claude apps work, but they're rough on mobile:

- xterm.js is hard to copy/paste from on iOS
- No image attachments
- No clean way to cancel mid-generation
- Permission prompts mixed in with chat output
- No progress visibility

This app wraps the same `claude` CLI but gives it a proper chat UI: bubbles, code blocks with copy buttons, image attachments, explicit Stop button, and inline approve/reject cards for permission prompts.

## Screenshots

| Drawer | Chat with tools | Automation prompt |
|---|---|---|
| ![Drawer](screenshots/drawer.jpeg) | ![Chat with tools](screenshots/chat-with-tools.jpeg) | ![Automation prompt](screenshots/automation-prompt.jpeg) |
| Sessions grouped under projects with created-date subtitles | A turn that calls Bash and an MCP tool, with inline permission cards | Asking Claude to add a motion-triggered automation |

## Requirements

**AI provider — choose one**

- **Claude** (default) — a Claude account with an active Pro, Max, or Team subscription. Sign in via OAuth; no API key needed. Sign up at [claude.com](https://claude.com).
- **Gemini** (beta) — a Google AI API key with access to the Gemini API.
- **OpenAI** (beta) — an OpenAI API key.

**Optional but recommended**

- A **Home Assistant long-lived access token**, if you want the AI to read entity states, call services, edit automations/scripts/dashboards, or trigger backups.
  - Generate one from **HA → Profile (your avatar) → Security → Long-lived access tokens → Create token**
  - Paste it into the app under **Settings → Home Assistant integration**

## Features

### Chat
- **Modern chat UI** — chat bubbles, code blocks with copy buttons, inline permission cards
- **Multiple conversations** — drawer-based session list grouped by project
- **Image attachments** — paste from clipboard, pick from camera roll, or upload a file
- **Markdown rendering** — fenced code blocks, bold/italic/lists/links
- **SVG rendering** — AI-generated SVG diagrams and mockups render inline in the chat
- **Stop button** — cancel mid-generation without killing the session
- **Resume** — sessions survive CLI exits and app restarts; a banner confirms when a session picks up mid-conversation
- **Saved plans** — save plan-mode plans and reload them in future sessions

### AI providers
- **Claude** (default) — sign in via OAuth; uses your Pro/Max/Team subscription with no API key
- **Gemini** and **OpenAI** (beta) — bring your own API key; switchable per session in Settings

### Model & usage
- **Model picker** — choose your Claude model (Sonnet, Opus, Haiku, etc.) from inside the app
- **Effort level** — set the reasoning effort (low / medium / high) per session
- **Live token counter** — see thinking tokens stream in real time during generation
- **Context window indicator** — visual usage bar with a warning and "Summarise & start fresh" CTA as the window fills

### Permissions & security
- **Permission cards** — inline Approve / Always allow / Reject for Bash and WebFetch
- **Destructive-op protection** — type-to-confirm for dangerous commands; protected files auto-snapshot before any edit
- **Built-in security policy** — hard-coded rules that block credential reads, destructive Bash, etc. Viewable in Settings
- **Audit log** — every tool call (allowed and blocked) appended to `/config/messuage-hq-audit.log`; viewable in the Settings audit dashboard

### Home Assistant integration
- **Entity & service access** — read states, call services, edit automations, trigger backups

## Installation

1. In Home Assistant: **Settings → Apps → Install apps** (blue button) → **⋮ → Repositories**
2. Paste `https://github.com/covertconvert/home-assistant-addons` → **Add**
3. Refresh the store; find **Messuage HQ** under "Home Assistant Apps"
4. Install → Start → open from the sidebar

## First-run setup

**Using Claude (default)**
1. On first open the app will prompt you to authenticate
2. It opens a Claude OAuth link — sign in on the Anthropic site and paste the code back into the app
3. Token is saved to `/config/claude-config/` and persists across app updates

**Using Gemini or OpenAI**
1. Open **Settings → AI provider**
2. Select Gemini or OpenAI and paste your API key
3. Save — the app will use that provider for new sessions immediately

**Connecting to Home Assistant (recommended for all providers)**
1. Open **Settings → Home Assistant integration**
2. Paste your HA URL (e.g. `http://homeassistant.local:8123`) and your long-lived token
3. Toggle the integration on — the AI can now read entity states, call services, and edit your automations

## Configuration options

| Option | Default | Description |
|---|---|---|
| `CLAUDE_WORKDIR` | `/config` | Working directory the CLI is launched in. All Claude tool calls are scoped here. |
| `AUDIT_LOG` | `/config/messuage-hq-audit.log` | Where to append the tool-call audit log. |
| `MAX_SESSIONS` | `20` | Maximum number of concurrent sessions before old ones are evicted. |

## Settings (in-app)

- **AI provider** — switch between Claude (OAuth), Gemini (beta), or OpenAI (beta) — API key required for non-Claude providers
- **Model** — pick which model to use (Sonnet, Opus, Haiku, etc.)
- **Effort level** — set reasoning effort (low / medium / high)
- **Ask before Bash** (default ON) — show a permission card before any shell command
- **Ask before WebFetch** (default ON) — show a permission card before any outbound HTTP fetch
- **Custom CLAUDE.md notes** — appended to the CLAUDE.md Claude sees, for project-wide guidance
- **Home Assistant integration** — paste your HA URL and long-lived token to enable entity/service access
- **Notify devices** — push a notification to your phone when a turn completes while the app is in the background
- **Audit log** — browse the tool-call audit log and configure retention from inside the app
- **View built-in security policy** — opens the hard-coded rules in a modal

## Security

Hard rules can't be bypassed even by an in-app approval. See [SECURITY.md](SECURITY.md) for the full list. Summary:

- Secrets/tokens/credentials are never readable (including your HA token and the app's own OAuth)
- Destructive Bash (`rm -rf`, `git reset --hard`, `ha core restart`, etc.) is blocked outright
- Protected files (`configuration.yaml`, `automations.yaml`, etc.) auto-snapshot to `<file>.bak.<timestamp>` before any edit
- Every tool call is appended to an audit log at `/config/messuage-hq-audit.log`
- No telemetry, ever

⚠ Make sure your Home Assistant instance is backed up before connecting Claude to it. AI can make mistakes — automations, scripts, and dashboards can be modified or deleted.

## Credit

Inspired by [Claude Terminal for Home Assistant](https://github.com/heytcass/home-assistant-addons) by heytcass. This is a from-scratch implementation, not a fork — it uses an SSE-based chat protocol instead of xterm.js to give a better mobile UX.

## Acknowledgements

This add-on is the chat UI, session plumbing, permission system, and HA glue — all written from scratch. The heavy lifting on a few external pieces is done by:

- **[Claude Code CLI](https://github.com/anthropics/claude-code)** by Anthropic — the agent itself. Messuage HQ spawns and wraps `claude` in stream-json mode.
- **[ha-mcp](https://github.com/homeassistant-ai/ha-mcp)** by Julien ([@julienld](https://github.com/julienld)) and the homeassistant-ai contributors — the Model Context Protocol server that lets Claude read entity states, call services, and edit HA config when you enable the Home Assistant integration. Launched on demand via `uvx ha-mcp`. MIT-licensed.
- **[FastAPI](https://github.com/fastapi/fastapi)** + **[sse-starlette](https://github.com/sysid/sse-starlette)** — the backend server and the SSE streaming layer.
- **[uv / uvx](https://github.com/astral-sh/uv)** by Astral — used to fetch and run `ha-mcp` without polluting the addon image.

All listed projects are independent of Messuage HQ and carry their own licenses. Full per-dependency license breakdown is in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Coming soon — Messuage Bridge (iOS)

A native iOS app, **Messuage Bridge**, is in development. It will connect directly to your Home Assistant instance without needing to open the HA companion app, with a purpose-built interface for Messuage HQ.

Join the TestFlight beta: https://testflight.apple.com/join/FrVnK1br

## License

MIT — see [LICENSE](LICENSE).
