"""Local file and shell tools for API-driver sessions.

These mirror the Claude CLI built-in tools (Read, Write, Edit, Bash, Glob,
Grep, WebFetch) but run as plain Python functions inside the addon process.
All security rules from security.py apply identically to what the CLI enforces
via hook.py.

Usage (from a driver's agentic loop):
    result = await execute_tool(session_id, "Read", {"file_path": "/config/foo.yaml"})
"""

from __future__ import annotations

import asyncio
import fnmatch
import glob as _glob_module
import inspect
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from audit import log as audit_log
from security import (
    is_destructive_bash,
    is_forbidden,
    is_protected,
    is_readonly,
    snapshot_path,
)
from settings import load as load_settings

_PORT = os.environ.get("PORT", "8099")
_PERMISSION_URL = f"http://127.0.0.1:{_PORT}/api/internal/permission"
_DEFAULT_READ_LIMIT = 2000


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _snapshot(path: str, session_id: str) -> None:
    src = Path(path)
    if not src.exists():
        return
    dest = snapshot_path(path)
    try:
        shutil.copy2(src, dest)
        audit_log(session_id, "tool_snapshot", {"src": path, "dest": dest})
    except OSError as e:
        audit_log(session_id, "tool_snapshot_failed", {"src": path, "error": str(e)})


async def _ask_permission(session_id: str, tool_name: str, tool_input: dict) -> bool:
    """Post a permission-card request to the UI; block until the user responds."""
    body = json.dumps({
        "session_id": session_id,
        "tool_name": tool_name,
        "tool_input": tool_input,
    }).encode()

    def _blocking() -> bool:
        req = urllib.request.Request(
            _PERMISSION_URL,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=None) as resp:
                return bool(json.loads(resp.read()).get("approved"))
        except Exception:
            return False

    return await asyncio.to_thread(_blocking)


def _url_host(url: str) -> str:
    if not url:
        return ""
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url if "://" in url else f"http://{url}")
        return (parsed.hostname or "").lower()
    except ValueError:
        return ""


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

async def _read(
    file_path: str,
    offset: int = 0,
    limit: int | None = None,
    session_id: str = "unknown",
) -> str:
    if is_forbidden(file_path):
        raise PermissionError(f"Access to {file_path} is forbidden")
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    try:
        lines = p.read_text(errors="replace").splitlines(keepends=True)
    except OSError as e:
        raise OSError(f"Cannot read {file_path}: {e}") from e
    start = max(0, offset)
    end = start + (limit if limit is not None else _DEFAULT_READ_LIMIT)
    chunk = lines[start:end]
    numbered = "".join(f"{start + i + 1}\t{line}" for i, line in enumerate(chunk))
    audit_log(session_id, "tool_read", {"file_path": file_path})
    return numbered or "(empty file)"


async def _write(
    file_path: str,
    content: str,
    session_id: str = "unknown",
) -> str:
    if is_forbidden(file_path):
        raise PermissionError(f"Access to {file_path} is forbidden")
    if is_readonly(file_path):
        raise PermissionError(f"Path is read-only (writes blocked): {file_path}")
    if is_protected(file_path):
        _snapshot(file_path, session_id)
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    audit_log(session_id, "tool_write", {"file_path": file_path, "bytes": len(content)})
    return f"Wrote {len(content)} bytes to {file_path}"


async def _edit(
    file_path: str,
    old_string: str,
    new_string: str,
    replace_all: bool = False,
    session_id: str = "unknown",
) -> str:
    if is_forbidden(file_path):
        raise PermissionError(f"Access to {file_path} is forbidden")
    if is_readonly(file_path):
        raise PermissionError(f"Path is read-only (writes blocked): {file_path}")
    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    content = p.read_text(errors="replace")
    count = content.count(old_string)
    if count == 0:
        raise ValueError(f"old_string not found in {file_path}")
    if not replace_all and count > 1:
        raise ValueError(
            f"old_string matches {count} places in {file_path} — "
            "provide more context to make it unique, or use replace_all=true"
        )
    if is_protected(file_path):
        _snapshot(file_path, session_id)
    new_content = content.replace(old_string, new_string) if replace_all else content.replace(old_string, new_string, 1)
    p.write_text(new_content)
    audit_log(session_id, "tool_edit", {"file_path": file_path, "replace_all": replace_all})
    return f"Edited {file_path}"


async def _bash(
    command: str,
    timeout: int | None = None,
    session_id: str = "unknown",
) -> str:
    if is_destructive_bash(command):
        raise PermissionError(f"Blocked: destructive bash pattern detected in: {command[:120]}")

    ask = bool(load_settings().get("ask_bash", True))
    if ask:
        approved = await _ask_permission(
            session_id, "Bash", {"command": command, "description": command[:120]}
        )
        if not approved:
            raise PermissionError("User rejected bash command")

    audit_log(session_id, "tool_bash", {"command": command})
    t = timeout or 120
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=t,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"Command timed out after {t}s")

    parts: list[str] = []
    if result.stdout:
        parts.append(result.stdout)
    if result.stderr:
        parts.append(f"[stderr]\n{result.stderr}")
    if result.returncode != 0:
        parts.append(f"[exit code: {result.returncode}]")
    return "\n".join(parts) if parts else "(no output)"


async def _glob(
    pattern: str,
    path: str | None = None,
    session_id: str = "unknown",
) -> str:
    base = path or "."
    full_pattern = pattern if os.path.isabs(pattern) else os.path.join(base, pattern)
    matches = sorted(_glob_module.glob(full_pattern, recursive=True))
    audit_log(session_id, "tool_glob", {"pattern": pattern})
    return "\n".join(matches) if matches else "No files found"


async def _grep(
    pattern: str,
    path: str | None = None,
    include: str | None = None,
    session_id: str = "unknown",
) -> str:
    search_path = Path(path or ".")
    try:
        regex = re.compile(pattern)
    except re.error as e:
        raise ValueError(f"Invalid regex pattern: {e}") from e

    results: list[str] = []

    def _search_file(fp: Path) -> None:
        if include and not fnmatch.fnmatch(fp.name, include):
            return
        try:
            text = fp.read_text(errors="replace")
        except OSError:
            return
        for i, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                results.append(f"{fp}:{i}:{line}")

    if search_path.is_file():
        _search_file(search_path)
    else:
        for fp in sorted(search_path.rglob("*")):
            if fp.is_file():
                _search_file(fp)

    audit_log(session_id, "tool_grep", {"pattern": pattern, "path": str(search_path)})
    return "\n".join(results) if results else "No matches found"


async def _webfetch(
    url: str,
    prompt: str | None = None,
    session_id: str = "unknown",
) -> str:
    s = load_settings()
    ask = bool(s.get("ask_webfetch", True))
    allowed = {h.lower() for h in (s.get("webfetch_allowed_domains") or [])}
    host = _url_host(url)

    if not (host and host.lower() in allowed):
        if ask:
            approved = await _ask_permission(session_id, "WebFetch", {"url": url})
            if not approved:
                raise PermissionError(f"User rejected webfetch: {url}")

    def _do_fetch() -> str:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Messuage-HQ/1.0 (Home Assistant)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                ct = resp.headers.get("Content-Type", "")
                raw = resp.read()
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("latin-1")
                if "html" in ct.lower():
                    text = re.sub(r"<[^>]+>", " ", text)
                    text = re.sub(r"\s{2,}", " ", text)
                return text[:50_000]
        except urllib.error.URLError as e:
            raise OSError(f"Fetch failed: {e}") from e

    audit_log(session_id, "tool_webfetch", {"url": url})
    return await asyncio.to_thread(_do_fetch)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

_DISPATCH: dict[str, Any] = {
    "Read": _read,
    "Write": _write,
    "Edit": _edit,
    "Bash": _bash,
    "Glob": _glob,
    "Grep": _grep,
    "WebFetch": _webfetch,
}


async def execute_tool(session_id: str, tool_name: str, tool_input: dict[str, Any]) -> str:
    """Dispatch a tool call from an API driver's agentic loop.

    Returns the tool result as a string. Raises on error — the caller should
    catch and send the exception message back as a tool_result with is_error=True.
    """
    fn = _DISPATCH.get(tool_name)
    if fn is None:
        raise ValueError(f"Unknown tool: {tool_name!r}")
    sig = inspect.signature(fn)
    valid = set(sig.parameters)
    kwargs = {k: v for k, v in tool_input.items() if k in valid}
    kwargs["session_id"] = session_id
    return await fn(**kwargs)


# ---------------------------------------------------------------------------
# Schema — provider-agnostic; drivers convert to their own format
# ---------------------------------------------------------------------------

def tool_definitions() -> list[dict[str, Any]]:
    """Return tool definitions as plain dicts.

    Each dict has {name, description, parameters (JSON Schema)}.
    Drivers convert to their provider's native format:
      Gemini  → functionDeclarations entries
      OpenAI  → tools[].function entries
    """
    return [
        {
            "name": "Read",
            "description": "Read the contents of a file. Returns contents with line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Absolute path to the file"},
                    "offset": {"type": "integer", "description": "Line to start from (0-indexed, default 0)"},
                    "limit": {"type": "integer", "description": "Max lines to return (default 2000)"},
                },
                "required": ["file_path"],
            },
        },
        {
            "name": "Write",
            "description": "Write content to a file, creating it if it does not exist. Protected files are backed up first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Absolute path to write"},
                    "content": {"type": "string", "description": "Full content to write"},
                },
                "required": ["file_path", "content"],
            },
        },
        {
            "name": "Edit",
            "description": "Replace a specific string in a file. Fails if old_string is not found or is not unique (unless replace_all is true). Protected files are backed up first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Absolute path to the file"},
                    "old_string": {"type": "string", "description": "Exact string to replace"},
                    "new_string": {"type": "string", "description": "Replacement string"},
                    "replace_all": {"type": "boolean", "description": "Replace every occurrence (default false)"},
                },
                "required": ["file_path", "old_string", "new_string"],
            },
        },
        {
            "name": "Bash",
            "description": "Run a shell command. Requires user approval via the UI unless ask_bash is disabled. Destructive commands (rm -rf, force push, ha core restart, etc.) are always blocked.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 120)"},
                },
                "required": ["command"],
            },
        },
        {
            "name": "Glob",
            "description": "Find files matching a glob pattern. Supports ** for recursive search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern (e.g. **/*.yaml)"},
                    "path": {"type": "string", "description": "Base directory (default: current directory)"},
                },
                "required": ["pattern"],
            },
        },
        {
            "name": "Grep",
            "description": "Search files for a regex pattern. Returns matching lines with file:line:content format.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regex pattern to search for"},
                    "path": {"type": "string", "description": "File or directory to search (default: current directory)"},
                    "include": {"type": "string", "description": "Filename glob filter (e.g. *.yaml)"},
                },
                "required": ["pattern"],
            },
        },
        {
            "name": "WebFetch",
            "description": "Fetch the content of a URL. Requires user approval unless the domain is on the allow-list. HTML is stripped to plain text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL to fetch"},
                    "prompt": {"type": "string", "description": "What you are looking for (optional, for context)"},
                },
                "required": ["url"],
            },
        },
    ]
