"""Re-render a published report from its stored narrative and chart specs.

The metadata a report was published with (listing dates, licence wording,
source URL) is read back from the published page itself, because the
candidate pool has moved on since. Used to correct published reports
without re-running the AI pipeline."""
import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import ACCENT_COLOUR, SITE_OUT, SITE_TITLE  # noqa: E402
from db.store import connect  # noqa: E402
from publish.build_site import env  # noqa: E402
from rendering.charts import render_all  # noqa: E402


def published_metadata(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.select_one("p.meta")
    badges = [b.get_text() for b in meta.select("span.badge")]
    period = meta.select_one("span.data-period")
    method = soup.select_one("details.source-method")
    paras = [p.get_text(" ", strip=True) for p in method.find_all("p")]
    return {
        "dataset_title": soup.h1.get_text(),
        "publisher": badges[0],
        "licence": badges[1],
        "data_period": period.get_text().removeprefix("Data covers ") if period else None,
        "last_updated": re.search(r"dataset listing last updated (\S+)", meta.get_text()).group(1),
        "dataset_page_url": method.find("a")["href"],
        "source_url": method.find("code").get_text(),
        "interestingness_score": int(re.search(r"interestingness score (\d+)/100", paras[3]).group(1)),
        "published_at": re.search(r"Published (\S+)\.", paras[4]).group(1),
    }


def render(slug: str, pipeline_result: dict | None = None, meta_overrides: dict | None = None) -> str:
    path = SITE_OUT / "reports" / f"{slug}.html"
    meta = {**published_metadata(path.read_text(encoding="utf-8")), **(meta_overrides or {})}
    if pipeline_result is None:
        with connect() as conn:
            row = conn.execute("SELECT narrative_json FROM reports WHERE slug = ?", (slug,)).fetchone()
        pipeline_result = json.loads(row["narrative_json"])
    report = {**meta, "slug": slug, "narrative": pipeline_result["narrative"],
              "chart_tags": render_all(pipeline_result["chart_specs"])}
    css = env.get_template("base.css").render(accent=ACCENT_COLOUR)
    return env.get_template("report.html").render(report=report, site_title=SITE_TITLE, css=css)
