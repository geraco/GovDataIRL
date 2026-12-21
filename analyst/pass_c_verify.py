"""Pass C — fact verification. Spec §5.4/§10: no unsupported quantitative
claim ships. Separate model call, given the Pass A narrative + raw profile,
checks every number/trend/superlative against the profile.

Pass A is now asked to write a livelier story (analyst/STORY_FRAMEWORK.md), so
this pass also checks the ways lively writing goes wrong: simple arithmetic
that doesn't add up, a cause the data doesn't record, a scope wider than the
data, and wording that makes a number sound bigger than it is."""
import json

from .client import call_structured

SYSTEM_PROMPT = """You are the fact-checker for a short data story about an Irish open
dataset. You will be given the draft story, the statistical profile it was
written from, and insights pre-computed from that profile (percentages, gaps,
correlations). The profile and insights are ground truth. The draft's
"angle" is the writer's own summary of the story; it is not published, but
use it to judge whether the story as a whole holds up.

Check every published item: the headline, the standfirst, each observation
and the caveat. Give exactly one check per item, even when the item has two
sentences: quote the whole item as original_text, give its field and, for
observations, its 0-based index. A correction replaces the whole item, so
corrected_text must be the complete item with only the faulty part fixed.

An item passes only if every claim in every sentence of it holds:
- Numbers: each one is present in the profile or insights, or is simple
  arithmetic on them (a ratio, a share, a difference, "one in N", a
  division by days or weeks) that you have redone and that comes out right
  after sensible rounding. A misremembered number is a failure even when
  close.
- Direction and superlatives: "rose", "fell", "highest", "most", "more than
  double" must match the data.
- Cause: the sentence must not say or imply why something happened unless
  the data records the reason. "Moved together" is fine; "because", "driven
  by", "led to", "thanks to" are not.
- Scope: the sentence must not claim more coverage than the data has (one
  station is not "Ireland"; a sample or a cut-off file is not the whole; a
  single week is not a year).
- Tone: the wording must not make a number sound bigger or more alarming
  than it is ("soaring" for a 3% rise, "crisis", "staggering").

Verdicts:
- pass: every claim holds.
- corrected: a number, direction, cause, scope or tone problem that can be
  fixed by a small rewrite. Give the corrected item, keeping the
  writer's voice and using true values from the profile. Prefer this to
  strip when the sentence's core claim is true.
- strip: the item's core claim is fabricated or unsupported and can't be
  fixed without inventing something. Do not invent a fix."""

SCHEMA = {
    "type": "object",
    "properties": {
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": ["headline", "standfirst", "observation", "caveat"]},
                    "index": {"type": "integer", "description": "For observations: 0-based position in the draft's list"},
                    "original_text": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["pass", "corrected", "strip"]},
                    "problem": {"type": "string", "description": "For corrected or strip: what was wrong (number, direction, cause, scope, tone)"},
                    "corrected_text": {"type": "string", "description": "Required if verdict is 'corrected'"},
                },
                "required": ["field", "original_text", "verdict"],
            },
        }
    },
    "required": ["checks"],
}

MIN_SENTENCE_QUOTE = 12  # shorter quotes are fragments, too likely to match by chance

# Published fields; "angle" is editorial metadata and is never printed.
_PUBLISHED_FIELDS = ("headline", "standfirst", "observations", "caveat")


def verify_narrative(narrative: dict, profile: dict, insights: list[dict]) -> dict:
    user_content = (
        f"Draft story:\n{json.dumps(narrative, indent=2)}\n\n"
        f"Pre-computed insights (ground truth):\n{json.dumps(insights, indent=2, default=str)}\n\n"
        f"Statistical profile (ground truth):\n{json.dumps(profile, indent=2, default=str)}"
    )
    return call_structured(SYSTEM_PROMPT, user_content, "submit_verification", SCHEMA)


class HeadlineRejected(RuntimeError):
    """The fact-checker stripped the headline. run.py treats this like any
    other per-candidate failure and re-rolls, rather than publish a headline
    that failed the check."""


def apply_verification(narrative: dict, verification: dict) -> dict:
    """Auto-correct or strip claims per Pass C verdicts. Never publishes an
    open/unresolved flag (spec §10) — 'strip' removes the item outright.

    Pass C is asked for one check per item, quoting the whole item. A check is
    applied to an item when it quotes the item exactly, quotes one sentence of
    it, or (failing both) sits at the item's field and position with a quote
    that matches no other item. When several checks land on one item, a strip
    wins, and sentence-level corrections are spliced into the item; a
    correction that can't be placed strips the item rather than publish an
    unchecked or truncated version."""
    checks = verification["checks"]
    published = [narrative["headline"], narrative.get("standfirst"), narrative["caveat"],
                 *narrative["observations"]]
    published = [p for p in published if p]

    def quotes_part_of(c: dict, text: str) -> bool:
        quote = (c["original_text"] or "").strip()
        if quote == text:
            return True
        # A quoted sentence of this item; not a short fragment, and not
        # another item of the draft that happens to appear inside this one.
        return len(quote) >= MIN_SENTENCE_QUOTE and quote in text and quote not in published

    def checks_for(field: str, index: int | None, text: str) -> list[dict]:
        found = [c for c in checks if quotes_part_of(c, text)]
        if found:
            return found
        for c in checks:
            same_place = c["field"] == field and (field != "observation" or c.get("index") == index)
            if same_place and (c["original_text"] or "").strip() not in published:
                return [c]
        return []

    def resolve(field: str, text: str, index: int | None = None) -> str | None:
        found = checks_for(field, index, text)
        if any(c["verdict"] == "strip" for c in found):
            return None
        result = text
        for c in found:
            if c["verdict"] != "corrected" or not c.get("corrected_text"):
                continue
            quote = c["original_text"].strip()
            if quote == text or quote not in result:
                if len(found) > 1:
                    return None   # can't tell how to combine a whole-item rewrite with others
                result = c["corrected_text"]
            else:
                result = result.replace(quote, c["corrected_text"].strip(), 1)
        return result

    result = {k: v for k, v in narrative.items() if k not in _PUBLISHED_FIELDS}

    headline = resolve("headline", narrative["headline"])
    if headline is None:
        raise HeadlineRejected(f"fact-check stripped the headline: {narrative['headline']!r}")
    result["headline"] = headline

    if narrative.get("standfirst"):
        standfirst = resolve("standfirst", narrative["standfirst"])
        if standfirst:
            result["standfirst"] = standfirst

    result["observations"] = [
        o for o in (resolve("observation", o, i) for i, o in enumerate(narrative["observations"])) if o
    ]
    result["caveat"] = resolve("caveat", narrative["caveat"]) or narrative["caveat"]
    return result
