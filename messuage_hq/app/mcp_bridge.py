"""MCP stdio bridge for ha-mcp.

Spawns `uvx ha-mcp` as a child process, speaks the MCP JSON-RPC stdio
protocol, and exposes two operations used by API drivers:

    bridge = MCPBridge(ha_url, ha_token)
    await bridge.start()

    tools = await bridge.list_tools()     # list[dict] — MCP tool schemas
    result = await bridge.call_tool(name, arguments)  # str

    await bridge.stop()

Use as an async context manager for automatic cleanup:

    async with MCPBridge(ha_url, ha_token) as bridge:
        tools = await bridge.list_tools()
        ...
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

log = logging.getLogger(__name__)

_MCP_VERSION = "2024-11-05"
_PINNED = "ha_call_service,ha_get_state,ha_search,ha_bulk_control"
_CALL_TIMEOUT = 60.0
_INIT_TIMEOUT = 30.0


class MCPError(RuntimeError):
    """Raised when the MCP server returns an error response."""


class MCPBridge:
    """MCP stdio client that wraps a single `uvx ha-mcp` subprocess."""

    def __init__(self, ha_url: str, ha_token: str) -> None:
        self._ha_url = ha_url
        self._ha_token = ha_token
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future] = {}
        self._tools_cache: list[dict] | None = None
        self._started = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        env = {
            **os.environ,
            "HOMEASSISTANT_URL": self._ha_url,
            "HOMEASSISTANT_TOKEN": self._ha_token,
            # Disable search mode so tools/list returns the full schema set.
            "ENABLE_TOOL_SEARCH": "false",
            "PINNED_TOOLS": _PINNED,
        }
        self._proc = await asyncio.create_subprocess_exec(
            "uvx", "--index-strategy", "unsafe-best-match", "ha-mcp@7.8.1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        self._reader_task = asyncio.create_task(self._read_loop(), name="mcp-reader")
        await self._initialize()
        self._started = True
        log.debug("MCP bridge started (pid %s)", self._proc.pid)

    async def stop(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
        # Cancel any pending requests
        for fut in self._pending.values():
            if not fut.done():
                fut.cancel()
        self._pending.clear()
        if self._proc:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except (asyncio.TimeoutError, ProcessLookupError):
                try:
                    self._proc.kill()
                except ProcessLookupError:
                    pass
            self._proc = None
        self._started = False
        log.debug("MCP bridge stopped")

    async def __aenter__(self) -> "MCPBridge":
        await self.start()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.stop()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def list_tools(self) -> list[dict]:
        """Return the list of MCP tool schemas (cached after first call)."""
        if self._tools_cache is not None:
            return self._tools_cache
        resp = await self._request("tools/list", timeout=_INIT_TIMEOUT)
        tools = resp.get("result", {}).get("tools", [])
        self._tools_cache = tools
        log.debug("MCP listed %d tools", len(tools))
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Call an MCP tool and return its text output.

        Raises MCPError if the tool returns isError=True.
        """
        resp = await self._request(
            "tools/call",
            params={"name": name, "arguments": arguments},
            timeout=_CALL_TIMEOUT,
        )
        if "error" in resp:
            err = resp["error"]
            raise MCPError(f"MCP error {err.get('code')}: {err.get('message')}")
        result = resp.get("result", {})
        content: list[dict] = result.get("content", [])
        parts = [item["text"] for item in content if item.get("type") == "text" and "text" in item]
        text = "\n".join(parts) if parts else "(no output)"
        if result.get("isError"):
            raise MCPError(f"Tool returned error: {text}")
        return text

    # ------------------------------------------------------------------
    # Internal JSON-RPC layer
    # ------------------------------------------------------------------

    async def _send(self, message: dict) -> None:
        assert self._proc and self._proc.stdin
        data = json.dumps(message).encode() + b"\n"
        self._proc.stdin.write(data)
        await self._proc.stdin.drain()

    async def _read_loop(self) -> None:
        """Background task: read newline-delimited JSON from ha-mcp stdout."""
        assert self._proc and self._proc.stdout
        while True:
            try:
                line = await self._proc.stdout.readline()
            except Exception as exc:
                log.debug("MCP read loop exiting: %s", exc)
                break
            if not line:
                log.debug("MCP stdout EOF")
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                log.debug("MCP non-JSON line: %r", line[:200])
                continue
            msg_id = msg.get("id")
            if msg_id is not None:
                fut = self._pending.get(msg_id)
                if fut and not fut.done():
                    fut.set_result(msg)
            # Notifications (no id) are silently dropped — we don't need them.

    async def _request(
        self,
        method: str,
        params: dict | None = None,
        timeout: float = _CALL_TIMEOUT,
    ) -> dict:
        msg_id = self._next_id
        self._next_id += 1
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict] = loop.create_future()
        self._pending[msg_id] = fut
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
        if params:
            msg["params"] = params
        await self._send(msg)
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            self._pending.pop(msg_id, None)
            raise TimeoutError(f"MCP request timed out: {method}")
        finally:
            self._pending.pop(msg_id, None)

    async def _initialize(self) -> None:
        """Perform the MCP handshake (initialize → notifications/initialized)."""
        await self._request(
            "initialize",
            params={
                "protocolVersion": _MCP_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "messuage-hq", "version": "1.0"},
            },
            timeout=_INIT_TIMEOUT,
        )
        # Notification — no id, no response expected
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
