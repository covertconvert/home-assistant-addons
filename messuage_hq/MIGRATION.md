# Migrating from Claude Code Messages to Messuage HQ

Claude Code Messages has been renamed to **Messuage HQ**. Because Home Assistant identifies add-ons by their internal slug, this rename requires a manual reinstall — it cannot be delivered as an automatic update.

This guide walks you through the migration with zero data loss.

---

## What changes

| | Before | After |
|---|---|---|
| Name | Claude Code Messages | Messuage HQ |
| Add-on store slug | `claude_code_messages` | `messuage_hq` |
| Audit log path | `/config/claude-code-messages-audit.log` | `/config/messuage-hq-audit.log` |
| Panel title | Claude Code Messages | Messuage HQ |

---

## What you'll keep

- **All conversations and sessions** — stored in `/config` and fully preserved
- **Your Claude OAuth login** — stored in `/config/claude-config/`, carried over automatically
- **Your Home Assistant long-lived access token** — re-enter once in Settings after reinstall

## What you'll need to re-enter

- **Add-on settings**: working directory, audit log path, max sessions (if you changed defaults)
- **In-app settings**: notify devices, ask-before-Bash/WebFetch preferences, custom CLAUDE.md notes

---

## Migration steps

### 1. Note your current settings

Before uninstalling, open **Claude Code Messages → Settings** and make a note of:
- Home Assistant URL and token (under Home Assistant integration)
- Any custom CLAUDE.md notes
- Notify devices (if configured)

### 2. Uninstall Claude Code Messages

Go to **Settings → Add-ons → Claude Code Messages → Uninstall**.

> Your conversations are safe — they live in `/config`, not in the add-on's data directory.

### 3. Refresh the add-on store

**Settings → Add-ons → Add-on Store → ⋮ (top right) → Check for updates**

If Messuage HQ doesn't appear, try removing and re-adding the repository:
- **⋮ → Repositories**
- Remove `https://github.com/covertconvert/home-assistant-addons`
- Add it again
- Hit **Close** — the store will refresh

### 4. Install Messuage HQ

Find **Messuage HQ** in the store under "Home Assistant Apps" and install it.

### 5. Start and configure

1. Start the add-on and open it from the sidebar
2. Your Claude login will be picked up automatically — no need to re-authenticate
3. Open **Settings** and re-enter your Home Assistant URL and token
4. Re-enter any other settings you noted in step 1

---

## Troubleshooting

**I can't find Messuage HQ in the store**
Make sure you've refreshed or re-added the repository (step 3). Clear your browser cache if the store still shows stale data.

**My conversations are gone**
Check that `/config/claude-sessions/` (or equivalent) still exists — they should be untouched. If you're using the HA File Editor, browse to `/config` and verify the session files are there.

**I'm being asked to log in again**
Your OAuth token lives in `/config/claude-config/`. If that directory is intact, open the add-on log — it should confirm the token was found on startup. If not, complete the OAuth flow again (takes under a minute).

---

## Why the rename?

"Claude Code" is a trademark of Anthropic, PBC. To avoid any confusion or potential trademark issues, the add-on has been renamed to **Messuage HQ** — a name that reflects its purpose as a home automation messaging hub.

The functionality is identical to Claude Code Messages. No features have been removed.

---

## Coming soon — Messuage Bridge (iOS)

A native iOS app, **Messuage Bridge**, is in development. It will connect directly to your Home Assistant instance without needing to open the HA companion app, with a purpose-built interface for Messuage HQ.

Join the TestFlight beta: https://testflight.apple.com/join/FrVnK1br
