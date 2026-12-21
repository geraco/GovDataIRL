# Story framework for the daily report

The prompt in `analyst/pass_a_draft.py` is built on this framework. Change the
two together.

## Why it exists

Early reports read like statistics printouts. Headlines restated a correlation
("monthly rainfall tracks the count of wet days very closely"), observations
listed every figure in the profile, and nothing told the reader why the
finding mattered. The goal is a story a curious Irish reader would finish,
without losing any accuracy: 7 of the first 14 reports had false headlines
(`reviews/2026-12-21-early-reports.md`), so livelier
writing must never come from looser claims.

## The shape of a report

| Part | Length | Job |
| --- | --- | --- |
| Headline | 8 to 14 words | Who or what did what, with the striking number or contrast |
| Standfirst | 1 or 2 sentences, under 45 words | Why it matters, and the one number that backs it |
| Story beats | 3 to 5, one or two sentences each | Evidence, contrast, exception, context, what the data can't say |
| Caveat | 1 or 2 sentences | The limit a reader most needs to judge the story |

The standfirst is printed under the headline and is the teaser on the archive
page and in the feeds. Older reports have none and still render.

## Step 1: find the angle

The writer picks one angle before writing, and records it (story type, the
story in one sentence, why a reader cares). The angle is stored with the
draft and given to the fact-checker; it is never published.

Story types:

- **surprise**: the data cuts against what a reader would assume
- **big_change**: a jump, a fall or a turning point
- **gap**: top against bottom, or one group against another
- **concentration**: a few account for most of the total
- **moves_together**: two measures rise and fall together (never "causes")
- **human_scale**: a total that only lands per day, per person or one in N
- **data_itself**: the honest story is a gap or limit in the data
- **quiet**: little happened, said plainly

## Step 2: write it

- Meaning first, then the number.
- Numbers side by side, so the size is felt.
- Translate to human scale with simple arithmetic only, and show the inputs.
- Real names, not codes or column names. No jargon (correlation, outlier, IQR).
- Short sentences, Irish and British spelling, no hype words, no filler.

## Lively, not loose

These hold whatever the angle:

1. Every number is in the profile or insights, or is arithmetic on them that
   the text shows.
2. No cause the data doesn't record.
3. No scope wider than the data (one station is not Ireland).
4. A truncated file gets no story about change over time.
5. A dull dataset gets the quiet story, told well, not invented drama.

## The fact-check (Pass C)

Pass C checks the headline, standfirst, every beat and the caveat for
numbers, direction, cause, scope and tone, and redoes any arithmetic. It
corrects with a small rewrite where it can, and strips what it can't fix.

- A stripped headline fails the candidate (`HeadlineRejected`), and `run.py`
  re-rolls. It used to publish the unchecked original.
- A stripped standfirst is dropped; the page shows the headline alone.
- Pass C gives one check per item. If it checks sentence by sentence anyway, every verdict applies: a stripped sentence strips the item, and a sentence correction is spliced in. A check whose quote drifts slightly still applies by field and position.
