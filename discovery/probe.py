"""Pull the candidate pool from CKAN, probe each resource for viability.

Pool = res_format:API search (the documented surface) plus a
resource_search for datastore_active:true (many real DataStore resources
aren't labelled format=API — confirmed against live data.gov.ie, e.g. CSV
resources with datastore_active=true). Both are CKAN Action API endpoints
listed in spec §3.1.
"""
import random
import time

import httpx
import pandas as pd

from config import CKAN_BASE, CKAN_REQUEST_DELAY_SECONDS
from connectors import NotNarrable, detect_shape, fetch as connector_fetch
from profiling.profiler import MAX_FIELD_NAME_WORDS, _name_words


PROBE_ROW_LIMIT = 200      # viability probe only needs enough rows to detect shape/dtypes
MAX_RESOURCES_PER_PACKAGE = 6  # packages like dublinbikes ship 100+ monthly CSV dumps; probe a sample


def _ckan_get(action: str, **params) -> dict:
    resp = httpx.get(f"{CKAN_BASE}/{action}", params=params, timeout=30)
    resp.raise_for_status()
    payload = resp.json()
    if not payload.get("success"):
        raise RuntimeError(f"CKAN {action} failed: {payload}")
    return payload["result"]


def pull_candidate_packages() -> list[dict]:
    """Returns full CKAN package dicts (with nested resources) for every
    package that has at least one API-shaped or datastore-active resource."""
    seen = {}

    result = _ckan_get("package_search", fq="res_format:API", rows=200)
    for pkg in result["results"]:
        seen[pkg["id"]] = pkg

    try:
        result = _ckan_get("resource_search", query="datastore_active:true")
    except Exception:
        result = {"results": []}  # this endpoint 409s on some CKAN versions — pool still works without it
    for res in result.get("results", []):
        pkg_id = res.get("package_id")
        if pkg_id and pkg_id not in seen:
            try:
                seen[pkg_id] = _ckan_get("package_show", id=pkg_id)
            except Exception:
                continue

    return list(seen.values())


def probe_resource(resource: dict, package: dict) -> dict:
    """Lightweight viability probe: attempt a real fetch (small/cheap by
    connector design) and record the profile-relevant flags."""
    shape = detect_shape(resource)
    row = {
        "resource_id": resource["id"],
        "package_id": package["id"],
        "package_name": package.get("name", ""),
        "title": package.get("title", resource.get("name", "")),
        "publisher": (package.get("organization") or {}).get("title", "Unknown"),
        "licence": package.get("license_title") or package.get("license_id") or "Unknown",
        "resource_url": resource.get("url", ""),
        "resource_format": resource.get("format", ""),
        "shape": shape,
        "package_notes": (package.get("notes") or "")[:2000],
        "package_last_modified": package.get("metadata_modified", ""),
    }

    try:
        df, _ = connector_fetch(resource, package, limit=PROBE_ROW_LIMIT)
        row["reachable"] = True
        row["row_estimate"] = len(df)
        row["col_estimate"] = df.shape[1]
        numeric_cols = df.select_dtypes(include="number").shape[1]
        # PxStat tables are unpivoted to long format: one value column by design.
        row["has_numeric"] = numeric_cols >= 2 or (shape == "pxstat" and numeric_cols >= 1)
        row["has_temporal"] = _has_temporal(df)
        row["has_categorical"] = _has_categorical(df)
    except (NotNarrable, Exception) as e:
        row.update(reachable=False, row_estimate=0, col_estimate=0,
                    has_numeric=False, has_temporal=False, has_categorical=False)
        row["shape"] = "unreachable" if shape == "unknown" else shape

    return row


_TIME_WORDS = {"date", "datetime", "timestamp", "year", "time", "period", "quarter", "month", "week"}


def _has_temporal(df: pd.DataFrame) -> bool:
    # A time field needs a time-ish name AND more than one value: a table covering
    # a single quarter has nothing to trend however its column is named.
    # Whole words only, and only in short field names: "Persons aged 15 years and over"
    # is a measure's description, not a year column.
    for c in df.columns:
        words = _name_words(str(c))
        if len(words) <= MAX_FIELD_NAME_WORDS and df[c].nunique() > 1 \
                and any(w.rstrip("s") in _TIME_WORDS for w in words):
            return True
    return False


def _has_categorical(df: pd.DataFrame) -> bool:
    for c in df.columns:
        # pandas 3 stores text as "str", not "object": test for text, not for object.
        if pd.api.types.is_string_dtype(df[c]) and 1 < df[c].nunique() <= max(50, len(df) * 0.5):
            return True
    return False


JSON_STAT_FQ = 'res_format:"json-stat"'                                  # ~14,000 CSO tables
CSV_FQ = 'res_format:CSV AND -organization:central-statistics-office'   # ~7,300 other publishers
MAX_CSV_PER_PACKAGE = 2   # packages like Met Éireann or dublinbikes ship dozens of near-identical CSVs


def sample_catalogue_packages(known_package_ids: set[str], n: int, fq: str = JSON_STAT_FQ) -> list[dict]:
    """A random page of catalogue packages matching fq that were never probed.

    Each slice has thousands of packages, far too many to probe in one run, so
    each run probes a fresh random sample and the scores accumulate in SQLite.
    Tries a few random offsets in case a page is all already-known packages."""
    total = _ckan_get("package_search", fq=fq, rows=0)["count"]
    fresh: dict[str, dict] = {}
    for _ in range(4):
        start = random.randint(0, max(total - n, 0))
        try:
            page = _ckan_get("package_search", fq=fq, rows=n, start=start, sort="id asc")
        except Exception:
            continue
        for pkg in page["results"]:
            if pkg["id"] not in known_package_ids:
                fresh[pkg["id"]] = pkg
        if len(fresh) >= n:
            break
    return list(fresh.values())[:n]


def select_resources(pkg: dict) -> list[dict]:
    """Resources worth probing. CSO publishes each table as CSV, px, XLSX and
    json-stat from one URL pattern, and detect_shape labels all four 'pxstat'.
    Only the json-stat one is parseable, so keep just that. CSV resources are
    capped per package so one many-file package can't fill the probe budget."""
    resources = [r for r in pkg.get("resources", []) if detect_shape(r) != "wfs"]
    px = [r for r in resources if detect_shape(r) == "pxstat"]
    px = [r for r in px if (r.get("format") or "").lower() == "json-stat"][:1]
    csvs = [r for r in resources if detect_shape(r) == "csv"][:MAX_CSV_PER_PACKAGE]
    others = [r for r in resources if detect_shape(r) not in ("pxstat", "csv")]
    return others + csvs + px


def probe_all(packages: list[dict]) -> list[dict]:
    rows = []
    for pkg in packages:
        for resource in select_resources(pkg)[:MAX_RESOURCES_PER_PACKAGE]:
            rows.append(probe_resource(resource, pkg))
            time.sleep(CKAN_REQUEST_DELAY_SECONDS)
    return rows
