"""Entry point: discover -> analyse -> publish. Spec §4 / §10.

    python run.py               # normal run: refresh pool, pick, publish
    python run.py --no-refresh  # skip the pool refresh (use cached candidates)
"""
import sys
import traceback
import uuid
from datetime import datetime, timezone

from analyst import run_pipeline
from connectors import NotNarrable, fetch as connector_fetch
from db.store import connect, init_db, upsert
from discovery.discover import pick_dataset, refresh_candidate_pool
from profiling.insights import detect_insights
from profiling.profiler import data_period_label, profile_dataframe
from publish.build_site import build_report
from publish.notify import notify_published
from rendering.charts import render_all
from rendering.selector import select_charts


def _log_run(resource_id, status, failure_reason=None, published_report_id=None):
    with connect() as conn:
        upsert(conn, "runs", {
            "run_id": uuid.uuid4().hex,
            "resource_id": resource_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "failure_reason": failure_reason,
            "published_report_id": published_report_id,
        })


def _require_chartable(insights: list[dict], df) -> None:
    """A report with nothing to chart is prose over a table the reader can't see.
    Insights and charts are deterministic, so check before spending credits;
    the raise lands in _try_publish's handler and the run re-rolls (ADR-007)."""
    if not select_charts(insights, df):
        raise NotNarrable(f"no chartable insights ({len(insights)} insights found)")


def _try_publish(candidate: dict) -> bool:
    """Returns True on success. Never raises — caller decides whether to re-roll."""
    resource = {"id": candidate["resource_id"], "url": candidate["resource_url"],
                "format": candidate["resource_format"], "datastore_active": candidate["shape"] == "datastore"}
    package = {"id": candidate["package_id"], "title": candidate["title"],
               "license_title": candidate["licence"],
               "metadata_modified": candidate["package_last_modified"],
               "organization": {"title": candidate["publisher"]}}

    try:
        df, source_notes = connector_fetch(resource, package)
        profile = profile_dataframe(df)
        insights = detect_insights(df, profile)
        _require_chartable(insights, df)   # deterministic, free: decide before any Claude call
        metadata = {
            "title": candidate["title"], "publisher": candidate["publisher"],
            "licence": candidate["licence"], "description": candidate["package_notes"],
        }
        pipeline_result = run_pipeline(metadata, profile, insights, df)
        chart_tags = render_all(pipeline_result["chart_specs"])
        dataset_page_url = f"https://data.gov.ie/dataset/{candidate['package_name']}"

        report = build_report(
            pipeline_result, source_notes, chart_tags,
            dataset_title=candidate["title"], dataset_page_url=dataset_page_url,
            interestingness_score=candidate["interestingness_score"],
            resource_id=candidate["resource_id"],
            data_period=data_period_label(profile),
        )
        _log_run(candidate["resource_id"], "success", published_report_id=report["report_id"])
    except Exception as e:
        # Deliberately broad: a candidate-specific failure (bad data, a
        # hallucinated tool call, an API error) must never crash the whole
        # run — log it, let the caller re-roll or skip cleanly (spec §10).
        # Print the full traceback so CI logs stay debuggable even though
        # the run itself degrades gracefully instead of crashing.
        _log_run(candidate["resource_id"], "failed", failure_reason=f"{type(e).__name__}: {e}")
        print(f"[run] failed on {candidate['title']}: {type(e).__name__}: {e}")
        traceback.print_exc()
        return False

    # Outside the try on purpose: the report is already published, so a failed
    # push must never count as a failed run and trigger a re-roll (a second
    # Claude spend and a second report).
    notify_published(report)
    return True


def main():
    init_db()

    if "--no-refresh" not in sys.argv:
        print("[run] refreshing candidate pool...")
        refresh_candidate_pool()

    candidate = pick_dataset()
    if candidate is None:
        print("[run] no viable candidates in the pool — nothing to publish")
        return

    print(f"[run] picked: {candidate['title']} (score {candidate['interestingness_score']})")
    if _try_publish(candidate):
        print("[run] done.")
        return

    print("[run] re-rolling once...")
    reroll = pick_dataset()
    if reroll is None or reroll["resource_id"] == candidate["resource_id"]:
        print("[run] no alternative candidate available — skipping this run")
        sys.exit(1)  # still flag the run as failed in CI — this is worth noticing, not silently swallowing

    if _try_publish(reroll):
        print("[run] done (after re-roll).")
    else:
        print("[run] re-roll also failed — skipping this run, no broken report published")
        sys.exit(1)


if __name__ == "__main__":
    main()
