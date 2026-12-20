"""Candidate pool builder + weighted-random pick. Entry points used by run.py."""
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from config import (CATALOGUE_SAMPLE_SIZE, CSV_SAMPLE_SIZE, INTERESTINGNESS_THRESHOLD,
                    PUBLISHER_MAX_SHARE, RECENCY_EXCLUSION_DAYS, STALE_REPROBE_SIZE)
from db.store import connect, upsert
from discovery.probe import (CSV_FQ, JSON_STAT_FQ, _ckan_get, probe_all, pull_candidate_packages,
                             sample_catalogue_packages)
from discovery.scoring import score


def refresh_candidate_pool():
    """Re-probe the API-tagged pool (small, so cheap every run) and add a
    random slice of the wider catalogue that has never been probed.

    The catalogue holds ~23,000 datasets; probing all of them each run is
    impossible at a 1s throttle, so each run adds CATALOGUE_SAMPLE_SIZE new
    packages and the scores accumulate in SQLite (spec §3.3 rolling refresh)."""
    packages = pull_candidate_packages()
    with connect() as conn:
        known = {r["package_id"] for r in conn.execute("SELECT DISTINCT package_id FROM candidates")}
    for fq, n in ((JSON_STAT_FQ, CATALOGUE_SAMPLE_SIZE), (CSV_FQ, CSV_SAMPLE_SIZE)):
        try:
            packages += sample_catalogue_packages(known | {p["id"] for p in packages}, n, fq)
        except Exception as e:
            # Sampling is an addition to the pool: if CKAN paging fails, the rest still works.
            print(f"[discover] sampling '{fq}' failed, continuing without it: {type(e).__name__}: {e}")

    packages += _stale_packages({p["id"] for p in packages}, STALE_REPROBE_SIZE)

    rows = probe_all(packages)
    now = datetime.now(timezone.utc).isoformat()
    with connect() as conn:
        for row in rows:
            row["interestingness_score"] = score(row)
            row["last_probed_at"] = now
            upsert(conn, "candidates", row)
    return rows


def _stale_packages(exclude_ids: set[str], n: int) -> list[dict]:
    """The n packages probed longest ago: a rolling refresh, so scores follow
    both changes in the data and fixes to the probe (a bug fix would otherwise
    leave every earlier score wrong until its package happened to be re-sampled)."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT package_id FROM candidates GROUP BY package_id ORDER BY MIN(last_probed_at) ASC"
        ).fetchall()
    out = []
    for r in rows:
        if len(out) >= n:
            break
        if r["package_id"] in exclude_ids:
            continue
        try:
            out.append(_ckan_get("package_show", id=r["package_id"]))
        except Exception:
            continue   # package withdrawn or CKAN hiccup: its old row simply ages further
    return out


def _pick_publisher_balanced(pool: list[dict]) -> dict:
    """Weighted-random pick that stops one publisher dominating.

    ~60% of the catalogue is CSO, so a plain weighted pick would make the site
    "CSO table of the day". Publisher weight is the sum of its candidates'
    scores, capped so no publisher exceeds PUBLISHER_MAX_SHARE of the total
    (only possible while at least one other publisher is in the pool)."""
    by_publisher = defaultdict(list)
    for row in pool:
        by_publisher[row["publisher"]].append(row)

    weight = {p: sum(max(r["interestingness_score"], 1) for r in rows) for p, rows in by_publisher.items()}
    if len(weight) > 1:
        for p in list(weight):
            others = sum(w for q, w in weight.items() if q != p)
            cap = others * PUBLISHER_MAX_SHARE / (1 - PUBLISHER_MAX_SHARE)
            weight[p] = min(weight[p], cap)

    publisher = random.choices(list(weight), weights=list(weight.values()), k=1)[0]
    rows = by_publisher[publisher]
    return random.choices(rows, weights=[max(r["interestingness_score"], 1) for r in rows], k=1)[0]


def pick_dataset() -> dict | None:
    """Weighted-random pick from the scored pool, excluding recently-published
    *datasets* (package_id) — not just resource_id. A single CKAN package
    routinely has several resource_ids (e.g. "Bathing Water API" has separate
    locations/measurements/alerts endpoints); excluding only by resource_id
    let the same named dataset get re-published repeatedly via a different
    underlying resource, which reads as a duplicate story to a reader even
    though no individual resource_id was technically repeated."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RECENCY_EXCLUSION_DAYS)).isoformat()
    with connect() as conn:
        recent_packages = {
            r["package_id"]
            for r in conn.execute(
                """SELECT DISTINCT c.package_id FROM runs r
                   JOIN candidates c ON c.resource_id = r.resource_id
                   WHERE r.status = 'success' AND r.started_at >= ?""",
                (cutoff,),
            )
        }
        pool = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM candidates WHERE interestingness_score >= ? AND reachable = 1",
                (INTERESTINGNESS_THRESHOLD,),
            )
            if r["package_id"] not in recent_packages
        ]

    if not pool:
        return None
    return _pick_publisher_balanced(pool)
