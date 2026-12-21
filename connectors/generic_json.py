"""Fallback for bespoke REST APIs (Valuation Office, EPA, local authorities...).
Fetches JSON, finds the most plausible top-level list of records, flattens it.
Raises NotNarrable if no rectangular shape with >=2 usable columns emerges —
the discovery engine re-rolls rather than publishing garbage.
"""
from urllib.parse import urljoin

import httpx
import pandas as pd

from config import ROW_CAP
from .base import Connector, NotNarrable, mark_truncated, source_notes

MAX_PAGES = 100
TOTAL_KEYS = ("count", "total", "total_count", "totalCount", "totalResults")


def _find_record_list(payload):
    """Return the largest top-level list of dict records, or None."""
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload
    if not isinstance(payload, dict):
        return None
    candidates = [v for v in payload.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
    if not candidates:
        return None
    return max(candidates, key=len)


def _next_url(payload, current_url: str) -> str | None:
    """The next page's URL, from HAL (_links.next.href), JSON:API-style
    (links.next) or plain (next) pagination. Relative links resolve against
    the page that gave them."""
    if not isinstance(payload, dict):
        return None
    candidates = []
    for key in ("_links", "links"):
        links = payload.get(key)
        if isinstance(links, dict):
            nxt = links.get("next")
            candidates.append(nxt.get("href") if isinstance(nxt, dict) else nxt)
    candidates.append(payload.get("next"))
    for c in candidates:
        if isinstance(c, str) and c:
            return urljoin(current_url, c)
    return None


def _declared_total(payload) -> int | None:
    if not isinstance(payload, dict):
        return None
    for key in TOTAL_KEYS:
        v = payload.get(key)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return None


def _fetch_json(url: str):
    try:
        resp = httpx.get(url, timeout=30, follow_redirects=True)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        raise NotNarrable(f"generic json fetch failed: {e}")


def fetch_all_records(url: str, row_cap: int = ROW_CAP) -> tuple[list[dict], bool]:
    """Every record across all pages, up to row_cap.

    The EPA bathing water API returns 50 of 243 sites on its first page; reading
    only that page published "86% of Irish bathing sites" from a fifth of them.
    If the API declares more records than can be fetched, refuse the dataset
    rather than narrate a fragment.

    Returns (records, more): more is True when the source holds records past
    those returned, because the cap stopped the paging."""
    payload = _fetch_json(url)
    records = _find_record_list(payload)
    if not records:
        raise NotNarrable("no top-level list of record objects found")
    records = list(records)
    total = _declared_total(payload)
    seen_urls = {url}
    next_url = _next_url(payload, url)
    pages = 1
    while next_url and next_url not in seen_urls and len(records) < row_cap and pages < MAX_PAGES:
        seen_urls.add(next_url)
        payload = _fetch_json(next_url)
        page = _find_record_list(payload)
        if not page:
            break
        records.extend(page)
        pages += 1
        next_url = _next_url(payload, next_url)

    if total is not None and len(records) < min(total, row_cap):
        raise NotNarrable(f"only {len(records)} of {total} declared records could be fetched")
    more = len(records) > row_cap or (total is not None and total > len(records)) \
        or (next_url is not None and next_url not in seen_urls)
    return records[:row_cap], more


class GenericJSONConnector(Connector):
    shape = "generic_json"

    def fetch(self, resource: dict, package: dict, **_):
        records, truncated = fetch_all_records(resource.get("url", ""))

        df = pd.json_normalize(records)
        usable_cols = [c for c in df.columns if df[c].notna().any()]
        df = df[usable_cols]
        if df.shape[1] < 2 or df.shape[0] < 5:
            raise NotNarrable(f"not rectangular enough: {df.shape}")
        if truncated:
            mark_truncated(df)
        return df, source_notes(resource, package)
