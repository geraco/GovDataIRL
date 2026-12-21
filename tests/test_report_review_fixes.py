"""Offline tests for T021: the code bugs behind the errors found in the
review of the first 14 published reports (reviews/2026-12-21-early-reports.md)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import connectors
from analyst.pass_context import is_publishable_note
from connectors import generic_json
from connectors.base import NotNarrable, is_truncated, mark_truncated
from connectors.datastore import DataStoreConnector
from profiling.insights import _lead_phrase, detect_insights
from profiling.profiler import data_period_label, profile_dataframe


# --- "% ahead of runner-up" ---------------------------------------------------

def test_lead_is_measured_against_the_runner_up():
    # Beef kill: steers 2,373,415 vs heifers 1,734,314. The reports said 27%.
    assert _lead_phrase(2_373_415, 1_734_314) == "37% more than the"


def test_a_large_lead_reads_as_a_multiple():
    # Dublin Bikes: Open 597,838 vs Close 5,520. The reports said "99% ahead".
    assert _lead_phrase(597_838, 5_520) == "108.3 times the"


def test_ranking_description_uses_the_corrected_lead():
    df = pd.DataFrame({
        "Category": ["C", "E", "D"] * 10,
        "Number": [137, 100, 60] * 10,
        "Region": ["North", "South", "East", "West", "Mid"] * 6,
    })
    ranking = [i for i in detect_insights(df, profile_dataframe(df)) if i["category"] == "ranking"]
    assert ranking
    assert any("37% more than the runner-up 'E'" in i["description"] for i in ranking)
    assert not any("ahead of runner-up" in i["description"] for i in ranking)


# --- outliers in coordinates, and their denominator ---------------------------

def _counter_sites():
    """Eco-counter shaped: 86 of 131 sites have coordinates, some lat/lon swapped."""
    lon = [-6.26 + i * 0.001 for i in range(80)] + [53.344] * 6 + [None] * 45
    lat = [53.34 + i * 0.001 for i in range(80)] + [-6.26] * 6 + [None] * 45
    user = (["Pedestrians"] * 47 + ["Cyclists"] * 20 + ["Pedestrians/Cyclists"] * 19 + [None] * 45)
    counts = [100 + (i % 7) for i in range(120)] + [5000] * 11
    return pd.DataFrame({"Longitude": lon, "Latitude": lat, "User Type": user, "Daily count": counts})


def test_no_outlier_insight_on_coordinates():
    df = _counter_sites()
    insights = detect_insights(df, profile_dataframe(df))
    assert not [i for i in insights if i["category"] == "outlier" and i["field"] in ("Longitude", "Latitude")]


def test_outlier_share_is_of_values_present():
    df = pd.DataFrame({"Reading": [10.0 + (i % 5) for i in range(40)] + [500.0] * 4 + [None] * 56})
    outliers = [i for i in detect_insights(df, profile_dataframe(df)) if i["category"] == "outlier"]
    assert outliers
    assert "4 of 44 Reading values (9.1%)" in outliers[0]["description"]


def test_concentration_share_is_of_values_present():
    df = _counter_sites()
    conc = [i for i in detect_insights(df, profile_dataframe(df))
            if i["category"] == "concentration" and i["field"] == "User Type"]
    assert conc
    assert "(47 of 86)" in conc[0]["description"]


# --- pagination in the generic JSON connector ---------------------------------

class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _paged_api(total, per_page, declare_total=True, serve_pages=None):
    """An EPA-shaped API: {count, list, _links: {next: {href: "locations?page=2"}}}."""
    pages = -(-total // per_page)
    serve_pages = pages if serve_pages is None else serve_pages
    calls = []

    def get(url, **_):
        calls.append(url)
        page = int(url.split("page=")[1].split("&")[0]) if "page=" in url else 1
        start = (page - 1) * per_page
        rows = [{"site": f"S{i}", "county": "Mayo" if i < 14 else "Donegal", "score": i}
                for i in range(start, min(start + per_page, total))]
        payload = {"list": rows, "page": page}
        if declare_total:
            payload["count"] = total
        if page < serve_pages:
            payload["_links"] = {"next": {"href": f"locations?page={page + 1}&per_page={per_page}"}}
        return _Resp(payload)

    return get, calls


def test_follows_next_links_to_the_last_page(monkeypatch):
    get, calls = _paged_api(total=243, per_page=50)
    monkeypatch.setattr(generic_json.httpx, "get", get)
    df, _ = generic_json.GenericJSONConnector().fetch(
        {"url": "https://data.epa.ie/bw/api/v1/locations"}, {})
    assert len(df) == 243
    assert len(calls) == 5
    assert calls[1] == "https://data.epa.ie/bw/api/v1/locations?page=2&per_page=50"


def test_refuses_a_fragment_of_a_declared_total(monkeypatch):
    get, _ = _paged_api(total=243, per_page=50, serve_pages=1)
    monkeypatch.setattr(generic_json.httpx, "get", get)
    with pytest.raises(NotNarrable, match="50 of 243"):
        generic_json.GenericJSONConnector().fetch({"url": "https://x.ie/api/locations"}, {})


def test_unpaged_api_still_works(monkeypatch):
    get, calls = _paged_api(total=30, per_page=100, declare_total=False)
    monkeypatch.setattr(generic_json.httpx, "get", get)
    df, _ = generic_json.GenericJSONConnector().fetch({"url": "https://x.ie/api/items"}, {})
    assert len(df) == 30 and len(calls) == 1


# --- tables cut off at the row cap --------------------------------------------

def _bikes_head():
    """Dublin Bikes shaped: the cap ends mid-way through day 2, so day 2 holds
    only the low-capacity stations. No station's capacity changes."""
    rows = []
    for station, stands in [(1, 40), (2, 40), (3, 20)]:
        for h in range(24):
            rows.append({"TIME": f"2018-08-01 {h:02d}:00:00", "STATION": station,
                         "BIKE STANDS": stands, "AVAILABLE BIKES": h % 10})
    for h in range(24):
        rows.append({"TIME": f"2018-08-02 {h:02d}:00:00", "STATION": 3,
                     "BIKE STANDS": 20, "AVAILABLE BIKES": h % 10})
    return pd.DataFrame(rows)


def test_untruncated_table_gets_a_time_series():
    profile = profile_dataframe(_bikes_head())
    assert profile.get("time_series")


def test_truncated_table_gets_no_time_series_or_trend():
    df = mark_truncated(_bikes_head())
    profile = profile_dataframe(df)
    assert profile["truncated"] is True
    assert "first rows" in profile["truncation_note"]
    assert "time_series" not in profile
    assert not [i for i in detect_insights(df, profile) if i["category"] == "trend"]
    assert data_period_label(profile) is None


def test_datastore_dump_flags_a_cut_off_table(monkeypatch):
    def get(url, params=None, **_):
        n = params["limit"]  # the connector asks for one row past its cap
        return _Resp({"fields": [{"id": "_id"}, {"id": "a"}, {"id": "b"}],
                      "records": [[i, i, i * 2] for i in range(n)]})

    monkeypatch.setattr("connectors.datastore.httpx.get", get)
    df, _ = DataStoreConnector().fetch({"id": "r1", "url": "https://h.ie/x.csv"}, {}, limit=10)
    assert len(df) == 10 and is_truncated(df)


def test_datastore_dump_under_the_cap_is_not_flagged(monkeypatch):
    def get(url, params=None, **_):
        return _Resp({"fields": [{"id": "a"}, {"id": "b"}], "records": [[i, i] for i in range(7)]})

    monkeypatch.setattr("connectors.datastore.httpx.get", get)
    df, _ = DataStoreConnector().fetch({"id": "r1", "url": "https://h.ie/x"}, {}, limit=10)
    assert len(df) == 7 and not is_truncated(df)


def test_cut_off_datastore_csv_is_read_from_the_file_instead(monkeypatch):
    head = mark_truncated(pd.DataFrame({"a": [1, 2], "b": [3, 4]}))
    whole = pd.DataFrame({"a": range(100), "b": range(100)})
    monkeypatch.setattr(connectors.CONNECTORS["datastore"], "fetch", lambda *a, **k: (head, {}))
    monkeypatch.setattr(connectors.CONNECTORS["csv"], "fetch", lambda *a, **k: (whole, {}))
    resource = {"datastore_active": True, "format": "CSV", "url": "https://h.ie/x.csv"}
    df, _ = connectors.fetch(resource, {})
    assert len(df) == 100


def test_probe_reads_keep_their_slice(monkeypatch):
    head = mark_truncated(pd.DataFrame({"a": [1, 2], "b": [3, 4]}))
    monkeypatch.setattr(connectors.CONNECTORS["datastore"], "fetch", lambda *a, **k: (head, {}))
    monkeypatch.setattr(connectors.CONNECTORS["csv"], "fetch",
                        lambda *a, **k: pytest.fail("probe must not download the whole file"))
    resource = {"datastore_active": True, "format": "CSV", "url": "https://h.ie/x.csv"}
    df, _ = connectors.fetch(resource, {}, limit=200)
    assert len(df) == 2


# --- data period label --------------------------------------------------------

def test_admin_timestamp_is_not_the_data_period():
    df = pd.DataFrame({
        "last_updated": ["2026-11-16T15:04:29"] * 6,
        "classification": ["Excellent", "Good", "Excellent", "Poor", "Excellent", "Good"],
        "score": [1, 2, 3, 4, 5, 6],
    })
    assert data_period_label(profile_dataframe(df)) is None


# --- "Why this matters" text --------------------------------------------------

@pytest.mark.parametrize("text", [
    "The search results did not reveal specific news coverage about a 23% capacity drop.",
    "I didn't run a search, so this draws only on what the dataset covers.",
    "Since I couldn't find genuinely relevant coverage, here is a general note.",
])
def test_notes_about_the_search_are_dropped(text):
    assert not is_publishable_note(text)


@pytest.mark.parametrize("text", [
    "This follows the EPA's May 2026 report highlighting that heavy rainfall events became more frequent.",
    "Rainfall totals can hide whether a month was persistently damp or had a few heavy downpours.",
])
def test_ordinary_notes_are_kept(text):
    assert is_publishable_note(text)


def test_true_false_columns_do_not_crash_the_profiler():
    # Moby's IsEBike/IsMotor columns read from the CSV file as booleans.
    df = pd.DataFrame({"IsEBike": [True, False] * 10, "Battery": range(20)})
    profile = profile_dataframe(df)
    assert profile["columns"]["IsEBike"]["detected_type"] == "categorical"


# --- the one-off corrections (scripts/correct_reports_2026_12_21.py) ----------

def test_corrections_apply_to_every_listed_report_and_remove_the_errors():
    import json
    sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
    from correct_reports_2026_12_21 import CORRECTIONS, corrected
    from db.store import connect

    with connect() as conn:
        for slug, fix in CORRECTIONS.items():
            row = conn.execute("SELECT narrative_json FROM reports WHERE slug = ?", (slug,)).fetchone()
            assert row is not None, slug
            result = corrected(json.loads(row["narrative_json"]), fix)
            # The correction note quotes the old error on purpose, so check everything else.
            published = {k: v for k, v in result["narrative"].items() if k != "correction"}
            text = json.dumps({"n": published, "c": result["chart_specs"]})
            assert result["narrative"]["correction"].startswith("This report was corrected on")
            for wrong in ("ahead of runner-up", "27% ahead", "27% more", "23% decline", "Mayo dominates",
                          "search results", "I didn't run a search", "of 515 values"):
                assert wrong not in text, (slug, wrong)
            assert is_publishable_note(result["narrative"].get("why_it_matters") or "ok"), slug


def test_negative_runner_up_is_not_called_missing():
    assert _lead_phrase(10, -5) == "15 more than the"
    assert _lead_phrase(10, 0) == "with nothing recorded for the"


def test_paging_that_stops_at_the_cap_flags_the_table(monkeypatch):
    # 30 records in pages of 5 with a cap of 20: paging stops exactly at the cap.
    get, _ = _paged_api(total=30, per_page=5, declare_total=False)
    monkeypatch.setattr(generic_json.httpx, "get", get)
    records, more = generic_json.fetch_all_records("https://x.ie/api/items", row_cap=20)
    assert len(records) == 20 and more


def test_paging_that_ends_at_the_cap_is_complete(monkeypatch):
    get, _ = _paged_api(total=20, per_page=5)
    monkeypatch.setattr(generic_json.httpx, "get", get)
    records, more = generic_json.fetch_all_records("https://x.ie/api/items", row_cap=20)
    assert len(records) == 20 and not more
