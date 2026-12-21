"""Offline tests for T022: the story framework for Pass A and the matching
fact-check rules in Pass C. No Claude calls: the model is replaced by a stub,
so these test the wiring and the safety rules, not the quality of the prose."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from analyst import pass_a_draft, pass_c_verify
from analyst.pass_a_draft import SCHEMA, STORY_TYPES, SYSTEM_PROMPT, build_user_content, draft_narrative
from analyst.pass_c_verify import HeadlineRejected, apply_verification
from publish.build_site import env

DRAFT = {
    "angle": {"story_type": "gap", "one_line_story": "Steers far outnumber heifers.",
              "why_a_reader_cares": "It shows what Irish beef is made of."},
    "headline": "Steers outnumber heifers by more than a third in Ireland's beef kill",
    "standfirst": "Of the cattle slaughtered, 2,373,415 were steers against 1,734,314 heifers.",
    "observations": ["Steers lead: 2.37 million.", "Heifers come second: 1.73 million.", "Cows are third."],
    "caveat": "The data runs from 30 December 2019 to 6 December 2023.",
}


def _check(field, text, verdict="pass", index=None, corrected=None):
    c = {"field": field, "original_text": text, "verdict": verdict}
    if index is not None:
        c["index"] = index
    if corrected is not None:
        c["corrected_text"] = corrected
    return c


def _all_pass(draft=DRAFT):
    checks = [_check("headline", draft["headline"]), _check("standfirst", draft["standfirst"]),
              _check("caveat", draft["caveat"])]
    checks += [_check("observation", o, index=i) for i, o in enumerate(draft["observations"])]
    return {"checks": checks}


# --- Pass A: the prompt and schema ------------------------------------------

def test_schema_requires_an_angle_and_a_standfirst():
    assert {"angle", "headline", "standfirst", "observations", "caveat"} <= set(SCHEMA["required"])
    assert SCHEMA["properties"]["angle"]["properties"]["story_type"]["enum"] == STORY_TYPES


def test_every_story_type_is_explained_in_the_prompt():
    for story_type in STORY_TYPES:
        assert f"- {story_type}:" in SYSTEM_PROMPT


@pytest.mark.parametrize("rule", [
    "Never estimate, never invent",
    "Never say why something happened",
    "Never widen the scope",
    "truncated",
    "No hype words",
])
def test_the_accuracy_rules_are_in_the_prompt(rule):
    assert rule in SYSTEM_PROMPT


def test_draft_sends_metadata_insights_and_profile(monkeypatch):
    seen = {}

    def fake_call(system, user_content, tool_name, schema):
        seen.update(system=system, user=user_content, tool=tool_name, schema=schema)
        return DRAFT

    monkeypatch.setattr(pass_a_draft, "call_structured", fake_call)
    profile = {"row_count": 10, "truncation_note": "cut off at 20,000 rows"}
    insights = [{"category": "ranking", "description": "Steer leads."}]
    assert draft_narrative({"title": "Beef kill"}, profile, insights) == DRAFT
    assert seen["tool"] == "submit_narrative" and seen["schema"] is SCHEMA
    assert "Beef kill" in seen["user"] and "1. [ranking] Steer leads." in seen["user"]
    assert "cut off at 20,000 rows" in seen["user"]


def test_user_content_caps_the_ranked_insights_at_eight():
    insights = [{"category": "trend", "description": f"insight {i}"} for i in range(12)]
    text = build_user_content({}, {}, insights)
    assert "8. [trend] insight 7" in text and "insight 8" not in text


# --- Pass C: the fact-check rules -------------------------------------------

def test_fact_check_covers_the_standfirst_and_lively_writing_risks():
    fields = pass_c_verify.SCHEMA["properties"]["checks"]["items"]["properties"]["field"]["enum"]
    assert "standfirst" in fields
    for risk in ("Cause:", "Scope:", "Tone:", "simple\n  arithmetic"):
        assert risk in pass_c_verify.SYSTEM_PROMPT


def test_all_pass_keeps_everything_and_the_angle():
    result = apply_verification(DRAFT, _all_pass())
    assert result == DRAFT


def test_a_stripped_headline_fails_the_candidate_instead_of_publishing():
    v = _all_pass()
    v["checks"][0]["verdict"] = "strip"
    with pytest.raises(HeadlineRejected):
        apply_verification(DRAFT, v)


def test_a_corrected_headline_is_used():
    v = _all_pass()
    v["checks"][0] = _check("headline", DRAFT["headline"], "corrected", corrected="Steers lead the beef kill")
    assert apply_verification(DRAFT, v)["headline"] == "Steers lead the beef kill"


def test_a_stripped_standfirst_is_dropped():
    v = _all_pass()
    v["checks"][1]["verdict"] = "strip"
    result = apply_verification(DRAFT, v)
    assert "standfirst" not in result and result["headline"] == DRAFT["headline"]


def test_an_older_draft_without_a_standfirst_still_verifies():
    old = {k: v for k, v in DRAFT.items() if k not in ("standfirst", "angle")}
    checks = [c for c in _all_pass()["checks"] if c["field"] != "standfirst"]
    assert apply_verification(old, {"checks": checks}) == old


def test_observation_checks_match_by_position_when_the_quoted_text_drifts():
    v = _all_pass()
    # The checker quotes beat 1 with a stray trailing space and strips it.
    v["checks"][4] = _check("observation", DRAFT["observations"][1] + " ", "strip", index=1)
    result = apply_verification(DRAFT, v)
    assert result["observations"] == [DRAFT["observations"][0], DRAFT["observations"][2]]


def test_an_exact_text_match_wins_over_a_wrong_index():
    v = _all_pass()
    # Checker gives beat 2 the index of beat 0; the exact text identifies it.
    v["checks"] = [c for c in v["checks"] if c["field"] != "observation"] + [
        _check("observation", DRAFT["observations"][2], "corrected", index=0, corrected="Cows come third."),
    ]
    result = apply_verification(DRAFT, v)
    assert result["observations"] == [DRAFT["observations"][0], DRAFT["observations"][1], "Cows come third."]


# Two-sentence items: Pass C is asked for one check per item, but if it checks
# sentence by sentence, every verdict must still apply (Codex review on PR #5).
TWO = dict(DRAFT, standfirst="Steers led with 2,373,415 animals. That was because of exports.")


def test_a_stripped_second_sentence_strips_the_whole_standfirst():
    v = _all_pass(TWO)
    v["checks"][1] = _check("standfirst", "Steers led with 2,373,415 animals.")
    v["checks"].append(_check("standfirst", "That was because of exports.", "strip"))
    assert "standfirst" not in apply_verification(TWO, v)


def test_a_sentence_level_correction_is_spliced_into_the_item():
    v = _all_pass(TWO)
    v["checks"][1] = _check("standfirst", "Steers led with 2,373,415 animals.")
    v["checks"].append(_check("standfirst", "That was because of exports.", "corrected",
                              corrected="The figures don't say why."))
    assert apply_verification(TWO, v)["standfirst"] == "Steers led with 2,373,415 animals. The figures don't say why."


def test_a_whole_item_correction_replaces_it():
    v = _all_pass(TWO)
    v["checks"][1] = _check("standfirst", TWO["standfirst"], "corrected", corrected="Steers led with 2,373,415 animals.")
    assert apply_verification(TWO, v)["standfirst"] == "Steers led with 2,373,415 animals."


def test_a_stripped_sentence_inside_a_beat_strips_the_beat():
    draft = dict(DRAFT, observations=["Steers lead: 2.37 million. Exports drove it.", "Heifers: 1.73 million.", "Cows are third."])
    v = _all_pass(draft)
    v["checks"].append(_check("observation", "Exports drove it.", "strip", index=0))
    v["checks"][3] = _check("observation", "Steers lead: 2.37 million.", index=0)
    assert apply_verification(draft, v)["observations"] == ["Heifers: 1.73 million.", "Cows are third."]


def test_the_prompt_asks_for_one_check_per_item():
    assert "exactly one check per item" in pass_c_verify.SYSTEM_PROMPT


# --- The page ----------------------------------------------------------------

def _render(narrative):
    report = {"narrative": narrative, "chart_tags": [], "headline": narrative["headline"],
              "publisher": "DAFM", "licence": "CC-BY", "last_updated": "2024-03-06"}
    return env.get_template("report.html").render(report=report, site_title="Test", css="")


def test_the_standfirst_is_printed_under_the_headline():
    html = _render(DRAFT)
    assert '<p class="standfirst">' in html
    assert html.index('class="headline"') < html.index('class="standfirst"')
    assert "one_line_story" not in html and DRAFT["angle"]["one_line_story"] not in html


def test_an_older_report_without_a_standfirst_still_renders():
    old = {k: v for k, v in DRAFT.items() if k not in ("standfirst", "angle")}
    assert '<p class="standfirst">' not in _render(old)
