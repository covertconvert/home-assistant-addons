"""Gemini API driver for Messuage HQ.

Implements a full agentic loop against the Gemini streaming API.
One driver instance = one conversation session (history held in memory).

Usage:
    driver = GeminiDriver(api_key="...", model="gemini-2.0-flash")
    async for event in driver.send(session_id, user_message, registry):
        # event is one of the Messuage internal event dicts:
        # {"type": "generation_started"}
        # {"type": "assistant_text", "text": "..."}
        # {"type": "tool_use", "id": "...", "name": "...", "input": {...}}
        # {"type": "tool_result", "id": "...", "content": "...", "is_error": bool}
        # {"type": "generation_ended"}
        # {"type": "error", "message": "..."}
        ...
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

import httpx

from tool_registry import ToolRegistry

log = logging.getLogger(__name__)

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_DEFAULT_MODEL = "gemini-2.0-flash"

_SYSTEM_PROMPT = (
    "You are Messuage, an AI assistant embedded in Home Assistant. "
    "You help users control their smart home, automate routines, read and edit "
    "configuration files, run diagnostic commands, and answer questions about "
    "their setup. Be concise and accurate. When using tools, prefer the minimal "
    "tool call that answers the question."
)


class GeminiDriver:
    """Single-session Gemini conversation driver."""

    def __init__(self, api_key: str, model: str = _DEFAULT_MODEL) -> None:
        self._api_key = api_key
        self._model = model
        self._history: list[dict] = []  # Gemini "contents" format

    def reset(self) -> None:
        """Clear conversation history (start a fresh context)."""
        self._history.clear()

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
        self._history.append({"role": "user", "parts": [{"text": user_message}]})
        func_decls = _to_function_declarations(registry.definitions())

        yield {"type": "generation_started"}

        while True:
            body: dict[str, Any] = {
                "contents": self._history,
                "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            }
            if func_decls:
                body["tools"] = [{"function_declarations": func_decls}]

            accumulated_text = ""
            function_calls: list[dict] = []

            url = f"{_API_BASE}/models/{self._model}:streamGenerateContent"
            params = {"key": self._api_key, "alt": "sse"}

            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(connect=15, read=120, write=30, pool=5)) as client:
                    async with client.stream("POST", url, json=body, params=params) as resp:
                        if resp.status_code != 200:
                            raw = await resp.aread()
                            msg = f"Gemini API error {resp.status_code}: {raw[:300].decode(errors='replace')}"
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

                                # Surface content-filter blocks
                                fb = chunk.get("promptFeedback", {})
                                if fb.get("blockReason"):
                                    msg = f"Response blocked: {fb['blockReason']}"
                                    yield {"type": "error", "message": msg}
                                    yield {"type": "generation_ended"}
                                    return

                                for candidate in chunk.get("candidates", []):
                                    for part in candidate.get("content", {}).get("parts", []):
                                        if "text" in part:
                                            delta = part["text"]
                                            accumulated_text += delta
                                            yield {"type": "assistant_text", "text": delta}
                                        elif "functionCall" in part:
                                            function_calls.append(part["functionCall"])

            except httpx.HTTPError as exc:
                msg = f"Gemini HTTP error: {exc}"
                log.error("[%s] %s", session_id, msg)
                yield {"type": "error", "message": msg}
                yield {"type": "generation_ended"}
                return

            # Add model turn to history
            model_parts: list[dict] = []
            if accumulated_text:
                model_parts.append({"text": accumulated_text})
            for fc in function_calls:
                model_parts.append({"functionCall": fc})
            if model_parts:
                self._history.append({"role": "model", "parts": model_parts})

            if not function_calls:
                break

            # Execute tools and collect responses
            function_responses: list[dict] = []
            for fc in function_calls:
                tool_name = fc["name"]
                tool_args = fc.get("args", {})
                tool_id = f"fc_{len(self._history)}_{tool_name}"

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
                function_responses.append({
                    "functionResponse": {
                        "name": tool_name,
                        "response": {"content": result},
                    }
                })

            self._history.append({"role": "user", "parts": function_responses})

        yield {"type": "generation_ended"}


# ---------------------------------------------------------------------------
# Schema conversion
# ---------------------------------------------------------------------------

def _to_function_declarations(definitions: list[dict]) -> list[dict]:
    """Convert canonical tool definitions to Gemini functionDeclarations format."""
    result = []
    for td in definitions:
        params = dict(td.get("parameters") or {})
        # Gemini rejects $schema and additionalProperties fields
        params.pop("$schema", None)
        params.pop("additionalProperties", None)
        result.append({
            "name": td["name"],
            "description": td.get("description", ""),
            "parameters": params,
        })
    return result
