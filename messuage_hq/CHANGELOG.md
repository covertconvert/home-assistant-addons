# Changelog

> ⚠️ **Migrating from Claude Code Messages?** This is a new addon — you must **uninstall Claude Code Messages and install Messuage HQ** from the store. It cannot be delivered as an automatic update. Your conversations are safe. See [MIGRATION.md](MIGRATION.md) for the full step-by-step guide.

All notable changes for **Messuage HQ**. Format roughly follows [Keep a Changelog](https://keepachangelog.com/).

## [1.3.0]

### Added
- **Multi-provider AI** — switch between Claude (OAuth), Gemini (beta), and OpenAI (beta) from Settings; non-Claude providers use your own API key
- **Messuage HQ rebrand** — renamed from Claude Code Messages; new icon and logo; slug updated to `messuage_hq`
- **MIGRATION.md** — step-by-step guide for existing Claude Code Messages users
- **Messuage Bridge iOS app** — native iOS companion app now in TestFlight beta: https://testflight.apple.com/join/FrVnK1br

### Fixed
- MCP token going stale after HA long-lived token rotation — now refreshes automatically

---

## [1.2.0] — 2026-06-25

### Added
- **Updated UI** — frosted glass drawer, accent-filled active session row, floating transparent header and footer
- **Usage & Model modal** — pick model (Sonnet, Opus, Haiku) and effort level (low / medium / high) from inside the app; removed from composer panel to reduce clutter
- **Live thinking token counter** — thinking tokens stream in real time during generation
- **Context window bar** — visual usage indicator in the Usage & Model modal
- **Context window warning** — banner with "Summarise & start fresh" CTA as the window fills
- **Resume banner** — shown when a session picks up from an unexpected CLI respawn
- **Effort level selector** — set reasoning effort per session
- **SVG rendering** — AI-generated SVG blocks render inline as diagrams/mockups with a Download PNG button
- **Saved plans** — save plan-mode outputs and reload them in future sessions
- **ha-mcp 7.x** — upgraded MCP server with tool search; 6 core tools pinned for efficiency

### Fixed
- Permission cards correctly re-render on reconnect and session replay
- Friendly labels on ha-mcp 7.x renamed tools
- Context compaction surfaced in the UI with a post-compaction banner
- 'No response requested' message no longer leaks into chat after a Stop

---

## [1.1.0] — 2026-06-18

### Added
- **Destructive-op protection** — type-to-confirm modal for dangerous Bash commands; permission card shows enriched context about what will be affected
- **HA bearer token auth** — secure token-based access for external and iOS API calls
- **Audit log dashboard** — browse the tool-call audit log and configure retention from inside Settings
- **Per-session draft persistence** — composer input saved per session so a draft isn't lost when switching conversations
- **Tap-to-rename** — tap the session title in the topbar to rename inline

### Fixed
- iPad: sidebar panel offset preserved correctly
- iPad: keyboard geometry held across file picker without clipping
- iPad: iframe repositioning gated to iPhone only
- Optimistic Stop — UI updates immediately on interrupt without waiting for SSE confirmation
- Streaming text persists through tool calls so the caption doesn't flash back to "Thinking"

---

## [1.0.0] — 2026-06-13

First public release. Carries everything below.

---

## Pre-release highlights (0.1.x)

The app was developed over ~80 micro-versions on a single test instance before going public. Grouped by theme rather than per-version, since most numbered releases were one small change each.

### Chat & generation

- SSE-based chat protocol with bubbles, copy buttons on code blocks, markdown rendering
- Stop button that actually interrupts mid-generation (hard-kill of the CLI process when needed)
- "Typing" caption shows current activity (model thinking, tool running, etc.)
- Resume a conversation after the app or CLI restarts
- Search across all conversations
- Per-conversation Plan mode toggle with seamless handoff (summarise + start fresh)
- Inline N/P mode chip on the composer; tap to toggle Normal/Plan
- Synthetic `generation_ended` on terminal stop reasons so the UI never gets stuck on a phantom spinner
- Image attachments: clipboard paste, camera roll, file picker

### Permission system

- Inline Approve / Always-allow / Reject cards for every Bash and WebFetch call
- Cards wait indefinitely (no timeout) so a permission prompt is never silently lost
- Bash auto-allow list with select-all / deselect-all
- Plain-English titles on MCP tool permission cards
- Friendly labels on MCP tool runs in chat (e.g. `light.turn_on → light.lounge` instead of `mcp__home-assistant__ha_call_service`)
- HA token validation on save — bad URL or rejected token shows red immediately, not after a 30-second hang

### Drawer / sessions

- Multiple concurrent sessions, grouped under projects
- Projects collapse like a file tree; the Unsorted group collapses too
- Created-date subtitle under each chat title (Today / Yesterday / weekday / DD Mmm)
- Action menus flip upward when there isn't space below — fixes off-screen menus on the last row
- Split-button New Chat with chevron-menu for "New project" / actions
- Sidebar-panel SVG icon to distinguish the drawer toggle from HA's own hamburger

### iOS / mobile polish

- Composer keyboard-up detection via `visualViewport`
- Topbar pinned with `position: fixed` so iOS rubber-band doesn't drag it
- Thread rubber-band contained so the topbar stays put on overscroll
- Composer geometry held across the iOS file picker so the keyboard stays up
- Empty-thread layout grid fix
- Iframe-repositioning gated to iOS only (was clipping the sidebar on desktop Safari)

### Topbar / usage

- Donut ring quota meter for the 5-hour Claude usage window
- 90% banner when the window is near full
- Cost modal opens from the donut, X close + backdrop click both work
- Tightened topbar spacing and split-button layout

### Settings & UX

- Expandable "+" panel for attachments / Plan toggle / model picker
- Inline model picker (Auto / Opus 4.8 / Sonnet 4.6 / Haiku 4.5) inside the composer panel — no more off-screen floating menus
- Settings toast confirms what actually saved
- Theme toggle (light / dark)
- Glass-bar composer treatment
- Project instructions per project — editable from the project's ⋯ menu

### Notifications

- HA push notifications when a turn finishes (so you can leave the app and get notified)
- Actionable notifications — Approve / Reject permission requests from the notification itself
- Notification deep-links use the addon's real ingress slug, not a guessed one
- Notifications survive backgrounding the app

### Security

- Hard rules enforced in the `PreToolUse` hook (cannot be toggled off):
  - Forbidden files: `secrets.yaml`, `.claude.json`, `.storage/auth*`, `*token*`, `*password*`, `*credential*`, `.env*`
  - Protected files auto-snapshot to `<file>.bak.<timestamp>` before any edit
  - `/addons` is read-only
  - Destructive Bash patterns blocked outright (`rm -rf`, `git reset --hard`, `ha core restart`, `sudo`, pipe-to-shell, etc.)
- Every tool call (allowed and blocked) appended to `/config/messuage-hq-audit.log`
- AppArmor profile for defence-in-depth
- SECURITY.md rewritten to honestly describe what is and isn't protected, with HA backups as the recovery floor
