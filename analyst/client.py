"""Shared Claude call helper — forces structured JSON output via tool use,
since Pass C in particular must be programmatically checkable (spec §5.4/§12).
"""
import json

import anthropic

from config import ANALYST_MODEL, ANTHROPIC_API_KEY

_client = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        if not ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY not set — see .env.example")
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def call_structured(system: str, user_content: str, tool_name: str, tool_schema: dict) -> dict:
    """One Claude call that must answer through a single tool call matching
    tool_schema. Returns the parsed tool input dict.

    claude-sonnet-5-5 rejects a forced tool_choice (400), so the call uses
    "auto" and the system prompt says to call the tool. If the model answers in
    prose anyway, this raises and run.py treats it as a per-candidate failure
    (re-roll), so a malformed answer can never reach the site.
    max_tokens is generous because adaptive thinking counts toward it."""
    client = _get_client()
    resp = client.messages.create(
        model=ANALYST_MODEL,
        max_tokens=16000,
        system=f"{system}\n\nRespond only by calling the {tool_name} tool.",
        messages=[{"role": "user", "content": user_content}],
        tools=[{"name": tool_name, "description": f"Submit {tool_name}", "input_schema": tool_schema}],
        tool_choice={"type": "auto"},
        output_config={"effort": "medium"},
    )
    for block in resp.content:
        if block.type == "tool_use" and block.name == tool_name:
            return block.input
    raise RuntimeError(
        f"Claude did not return a {tool_name} tool call (stop_reason={resp.stop_reason}): "
        f"{[b.type for b in resp.content]}"
    )
