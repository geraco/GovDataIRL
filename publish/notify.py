"""ntfy push on publish.

The report only becomes public once the workflow (.github/workflows/publish.yml)
has committed and pushed docs/. So in GitHub Actions the pipeline does not send
the push itself: it hands the headline and link to the workflow as step outputs,
and a later step sends them after the push to main succeeds. Run elsewhere,
it sends the push directly.

Best-effort either way: a push that fails is logged and never raised, because
the report is already built."""
import os

import httpx

from config import NTFY_TOPIC, SITE_URL


def report_url(report: dict) -> str:
    return f"{SITE_URL.rstrip('/')}/reports/{report['slug']}.html"


def _hand_to_workflow(headline: str, url: str) -> bool:
    output = os.environ.get("GITHUB_OUTPUT")
    if not output:
        return False
    one_line = " ".join(headline.split())
    with open(output, "a", encoding="utf-8") as f:
        f.write(f"report_headline={one_line}\nreport_url={url}\n")
    print("[notify] handed to the workflow, which sends it after the report is pushed")
    return True


def notify_published(report: dict) -> bool:
    headline, url = report["narrative"]["headline"], report_url(report)
    if _hand_to_workflow(headline, url):
        return True
    if not NTFY_TOPIC:
        print(f"[notify] skipped (NTFY_TOPIC unset) — would have sent: New data story: {headline}")
        return False
    try:
        resp = httpx.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            content=headline.encode("utf-8"),
            # Header values must be ASCII, so the headline goes in the body.
            headers={"Title": "New data story", "Click": url},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        print(f"[notify] push failed, report is still published: {type(e).__name__}: {e}")
        return False
    print("[notify] push sent")
    return True
