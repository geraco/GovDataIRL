"""Offline tests for T015: fixed sample data, no network, no Anthropic calls."""
import collections
import random
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from connectors import pxstat
from connectors.base import NotNarrable
from discovery import discover
from discovery.probe import _has_categorical, select_resources

# JSON-stat 1.0 as CSO serves it: id/size live inside "dimension".
SAMPLE = {"dataset": {
    "dimension": {
        "id": ["STATISTIC", "TLIST(A1)", "C1"],
        "size": [2, 3, 2],
        "STATISTIC": {"label": "Statistic", "category": {"index": ["S1", "S2"], "label": {"S1": "Population", "S2": "Percent"}}},
        "TLIST(A1)": {"label": "Year", "category": {"index": ["2020", "2021", "2022"], "label": {"2020": "2020", "2021": "2021", "2022": "2022"}}},
        "C1": {"label": "Sex", "category": {"index": ["M", "F"], "label": {"M": "Male", "F": "Female"}}},
    },
    "value": [10, 11, 12, 13, 14, 15, 50.0, 51.0, 52.0, 53.0, 54.0, 55.0],
}}


def _fetch(monkeypatch, payload):
    import json
    monkeypatch.setattr(pxstat, "_download", lambda url: json.dumps(payload).encode())
    return pxstat.PxStatConnector().fetch({"url": "http://x"}, {})


def test_json_stat_1_parses_with_labels_and_one_statistic(monkeypatch):
    df, _ = _fetch(monkeypatch, SAMPLE)
    assert list(df.columns) == ["Year", "Sex", "Population"]   # labels, not CSO codes; STATISTIC folded into value name
    assert len(df) == 6                                        # Percent rows dropped: no mixed units
    assert df["Population"].tolist() == [10, 11, 12, 13, 14, 15]


def test_oversized_cube_rejected_before_unpivot(monkeypatch):
    big = {"dataset": {"dimension": {"id": ["A"], "size": [pxstat.MAX_CELLS + 1]}, "value": []}}
    with pytest.raises(NotNarrable, match="too large"):
        _fetch(monkeypatch, big)


def test_string_columns_count_as_categorical_under_pandas_3():
    df = pd.DataFrame({"Sex": ["M", "F"] * 10, "v": range(20)})
    assert _has_categorical(df)


def test_select_resources_keeps_only_json_stat_for_cso():
    base = "https://ws.cso.ie/public/api.restful/PxStat.Data.Cube_API.ReadDataset/X/{}/en"
    pkg = {"resources": [{"format": f, "url": base.format(f)} for f in ("CSV", "json-stat", "px", "XLSX")]}
    chosen = select_resources(pkg)
    assert [r["format"] for r in chosen] == ["json-stat"]


def _row(pub, i, score=80):
    return {"publisher": pub, "package_id": f"{pub}{i}", "interestingness_score": score}


def test_publisher_cap_limits_dominant_publisher():
    random.seed(1)
    pool = [_row("CSO", i) for i in range(500)] + [_row("DCC", i) for i in range(4)]
    picks = collections.Counter(discover._pick_publisher_balanced(pool)["publisher"] for _ in range(4000))
    assert 0.42 < picks["CSO"] / 4000 < 0.58   # cap is 50%, not the ~99% a plain weighted pick would give


def test_single_publisher_pool_is_not_blocked():
    pool = [_row("CSO", i) for i in range(5)]
    assert discover._pick_publisher_balanced(pool)["publisher"] == "CSO"
