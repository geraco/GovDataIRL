"""Offline tests for T011: the ntfy push sent when a report is published."""
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from publish import notify

@pytest.fixture(autouse=True)
def _not_in_actions(monkeypatch):
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)


REPORT = {"slug": "2026-12-21-bathing-water-api", "narrative": {"headline": "79% of bathing waters rated Excellent — Dún Laoghaire"}}


def test_skipped_without_a_topic(monkeypatch):
    monkeypatch.setattr(notify, "NTFY_TOPIC", None)
    monkeypatch.setattr(notify.httpx, "post", lambda *a, **k: pytest.fail("must not post"))
    assert notify.notify_published(REPORT) is False


def test_sends_headline_and_an_absolute_link(monkeypatch):
    sent = {}

    def post(url, content=None, headers=None, timeout=None):
        sent.update(url=url, content=content, headers=headers)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(notify, "NTFY_TOPIC", "topic-abc")
    monkeypatch.setattr(notify.httpx, "post", post)
    assert notify.notify_published(REPORT) is True
    assert sent["url"] == "https://ntfy.sh/topic-abc"
    assert sent["headers"]["Click"] == "https://geraco.github.io/GovDataIRL/reports/2026-12-21-bathing-water-api.html"
    assert sent["content"].decode("utf-8") == REPORT["narrative"]["headline"]
    for value in sent["headers"].values():
        value.encode("ascii")  # httpx refuses non-ASCII header values


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("no route"),
    httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://ntfy.sh/x"),
                          response=httpx.Response(429)),
])
def test_a_failed_push_never_raises(monkeypatch, failure):
    def post(*a, **k):
        if isinstance(failure, httpx.HTTPStatusError):
            return httpx.Response(429, request=httpx.Request("POST", "https://ntfy.sh/x"))
        raise failure

    monkeypatch.setattr(notify, "NTFY_TOPIC", "topic-abc")
    monkeypatch.setattr(notify.httpx, "post", post)
    assert notify.notify_published(REPORT) is False


def test_push_is_outside_the_publish_failure_handler():
    """A push problem after publishing must not log the run as failed and re-roll."""
    import inspect
    import run
    source = inspect.getsource(run._try_publish)
    assert source.index("except Exception") < source.index("notify_published(report)")


def test_in_actions_the_push_is_handed_to_the_workflow(monkeypatch, tmp_path):
    output = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(notify, "NTFY_TOPIC", "topic-abc")
    monkeypatch.setattr(notify.httpx, "post", lambda *a, **k: pytest.fail("must wait for the git push"))
    report = {**REPORT, "narrative": {"headline": "Two\nlines"}}
    assert notify.notify_published(report) is True
    assert output.read_text(encoding="utf-8") == (
        "report_headline=Two lines\n"
        "report_url=https://geraco.github.io/GovDataIRL/reports/2026-12-21-bathing-water-api.html\n")


def test_workflow_sends_the_push_after_pushing_the_report():
    workflow = (Path(__file__).parent.parent / ".github/workflows/publish.yml").read_text()
    assert workflow.index("git push") < workflow.index("- name: Notify new report")
    notify_step = workflow.split("- name: Notify new report", 1)[1].split("- name:", 1)[0]
    assert "NTFY_TOPIC: ${{ secrets.NTFY_TOPIC }}" in notify_step
    assert "steps.pipeline.outputs.report_url" in notify_step
    assert "id: pipeline" in workflow
