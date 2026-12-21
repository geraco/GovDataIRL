"""Optional context pass — uses Claude's server-side web_search tool to find
real-world relevance (news, debate, commentary) for the headline finding.
Best-effort and non-fatal: if search finds nothing relevant, or the call
fails for any reason, the report still publishes without this section
(spec §10's resilience principle — a missing enhancement is not a failure).

Deliberately NOT fact-checked by Pass C: these are external claims about the
world, not claims about the dataset, and must read as attributed reporting/
commentary rather than verified statistics — the prompt below enforces that
distinction explicitly.
"""
import re

from config import ANALYST_MODEL, ANTHROPIC_API_KEY
from .client import _get_client

# The note is printed as the site's own words. Two published reports opened with
# the model describing its search instead ("The search results did not reveal...",
# "I didn't run a search, so..."). A note that talks about the search, or in the
# first person, is dropped and the report publishes without the section.
_PROCESS_TALK = re.compile(
    r"\b(search(es|ed|ing)?|search results|my research|I|I'm|I've|I'll|I'd|me|my)\b"
    r"|\b(found|find|couldn't find|could not find)\b.{0,40}\b(coverage|news|results|articles)\b",
    re.IGNORECASE,
)


def is_publishable_note(text: str) -> bool:
    return bool(text) and not _PROCESS_TALK.search(text)

SYSTEM_PROMPT = """You are researching real-world context for a short Irish data-journalism
piece. You will be given the piece's headline finding and dataset topic.

Use web search to find recent, genuinely relevant Irish news coverage, public
debate, or commentary connected to this specific finding or topic — not just
the general subject area.

Write a short "why this matters" note (2-3 sentences, plain language) for a
general reader explaining the real-world relevance of this finding. If you
find genuinely relevant coverage, ground the note in it and you may
reference what was reported (e.g. "this follows..."). If nothing you find is
genuinely and specifically relevant, do not force a connection — instead
write 1-2 sentences on the topic's general real-world relevance based on
what the dataset itself covers, and do not claim to have found related
coverage. Never mention searching, your research or what you did or did not
find, and never write in the first person: the note is printed as the
site's own words.

Critical rule: anything you state that comes from a web search is your
research, not a verified statistic from the dataset — do not present it with
the same certainty as the dataset's own numbers, and do not invent numbers
of your own. Keep the whole note under 60 words.

Output format: respond with ONLY the finished note itself, as plain prose.
No preamble ("Based on my search..."), no restating your instructions, no
markdown formatting, no heading or label — the note is inserted directly
under a "Why this matters" heading that already exists in the page."""


def research_context(metadata: dict, narrative: dict) -> dict | None:
    if not ANTHROPIC_API_KEY:
        return None
    try:
        client = _get_client()
        user_content = (
            f"Headline finding: {narrative['headline']}\n"
            f"Dataset topic: {metadata['title']} (publisher: {metadata['publisher']})\n"
            f"Description: {metadata.get('description', '')[:500]}"
        )
        resp = client.messages.create(
            # max_tokens covers thinking and search turns, not just the 60-word note.
            model=ANALYST_MODEL, max_tokens=2000,
            thinking={"type": "between_tools"}, output_config={"effort": "low"},
            system=SYSTEM_PROMPT,
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}],
            messages=[{"role": "user", "content": user_content}],
        )
    except Exception as e:
        # Web search unavailable/failed — the report still publishes without it,
        # but log why so a broken call can't silently remove the section for good.
        print(f"[context] web-search pass failed: {type(e).__name__}: {e}")
        return None

    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    if not is_publishable_note(text):
        if text:
            print(f"[context] dropped a note that describes the search, not the topic: {text[:120]!r}")
        return None

    sources = []
    seen = set()
    for block in resp.content:
        if block.type != "text":
            continue
        for citation in getattr(block, "citations", None) or []:
            url = getattr(citation, "url", None)
            title = getattr(citation, "title", None)
            if url and url not in seen:
                seen.add(url)
                sources.append({"url": url, "title": title or url})

    return {"text": text, "sources": sources[:3]}
