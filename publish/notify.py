"""ntfy push on publish. Deploy itself is handled by the GitHub Actions
workflow (.github/workflows/publish.yml), which commits docs/ and lets
GitHub Pages branch-serve it — nothing to do here beyond the notification.

Best-effort: a push that fails is logged and never raised, because by the time
it is sent the report is already published."""
import httpx

from config import NTFY_TOPIC, SITE_URL


def report_url(report: dict) -> str:
    return f"{SITE_URL.rstrip('/')}/reports/{report['slug']}.html"


def notify_published(report: dict) -> bool:
    headline = report["narrative"]["headline"]
    if not NTFY_TOPIC:
        print(f"[notify] skipped (NTFY_TOPIC unset) — would have sent: New data story: {headline}")
        return False
    try:
        resp = httpx.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            content=headline.encode("utf-8"),
            # Header values must be ASCII, so the headline goes in the body.
            headers={"Title": "New data story", "Click": report_url(report)},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        print(f"[notify] push failed, report is still published: {type(e).__name__}: {e}")
        return False
    print("[notify] push sent")
    return True
