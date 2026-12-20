"""Offline tests for analyst/client.py (T016): a fake client, no network, no API key."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from analyst import client

SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}


class FakeMessages:
    def __init__(self, content, stop_reason="end_turn"):
        self.content, self.stop_reason, self.kwargs = content, stop_reason, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(content=self.content, stop_reason=self.stop_reason)


def _use(monkeypatch, content, stop_reason="end_turn"):
    fake = FakeMessages(content, stop_reason)
    monkeypatch.setattr(client, "_get_client", lambda: SimpleNamespace(messages=fake))
    return fake


def test_request_has_no_forced_tool_choice_and_room_for_thinking(monkeypatch):
    fake = _use(monkeypatch, [SimpleNamespace(type="tool_use", name="submit_x", input={"x": "ok"})])
    # SimpleNamespace(name=...) shadows nothing here; set explicitly for clarity
    fake.content[0].name = "submit_x"
    assert client.call_structured("sys", "user", "submit_x", SCHEMA) == {"x": "ok"}
    assert fake.kwargs["tool_choice"] == {"type": "auto"}          # sonnet-5-5 returns 400 for type "tool"
    assert fake.kwargs["max_tokens"] >= 8000                        # thinking counts toward max_tokens
    assert "submit_x" in fake.kwargs["system"]                      # prompt tells the model to call the tool


def test_prose_answer_raises_so_the_candidate_is_rerolled(monkeypatch):
    _use(monkeypatch, [SimpleNamespace(type="text", text="Here is my answer...")], stop_reason="max_tokens")
    with pytest.raises(RuntimeError, match="max_tokens"):
        client.call_structured("sys", "user", "submit_x", SCHEMA)
