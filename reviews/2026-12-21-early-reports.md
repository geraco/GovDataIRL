# Review of the 14 published reports (T014, DR-001)

Reviewed 2026-12-21 by Claude at gerry's request (DR-001: "Review the published reports"). gerry then asked for the reports and the bugs behind them to be fixed: see "What was done" at the end. Waiting on gerry's sign-off.

## Verdict

Four datasets have a headline that is false or badly misleading. That covers 7 of the 14 reports. Every report with a ranking chart quotes a wrong percentage, because of a formula bug. Two reports publish the AI's own working notes as the "Why this matters" text.

The fact-check pass (Pass C) did its job: it checks each claim against the computed profile. But most of these errors are already in the profile, put there by deterministic code. They come from the row cap cutting a file short, no pagination, the "% ahead" formula, and outlier detection run on coordinates. So Pass C passes them.

## How it was checked

- I read every report in `docs/reports/`.
- For Dublin Bikes and both Moby files, I downloaded the source CSV and re-ran `profiling/profiler.py` on the same 20,000 rows. No AI calls.
- The EPA bathing water API refused requests from the review workspace (HTTP 403). It was then read through a browser on gerry's computer: the API declares `count: 243` and serves 50 per page with a `_links.next` link, so the reports used page 1 only. Confirmed.
- The pedestrian counter file returned HTTP 500, so that finding rests on the report's own published statistics.

## Serious: the headline is wrong

### Dublin Bikes (2026-08-10, 2026-10-17)

The claim is "Network shrank 23% in one month, Jan to Feb 2018". This is false.

- The 20,000 rows actually cover **1 to 2 August 2018**, about 36 hours. The profiler reproduces the published averages exactly: 31.9545 and 24.5411, daily.
- **No station's capacity changed** (0 of 110 stations).
- Day 2 holds only 17 of the 110 stations, because the 20,000-row cut ended there. The "drop" is just a different mix of stations being averaged.
- The periods are labelled 2018-01-08 and 2018-02-08. Today's code labels them 2018-08-01 and 2018-08-02, so the date-label bug is no longer reproducible.

### Bathing water (2026-08-10, 2026-10-19)

The claims are "86% of Irish bathing sites" and "Mayo is 28% of sites". These are wrong.

- The dataset has exactly 50 sites. Ireland has about 150 identified bathing waters (see [EPA 2025 report](https://www.epa.ie/publications/monitoring--assessment/freshwater--marine/bathing-water-quality-in-ireland-in-2025.php)).
- `connectors/generic_json.py` never followed pagination, and the API has 243 records, 50 per page. The Mayo share came from the API's ordering: the first page holds 14 Mayo sites, but across all 154 identified bathing waters Donegal has the most (21) and Mayo has 16.
- Across all 152 bathing waters assessed for 2025, 120 (79%) were Excellent, not 86%.
- The charts show three years of classifications but never say which years they are ("Year1", "Year2", "Year3"). The "Data covers 2026" badge doesn't match classifications that the text dates to 2022 to 2025.

### Moby Bikes (2026-08-10, 2026-10-18)

The claims are "One in five (or one in six) GPS readings anomalous". These are misleading.

- In the September file, only 598 of the 4,239 flagged longitudes are 0.0, which means GPS is missing. The rest are normal bikes outside the tight city-centre cluster that the 1.5×IQR rule flags.
- The October caveat says "only five days". That is simply where the 20,000-row cap stopped: the file covers the whole of October 2020.
- "Battery levels totalled 1,236,612" sums battery percentages, which means nothing.

### Pedestrian and cycle counters (2026-10-18)

The claim is "Outliers suggest the network extends well beyond Dublin". This is wrong.

- The report's own statistics show a maximum longitude of 53.344, which is a latitude value. Some rows have latitude and longitude swapped.
- 28 outliers out of 86 rows with coordinates is 33%, not "28 of 131" (21.4%). The 2026-08-10 version calls it a data quality problem, which is closer to right.

## Wrong number in every ranking chart (code bug)

At `profiling/insights.py:160`, the gap is divided by the leader, not the runner-up. So "X% ahead of runner-up" really means "the runner-up is X% smaller".

- **Beef (all 3 reports):** steers at 2,373,415 are **37%** more than heifers at 1,734,314, not 27%. Two reports rewrite this as "27% more than heifers".
- **Dublin Bikes:** "99% ahead" should be about 108 times as large.
- **Moby:** "97% ahead" and "96% ahead" are wrong in the same way.

## Beef kill (2026-08-10, 2026-10-18)

- The headline says "average weekly slaughter rose from 4,077 to 4,797". That number is the mean per category-and-grade row, not the weekly national kill.
- The "2019" period is a single week (the data starts on 30 Dec 2019), so the 18% and 19% rises rest on one week.
- The 2026-12-20 version adds a caveat that explains this correctly.
- The 2026-10-18 "Why this matters" says slaughter rose 2% in 2020, which contradicts its own 19%.

## AI working notes published as text

- **Dublin Bikes 2026-10-17:** the text reads "The search results did not reveal... Since I couldn't find genuinely relevant coverage, I will write a brief note..."
- **Beef 2026-12-20:** the text reads "I didn't run a search, so this draws only on what the dataset covers."

## Minor

- **Ballinamore:** it says "21 of 515" Gdf values, but its own count is 513.
- **SPQ20:** "75 combinations of six age groups and 13 types of sport" doesn't add up, since 6 × 13 = 78. Several claims come from a 20-row sample, which the report does disclose.

## Held up

- Cork (Douglas) rainfall.
- Ballinamore, apart from the count above.
- SPQ20, which is weak but discloses its limits.
- Beef 2026-12-20, apart from the 27%.

## Suggested next steps (need gerry)

1. Take down or correct the reports with false headlines: both Dublin Bikes, both bathing water, both Moby, and pedestrian 2026-10-18. The site is public.
2. Fix the code. Each fix is deterministic and testable without AI calls:
   - the "% ahead" formula;
   - skip outlier insights on latitude and longitude;
   - follow pagination in `generic_json`;
   - flag when the row cap truncates a file, and don't build time-series insights from a truncated window;
   - stop "Why this matters" text that talks about the AI's own search.
3. Sign off this review to close T014.

## What was done (2026-12-21)

**Code (T021).** Each bug behind these errors was fixed and covered by tests in `tests/test_report_review_fixes.py`:

- The "% ahead" formula now gives the lead relative to the runner-up.
- Outlier insights are skipped for coordinate, ID and calendar columns, and shares use the column's non-null count.
- The generic JSON connector follows next-page links. It refuses a dataset when it can fetch only part of the declared total.
- A datastore table cut off at the row cap is flagged. It gets no time series and no data-period label, and its CSV file is read instead where there is one.
- The data-period badge ignores admin timestamps.
- A "Why this matters" note that talks about the search, or in the first person, is dropped.
- Boolean columns no longer crash the profiler.

**Reports (T014).** `scripts/correct_reports_2026_12_21.py` rewrites the stored narrative of 13 reports and re-renders their pages, the archive and the feeds. It makes no AI calls. Each corrected page carries a visible correction note that says what was wrong. The original narrative is kept in the database under `original_narrative`. The script is idempotent, so it can be re-run on a newer `main`.

Cork (Douglas) rainfall needed no change.
