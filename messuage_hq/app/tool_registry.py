"""Unified tool registry for API-driver sessions.

Combines local file tools (tools.py) and HA MCP tools (mcp_bridge.py) into a
single list of definitions and a single dispatch function. Drivers call:

    registry = await ToolRegistry.build(session_id, bridge=bridge)
    definitions = registry.definitions()   # list[dict] — canonical schema dicts
    result = await registry.execute("Read", {"file_path": "/config/foo.yaml"})

`definitions()` returns entries in the canonical format:
    {"name": str, "description": str, "parameters": <JSON Schema object>}

Each driver converts these to its provider's native format before calling the API.
"""

from __future__ import annotations

import logging
from typing import Any

from mcp_bridge import MCPBridge, MCPError
from tools import execute_tool, tool_definitions

log = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(
        self,
        session_id: str,
        local_defs: list[dict],
        mcp_defs: list[dict],
        bridge: MCPBridge | None,
    ) -> None:
        self._session_id = session_id
        self._local_defs = local_defs
        self._mcp_defs = mcp_defs
        self._bridge = bridge
        # Build a lookup: tool name → "local" or "mcp"
        self._local_names: set[str] = {d["name"] for d in local_defs}
        self._mcp_names: set[str] = {d["name"] for d in mcp_defs}

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    async def build(
        cls,
        session_id: str,
        bridge: MCPBridge | None = None,
    ) -> "ToolRegistry":
        """Build the registry, fetching MCP tool schemas if a bridge is provided."""
        local = tool_definitions()
        mcp: list[dict] = []
        if bridge is not None:
            try:
                raw = await bridge.list_tools()
                mcp = [_normalise_mcp_schema(t) for t in raw]
                log.debug("[%s] Registry: %d local + %d MCP tools", session_id, len(local), len(mcp))
            except Exception as exc:
                log.warning("[%s] MCP tool list failed, proceeding without HA tools: %s", session_id, exc)
        else:
            log.debug("[%s] Registry: %d local tools (no MCP bridge)", session_id, len(local))
        return cls(session_id, local, mcp, bridge)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def definitions(self) -> list[dict[str, Any]]:
        """All tool definitions in the canonical {name, description, parameters} format."""
        return self._local_defs + self._mcp_defs

    async def execute(self, tool_name: str, tool_input: dict[str, Any]) -> str:
        """Dispatch a tool call and return its text result.

        Raises on hard errors (forbidden path, user rejection, etc.).
        MCP errors are re-raised as MCPError.
        """
        if tool_name in self._local_names:
            return await execute_tool(self._session_id, tool_name, tool_input)

        if tool_name in self._mcp_names:
            if self._bridge is None:
                raise RuntimeError(f"Tool {tool_name!r} requires MCP bridge but none is active")
            return await self._bridge.call_tool(tool_name, tool_input)

        raise ValueError(f"Unknown tool: {tool_name!r}")

    @property
    def has_mcp(self) -> bool:
        return self._bridge is not None and bool(self._mcp_names)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _normalise_mcp_schema(mcp_tool: dict) -> dict:
    """Convert an MCP tool schema to the canonical {name, description, parameters} format."""
    # MCP schema: {"name": str, "description": str, "inputSchema": {JSON Schema}}
    return {
        "name": mcp_tool.get("name", ""),
        "description": mcp_tool.get("description", ""),
        "parameters": mcp_tool.get("inputSchema", {"type": "object", "properties": {}}),
    }
