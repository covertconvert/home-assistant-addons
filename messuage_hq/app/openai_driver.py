"""OpenAI API driver for Messuage HQ.

Implements a full agentic loop against the OpenAI chat completions streaming API.
One driver instance = one conversation session (history held in memory).

Usage:
    driver = OpenAIDriver(api_key="...", model="gpt-4o-mini")
    async for event in driver.send(session_id, user_message, registry):
        ...
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

import httpx

from tool_registry import ToolRegistry

log = logging.getLogger(__name__)

_API_BASE = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"

_SYSTEM_PROMPT = (
    "You are Messuage, an AI assistant embedded in Home Assistant. "
    "You help users control their smart home, automate routines, read and edit "
    "configuration files, run diagnostic commands, and answer questions about "
    "their setup. Be concise and accurate. When using tools, prefer the minimal "
    "tool call that answers the question."
)


class OpenAIDriver:
    """Single-session OpenAI conversation driver."""

    def __init__(self, api_key: str, model: str = _DEFAULT_MODEL) -> None:
        self._api_key = api_key
        self._model = model
        self._messages: list[dict] = [
            {"role": "system", "content": _SYSTEM_PROMPT}
        ]

    def reset(self) -> None:
        """Clear conversation history (start a fresh context)."""
        self._messages = [{"role": "system", "content": _SYSTEM_PROMPT}]

    async def send(
        self,
        session_id: str,
        user_message: str,
        registry: ToolRegistry,
    ) -> AsyncIterator[dict[str, Any]]:
        """Send a user message and stream back events from the agentic loop."""
        return self._agentic_loop(session_id, user_message, registry)

    async def _agentic_loop(
        self,
        session_id: str,
        user_message: str,
        registry: ToolRegistry,
    ) -> AsyncIterator[dict[str, Any]]:
        self._messages.append({"role": "user", "content": user_message})
        tools = _to_openai_tools(registry.definitions())

        yield {"type": "generation_started"}

        while True:
            body: dict[str, Any] = {
                "model": self._model,
                "messages": self._messages,
                "stream": True,
            }
            if tools:
                body["tools"] = tools
                body["tool_choice"] = "auto"

            accumulated_text = ""
            # tool_calls_acc: index → {"id", "name", "arguments"}
            tool_calls_acc: dict[int, dict[str, str]] = {}
            finish_reason: str | None = None

            headers = {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            }

            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(connect=15, read=120, write=30, pool=5)) as client:
                    async with client.stream("POST", f"{_API_BASE}/chat/completions", json=body, headers=headers) as resp:
                        if resp.status_code != 200:
                            raw = await resp.aread()
                            msg = f"OpenAI API error {resp.status_code}: {raw[:300].decode(errors='replace')}"
                            log.error("[%s] %s", session_id, msg)
                            yield {"type": "error", "message": msg}
                            yield {"type": "generation_ended"}
                            return

                        sse_data_lines: list[str] = []
                        async for line in resp.aiter_lines():
                            if line.startswith("data:"):
                                sse_data_lines.append(line[5:].strip())
                            elif not line and sse_data_lines:
                                json_str = "\n".join(sse_data_lines)
                                sse_data_lines = []
                                if json_str == "[DONE]":
                                    break
                                try:
                                    chunk = json.loads(json_str)
                                except json.JSONDecodeError:
                                    continue

                                for choice in chunk.get("choices", []):
                                    fr = choice.get("finish_reason")
                                    if fr:
                                        finish_reason = fr

                                    delta = choice.get("delta", {})

                                    # Text content
                                    text_delta = delta.get("content") or ""
                                    if text_delta:
                                        accumulated_text += text_delta
                                        yield {"type": "assistant_text", "text": text_delta}

                                    # Tool call fragments
                                    for tc in delta.get("tool_calls") or []:
                                        idx = tc.get("index", 0)
                                        if idx not in tool_calls_acc:
                                            tool_calls_acc[idx] = {"id": "", "name": "", "arguments": ""}
                                        if tc.get("id"):
                                            tool_calls_acc[idx]["id"] = tc["id"]
                                        fn = tc.get("function") or {}
                                        if fn.get("name"):
                                            tool_calls_acc[idx]["name"] = fn["name"]
                                        if fn.get("arguments"):
                                            tool_calls_acc[idx]["arguments"] += fn["arguments"]

            except httpx.HTTPError as exc:
                msg = f"OpenAI HTTP error: {exc}"
                log.error("[%s] %s", session_id, msg)
                yield {"type": "error", "message": msg}
                yield {"type": "generation_ended"}
                return

            # Record assistant turn in message history
            if tool_calls_acc:
                tc_list = [
                    {
                        "id": v["id"],
                        "type": "function",
                        "function": {"name": v["name"], "arguments": v["arguments"]},
                    }
                    for v in (tool_calls_acc[i] for i in sorted(tool_calls_acc))
                ]
                self._messages.append({
                    "role": "assistant",
                    "content": accumulated_text or None,
                    "tool_calls": tc_list,
                })
            elif accumulated_text:
                self._messages.append({"role": "assistant", "content": accumulated_text})

            # Done if no tool calls were requested
            if finish_reason != "tool_calls" or not tool_calls_acc:
                break

            # Execute tool calls and collect results
            for i in sorted(tool_calls_acc):
                tc = tool_calls_acc[i]
                tool_name = tc["name"]
                tool_id = tc["id"] or f"call_{i}_{tool_name}"

                try:
                    tool_args = json.loads(tc["arguments"]) if tc["arguments"] else {}
                except json.JSONDecodeError:
                    tool_args = {}

                yield {"type": "tool_use", "id": tool_id, "name": tool_name, "input": tool_args}
                log.debug("[%s] calling tool %s args=%s", session_id, tool_name, tool_args)

                try:
                    result = await registry.execute(tool_name, tool_args)
                    is_error = False
                except Exception as exc:
                    result = str(exc)
                    is_error = True
                    log.warning("[%s] tool %s error: %s", session_id, tool_name, exc)

                yield {"type": "tool_result", "id": tool_id, "content": result, "is_error": is_error}
                self._messages.append({
                    "role": "tool",
                    "tool_call_id": tool_id,
                    "content": result,
                })

        yield {"type": "generation_ended"}


# ---------------------------------------------------------------------------
# Schema conversion
# ---------------------------------------------------------------------------

def _to_openai_tools(definitions: list[dict]) -> list[dict]:
    """Convert canonical tool definitions to OpenAI tools array format."""
    return [
        {
            "type": "function",
            "function": {
                "name": td["name"],
                "description": td.get("description", ""),
                "parameters": td.get("parameters", {"type": "object", "properties": {}}),
            },
        }
        for td in definitions
    ]
