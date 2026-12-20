"""Offline tests for T018: the first live run published a report with no charts."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import run
from connectors.base import NotNarrable, spread_sample
from discovery.probe import _has_temporal
from profiling.insights import detect_insights
from profiling.profiler import non_date_like_columns, profile_dataframe


@pytest.mark.parametrize("name", [
    "Persons aged 15 years and over who participate in sport and/or physical activity",  # the SPQ20 value column
    "Population", "Number of households", "Holiday homes", "Long-term unemployment",
    "Total rainfall (mm)", "Relative humidity",
])
def test_descriptive_and_ordinary_names_stay_measures(name):
    assert non_date_like_columns([name]) == [name]


@pytest.mark.parametrize("name", [
    "Year", "YEAR", "years", "incident_date", "ReportDate", "Week No", "LATITUDE", "Lat", "Easting",
    "Longitude", "long", "STATION ID", "BikeID",
])
def test_calendar_coordinate_and_id_names_are_still_excluded(name):
    assert non_date_like_columns([name]) == []


def _years_df():
    rows = [{"Year": str(2010 + y), "County": c, "Total": 100 + y * 5 + i * 20}
            for y in range(10) for i, c in enumerate(["Cork", "Kerry", "Clare", "Mayo"])]
    return pd.DataFrame(rows)


def test_a_table_with_a_time_axis_has_chartable_insights():
    df = _years_df()
    insights = detect_insights(df, profile_dataframe(df))
    run._require_chartable(insights, df)   # must not raise


def test_no_insights_means_no_publish_and_no_claude_call(monkeypatch):
    chartless = pd.DataFrame({"Age": ["15-24"] * 6, "Sport": list("abcdef"), "Persons aged 15 years and over": [1.0] * 6})
    monkeypatch.setattr(run, "connector_fetch", lambda *a, **k: (chartless, {}))
    monkeypatch.setattr(run, "detect_insights", lambda df, p: [])
    monkeypatch.setattr(run, "_log_run", lambda *a, **k: None)
    monkeypatch.setattr(run, "run_pipeline", lambda *a, **k: pytest.fail("Claude was called for a chartless candidate"))
    cand = {"resource_id": "r", "resource_url": "u", "resource_format": "json-stat", "shape": "pxstat",
            "package_id": "p", "title": "t", "licence": "l", "package_last_modified": "", "publisher": "x",
            "package_notes": "", "package_name": "n", "interestingness_score": 80}
    assert run._try_publish(cand) is False


def test_require_chartable_raises_not_narrable():
    with pytest.raises(NotNarrable, match="no chartable insights"):
        run._require_chartable([], pd.DataFrame({"a": [1, 2, 3]}))


def test_single_period_table_is_not_temporal_but_a_series_is():
    one = pd.DataFrame({"Quarter": ["2013Q2"] * 10, "v": range(10)})
    many = pd.DataFrame({"Quarter": ["2013Q1", "2013Q2"] * 5, "v": range(10)})
    assert not _has_temporal(one) and _has_temporal(many)


def test_a_years_word_in_a_long_measure_name_is_not_a_time_field():
    # SPQ20: one quarter, and a value column named "Persons aged 15 years and over ..."
    spq = pd.DataFrame({"Age Group": ["15 - 24 years", "25 - 34 years"] * 5, "Quarter": ["2013Q2"] * 10,
                        "Persons aged 15 years and over who participate in sport": range(10)})
    assert not _has_temporal(spq)


def test_spread_sample_keeps_every_year_of_a_time_sorted_table():
    df = pd.DataFrame({"Year": sorted(list(range(2000, 2020)) * 100), "v": range(2000)})
    assert df.head(200)["Year"].nunique() == 2            # what the old head() probe saw
    sample = spread_sample(df, 200)
    assert len(sample) == 200 and sample["Year"].nunique() == 20
    assert spread_sample(df, None) is df and len(spread_sample(df, 5000)) == 2000
