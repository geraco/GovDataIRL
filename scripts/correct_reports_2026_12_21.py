"""Correct the published reports that the 2026-12-21 review found wrong
(reviews/2026-12-21-early-reports.md, T014).

No AI calls. Each corrected figure was recomputed from the source data:
Dublin Bikes and Moby from the same 20,000 rows the reports were built from,
bathing water from all 243 records of the EPA locations API (checked
2026-12-21), and the rest from the figures already in each report's profile.

Idempotent: it rewrites each report's stored narrative from scratch, so it can
be run again on a newer main (the publish bot commits the database daily).
    python scripts/correct_reports_2026_12_21.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from config import SITE_OUT  # noqa: E402
from db.store import connect  # noqa: E402
from publish.build_site import rebuild_index  # noqa: E402
from rerender_report import render  # noqa: E402

CORRECTED_ON = "21 December 2026"
CHECKED = "The corrections were made and checked by hand against the source data, not by the automated pipeline."

DUBLIN_BIKES = {
    "headline": "Over 36 hours in August 2018, one in six Dublinbikes readings found a station with no bikes to rent",
    "observations": [
        "The 20,000 readings run from 12:30 on 1 August 2018 to late on 2 August 2018, across all 110 stations",
        "In 16.4% of readings a station had no bikes available, and in 4.6% it had no free stands to return a bike to",
        "Station sizes ranged from 16 to 40 stands, with a median of 30 and 3,515 stands across the network",
        "Only 138 of the 20,000 readings (0.7%) showed a station closed, and all of them came from a single station",
        "Available bikes and available stands show a negative correlation of -0.716: a docked bike fills a stand",
    ],
    "caveat": ("These are the first 20,000 rows of a file that covers July to October 2018, so they describe "
               "about a day and a half, not the whole period or the network today."),
    "why_it_matters": None,
    "why_it_matters_sources": [],
    "correction": ("An earlier version said Dublinbikes capacity fell 23% between January and February 2018. "
                   "That was wrong: the rows cover 1 to 2 August 2018, no station's capacity changed, and the "
                   "drop came from averaging a different set of stations on each day. The headline, findings "
                   "and caveat were rewritten, the capacity chart and a chart summing stands across readings "
                   "were removed, and the 'Why this matters' note, which discussed the false drop, was removed."),
    "keep_charts": [1],
}

BATHING_CHARTS = [
    {"chart_type": "lollipop",
     "title": "'Excellent Quality' accounts for 79% of 2025 classifications (120 of 152 bathing waters assessed).",
     "data": {"labels": ["Excellent Quality", "Good Quality", "Sufficient Quality", "Poor Quality", "Not classified"],
              "values": [120, 23, 7, 1, 1]}},
    {"chart_type": "lollipop",
     "title": "'Excellent Quality' accounts for 81% of 2024 classifications (122 of 150 bathing waters assessed).",
     "data": {"labels": ["Excellent Quality", "Good Quality", "Sufficient Quality", "Poor Quality", "Not classified"],
              "values": [122, 18, 4, 2, 4]}},
]
BATHING_OBS = [
    "120 of the 152 bathing waters assessed for 2025 (79%) were rated Excellent, 23 Good, 7 Sufficient and 1 Poor, with 1 not classified",
    "In 2024, 122 of the 150 bathing waters assessed (81%) were rated Excellent",
    "Donegal has the most identified bathing waters (21), followed by Dublin (19), Galway (18), and Kerry and Mayo (16 each)",
    "143 of the 153 identified bathing waters with an answer (93%) are flagged as at risk of short-term pollution",
    "84 of the 154 identified bathing waters (55%) hold Blue Flag status and 30 (19%) Green Coast status",
]
BATHING_CAVEAT = ("Figures cover all 243 locations in the EPA's bathing water API as checked on 21 December 2026. "
                  "Only the 154 'identified' bathing waters are classified; the other 89 locations carry no rating.")
BATHING_CORRECTION = ("An earlier version was built from only the first 50 of the API's 243 locations, because the "
                      "pipeline read one page of results. It said 86% of Irish bathing sites were Excellent and that "
                      "Mayo held 28% of sites. Across all classified bathing waters the 2025 figure is 79%, and "
                      "Donegal, not Mayo, has the most. The headline, findings, charts and caveat were rewritten.")

MOBY_CORRECTION = ("An earlier version said {share} of GPS readings were anomalous. That was wrong: the flagged values "
                   "were mostly bikes outside the tight city-centre cluster, which a statistical outlier test flags "
                   "by design. Only {zeros} readings ({zero_pct}) had no GPS position. The headline, findings and "
                   "caveat were rewritten, and the outlier chart and a chart that summed battery percentages were removed.")

PEDESTRIAN_CHART_TITLE = "'Pedestrians' accounts for 55% of counters with a user type (47 of 86)."
PEDESTRIAN_CORRECTION = ("An earlier version gave shares out of all 131 records, including the 45 with no details, "
                         "and read longitude outliers as {reading}. In fact at least one record has its latitude and "
                         "longitude swapped (a longitude of 53.344). The findings and chart title were corrected and "
                         "the outlier chart was removed.")

BEEF_RANKING_TITLE = ("By total Number, 'C' leads all Classification Cateogory categories with 2373415, "
                      "37% more than the runner-up 'E' (1734314).")
BEEF_TREND_TITLE = "Average count per category row by year. The 2019 point is a single week (data starts 30 Dec 2019)."
BEEF_STEERS = "Steers (category C) total 2,373,415 animals, 37% more than heifers (category E) at 1,734,314"
BEEF_CAVEAT = ("The yearly figures are averages of weekly counts per animal category and grade, not national weekly "
               "or annual totals. The data runs from 30 December 2019 to 6 December 2023, so the 2019 figure is a "
               "single week and 2023 is not a full year.")
BEEF_OLD_TREND = ("It also described the average count per category row as the average weekly slaughter, and "
                  "measured an 18% rise from 2019, which is a single week of data. ")
BEEF_CORRECTION = ("An earlier version said steers were 27% ahead of heifers; the correct figure is 37% more. "
                   "{trend}The headline, findings, chart titles and caveat were corrected.")
BEEF_FULL_YEARS = [
    "Across the four full years, the average count per row was about 4,863 in 2020, 4,635 in 2021, 5,001 in 2022 and 4,797 in 2023 (to 6 December)",
    "The average peaked in 2022, about 3% above 2020",
    "Cows (category D) are third at 1,317,773, ahead of young bulls (category A) at 469,412",
]

CORRECTIONS = {
    "2026-08-10-dublinbikes-api-dcc-2": DUBLIN_BIKES,
    "2026-10-17-dublinbikes-api-dcc": DUBLIN_BIKES,

    "2026-08-10-bathing-water-api-6": {
        "headline": "79% of Ireland's classified bathing waters were rated Excellent in 2025, and Donegal has the most sites",
        "observations": BATHING_OBS, "caveat": BATHING_CAVEAT, "charts": BATHING_CHARTS,
        "data_period": "2022–2025",
        "correction": BATHING_CORRECTION,
    },
    "2026-10-19-bathing-water-api": {
        "headline": "79% of Ireland's classified bathing waters were rated Excellent in 2025, and just one was rated Poor",
        "observations": BATHING_OBS, "caveat": BATHING_CAVEAT, "charts": BATHING_CHARTS,
        "data_period": "2022–2025",
        # Drop the second sentence, which tied Mayo's beaches to the false Mayo share.
        "why_it_matters": ("This follows national reporting showing 98% of sites met minimum standards in 2025, "
                           "but almost half experienced temporary closures or warnings, mainly linked to heavy "
                           "rainfall and wastewater overflows."),
        "correction": BATHING_CORRECTION + " A sentence about Mayo in 'Why this matters' was removed.",
    },

    "2026-08-10-moby-bikes-api-3": {
        "headline": "97% of Moby's Dublin fleet readings in late September 2020 were general-use e-bikes, and 3% had no GPS fix",
        "observations": [
            "19,367 of the 20,000 readings (97%) were 'DUB-General' bikes, with 372 'Workshop' and 261 'Private'",
            "The readings cover 88 bikes between 17:00 on 23 September and 03:00 on 29 September 2020",
            "598 readings (3.0%) recorded a latitude and longitude of 0, meaning the bike had no GPS position",
            "Every reading is an electric bike, and none shows a motor or smart lock",
        ],
        "caveat": ("These are the first 20,000 of 27,253 readings in a file that runs to 30 September 2020, so the "
                   "last day shown is partial and the week may not reflect the whole month."),
        "correction": MOBY_CORRECTION.format(share="one in five", zeros=598, zero_pct="3.0%") +
                      " A claim that average battery charge fell 15% over the week was also removed: it came "
                      "from the point where the rows were cut off, part-way through a night.",
        "keep_charts": [0],
    },
    "2026-10-18-moby-bikes-api": {
        "headline": "94% of Moby's Dublin fleet readings in early October 2020 were general-use e-bikes, and 3% had no GPS fix",
        "observations": [
            "18,826 of the 20,000 readings (94%) were 'DUB-General' bikes, with 939 'Workshop' and 235 'Private'",
            "The readings cover 94 bikes between 1 and 5 October 2020",
            "582 readings (2.9%) recorded a latitude and longitude of 0, meaning the bike had no GPS position",
            "Every reading is an electric bike, and none shows a motor or smart lock",
        ],
        "caveat": ("These are the first 20,000 of 122,723 readings in a file that covers all of October 2020, so "
                   "they describe five days, not the month."),
        "correction": MOBY_CORRECTION.format(share="one in six", zeros=582, zero_pct="2.9%") +
                      " The caveat also said the data covered only five days; the file covers the whole month.",
        "keep_charts": [0],
    },

    "2026-08-10-pedestrian-and-cycle-counter-api-for-dublin-region-2": {
        "headline": "Pedestrian-only counters make up more than half of Dublin's classified sensors, but a third of records lack details",
        "observations": [
            "Of the 86 counters with a user type, 47 (55%) count pedestrians only, 20 (23%) cyclists only and 19 (22%) both",
            "At least one counter has its latitude and longitude swapped: a recorded longitude of 53.344 is a latitude",
            "Setup dates show installation surges in specific months: 11 counters were installed on the same date in February 2019, and 9 more on the same date in August 2020, indicating coordinated rollout phases",
            "Over one-third of all records (34.35%) contain missing data across all five fields, meaning the dataset omits key information for many registered sensors",
        ],
        "caveat": ("The publisher acknowledges existing data quality issues with some sensors (specifically naming "
                   "Baggot Street Upper/Mespil Road/Bank), and swapped coordinates mean the locations need checking "
                   "before any mapping."),
        "chart_titles": {0: PEDESTRIAN_CHART_TITLE},
        "correction": PEDESTRIAN_CORRECTION.format(reading="a sign of problems affecting one in five counters"),
        "keep_charts": [0],
    },
    "2026-10-18-pedestrian-and-cycle-counter-api-for-dublin-region": {
        "headline": "Pedestrian counters outnumber cycling-only sensors by more than two to one across Dublin's monitoring network",
        "observations": [
            "Of the 86 counters with a user type, 47 (55%) count pedestrians only, 20 (23%) cyclists only and 19 (22%) both",
            "The network expanded significantly in 2019 and 2020, with 11 sensors installed in February 2019 (27th) and 9 in August 2020 (27th)",
            "At least one counter has its latitude and longitude swapped: a recorded longitude of 53.344 is a latitude",
            "Over one-third of records (34.35%) have missing location and setup information, indicating incomplete metadata in the API",
        ],
        "chart_titles": {0: PEDESTRIAN_CHART_TITLE},
        "correction": PEDESTRIAN_CORRECTION.format(reading="evidence that the network extends well beyond Dublin's core"),
        "keep_charts": [0],
    },

    "2026-08-10-national-beef-kill-figures-2023": {
        "headline": "Steers were the largest category in Ireland's beef kill from 2020 to 2023, 37% ahead of heifers",
        "observations": [BEEF_STEERS] + BEEF_FULL_YEARS,
        "caveat": BEEF_CAVEAT,
        # Drop the first sentence, which explained a 2020 "surge" that rests on one week of 2019 data.
        "why_it_matters": ("Ireland's beef sector is a critical export industry, with strong export performance "
                           "reported in recent years despite ongoing debates about climate targets and herd reduction."),
        "chart_titles": {0: BEEF_RANKING_TITLE, 1: BEEF_TREND_TITLE},
        "correction": BEEF_CORRECTION.format(trend=BEEF_OLD_TREND) +
                      " A sentence in 'Why this matters' that explained the 2020 rise was removed.",
    },
    "2026-10-18-national-beef-kill-figures-2023": {
        "headline": "Steers were the largest category in Ireland's beef kill from 2020 to 2023, 37% ahead of heifers",
        "observations": [BEEF_STEERS] + BEEF_FULL_YEARS,
        "caveat": BEEF_CAVEAT,
        # Drop the first sentence, whose "up 2% in 2020" contradicted the report's own figures.
        "why_it_matters": ("The 2020 census showed a record dairy herd, up 46% since 2010, alongside falling beef "
                           "cow numbers, reshaping the national beef supply and putting pressure on factories and "
                           "markets to absorb growing volumes from dairy-origin animals."),
        "chart_titles": {0: BEEF_RANKING_TITLE, 1: BEEF_TREND_TITLE},
        "correction": BEEF_CORRECTION.format(trend=BEEF_OLD_TREND) +
                      " A sentence in 'Why this matters' that put the 2020 rise at 2% was removed.",
    },
    "2026-12-20-national-beef-kill-figures-2023": {
        "headline": "Steers are Ireland's biggest beef category, 37% ahead of heifers.",
        "observations": [
            "Steers (category C) lead with 2,373,415 animals in total. That is 37% more than heifers (category E), the runner-up, at 1,734,314.",
            "Across the four full years, the average weekly count per animal type and grade was about 4,863 in 2020, 4,635 in 2021, 5,001 in 2022 and 4,797 in 2023.",
            "The average peaked at about 5,001 in 2022, about 3% above 2020.",
            "Counts per row vary hugely. The median is 2,812 and the maximum is 19,482, because small categories like veal sit alongside large ones like steers and cows.",
        ],
        "caveat": BEEF_CAVEAT,
        "why_it_matters": None,
        "why_it_matters_sources": [],
        "chart_titles": {0: BEEF_RANKING_TITLE, 1: BEEF_TREND_TITLE},
        "correction": ("An earlier version said steers were 27% ahead of heifers; the correct figure is 37% more. "
                       "It also measured an 18% rise from 2019, which is a single week of data, and its 'Why this "
                       "matters' note described the writing process instead of the topic, so it was removed."),
    },

    "2026-12-20-ballinamore-climate-data": {
        "replace": [("21 of 515 values (4.1%)", "21 of 513 values (4.1%)")],
        "chart_titles": {1: "21 of 513 Gdf values (4.1%) are statistical outliers (outside 1.5× IQR)."},
        "correction": "An earlier version gave 515 as the number of greatest-one-day-fall values; it is 513.",
    },
    "2026-12-20-spq20-persons-aged-15-years-and-over-who-participate-in-sport-and-or-physical-activity": {
        "replace": [("The dataset covers 75 combinations of six age groups and 13 types of sport",
                     "The dataset has 75 rows across six age groups and 13 types of sport")],
        "correction": "An earlier version called the 75 rows combinations of six age groups and 13 sports, which would be 78.",
    },
}

NARRATIVE_FIELDS = ("headline", "observations", "caveat", "why_it_matters", "why_it_matters_sources")


def corrected(pipeline_result: dict, fix: dict) -> dict:
    result = json.loads(json.dumps(pipeline_result))
    original = result.get("original_narrative") or json.loads(json.dumps(result["narrative"]))
    original_charts = result.get("original_chart_specs") or json.loads(json.dumps(result["chart_specs"]))
    narrative = json.loads(json.dumps(original))
    charts = json.loads(json.dumps(original_charts))

    for field in NARRATIVE_FIELDS:
        if field in fix:
            narrative[field] = fix[field]
    for old, new in fix.get("replace", []):
        narrative["observations"] = [o.replace(old, new) for o in narrative["observations"]]
        if not any(new in o for o in narrative["observations"]):
            raise ValueError(f"replacement not applied: {old!r}")
    if "charts" in fix:
        charts = fix["charts"]
    for i, title in fix.get("chart_titles", {}).items():
        charts[i]["title"] = title
    if "keep_charts" in fix:
        charts = [c for i, c in enumerate(charts) if i in fix["keep_charts"]]

    narrative["correction"] = f"This report was corrected on {CORRECTED_ON}. {fix['correction']} {CHECKED}"
    result["narrative"] = narrative
    result["chart_specs"] = charts
    result["original_narrative"] = original
    result["original_chart_specs"] = original_charts
    return result


def main():
    with connect() as conn:
        for slug, fix in CORRECTIONS.items():
            row = conn.execute("SELECT narrative_json FROM reports WHERE slug = ?", (slug,)).fetchone()
            if row is None:
                raise SystemExit(f"no stored report for {slug}")
            result = corrected(json.loads(row["narrative_json"]), fix)
            html = render(slug, result, {"data_period": fix["data_period"]} if "data_period" in fix else None)
            (SITE_OUT / "reports" / f"{slug}.html").write_text(html, encoding="utf-8")
            conn.execute(
                "UPDATE reports SET headline = ?, teaser = ?, narrative_json = ? WHERE slug = ?",
                (result["narrative"]["headline"], result["narrative"]["headline"],
                 json.dumps(result, default=str), slug),
            )
            print(f"[correct] {slug}")
    rebuild_index()
    print(f"[correct] {len(CORRECTIONS)} reports corrected; index and feeds rebuilt")


if __name__ == "__main__":
    main()
