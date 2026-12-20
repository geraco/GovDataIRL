# CLAUDE.md — Ireland Open Data Analyst

Discovers a live dataset on data.gov.ie, profiles it deterministically, detects insights, runs an AI narrative and fact-check pass, and publishes a static report to GitHub Pages (`https://geraco.github.io/GovDataIRL/`). Design docs: `IRELAND_DATA_ANALYST_SPEC.md`, `README.md`.

## Things that matter here

- **This is a public site that runs unattended.** A GitHub Actions workflow runs `run.py` daily at 06:00 UTC and commits `docs/` and `db/datagovie.sqlite` back to `main`. Pull before working here or you will conflict with the bot.
- **Every pipeline run spends real Anthropic credits.** Do not run `python run.py` to "see if it works". Test with the deterministic modules (`profiling/`, `rendering/selector.py`) and fixed sample data instead.
- **Never touch `.env`** (git-ignored; holds `ANTHROPIC_API_KEY`) and never put a key in the workflow, the Worker, or `docs/`. The Cloudflare Worker in `worker/` holds the GitHub token as a Worker secret, never in the repo.
- **The AI never binds chart fields.** `rendering/selector.py` is deterministic code on purpose (ADR-001); do not reintroduce an AI chart-spec pass.
- **`docs/` is the required folder name** for GitHub Pages branch-deploy. Do not rename it.
- Python dependencies are currently unpinned (`TD-002` in `.project-status/technical-debt.json`).

## Project status protocol — Ireland Open Data Analyst

This project maintains a `.project-status/` directory so that a Claude Code Project
Development Monitor can report on it. The directory is **committed to the repository**, not
gitignored.

Everything in this section is your responsibility because it needs judgement. Timestamps,
activity events, session records and commit events are written mechanically by hooks; do
not write them by hand.

### What you own

| File | You maintain |
| --- | --- |
| `project.json` | `currentTaskId`, `currentPhaseId` |
| `tasks.json` | task status, acceptance criteria, dependencies, related files |
| `roadmap.json` | phases: id, name, order, objective, exit criteria |
| `requirements.json` | requirement status and its links to tasks |
| `decisions.json` | ADRs, and questions that need the user |
| `blockers.json` | blockers, resolved rather than deleted |
| `technical-debt.json` | compromises made knowingly |
| `sessions.json` | the summary narrative and task attribution only |

**Hooks own `activity.json` entirely, and the timings inside `sessions.json`.** Never edit
either by hand. No file has two writers.

`test-results.json` is written by the project's own test process and by nothing else.
Never write it yourself: a hand-typed test result is exactly the self-report the monitor
exists to distrust.

### Before beginning a task

1. Identify the task in `tasks.json`.
2. Check its `dependsOn` — every one must be `COMPLETE`.
3. Set its status to `IN_PROGRESS`.
4. Set `currentTaskId` in `project.json` to that task.

Exactly one task may be `IN_PROGRESS`. Two means one was never closed out, and the monitor
will report it.

### During development

- Tick an acceptance criterion only when it **genuinely** holds. Record what makes it
  hold, not the word "done".
- Record a material design decision as an ADR in `decisions.json`, **with its rejected
  alternatives**. An ADR with no alternatives records a preference, not a decision.
- Record a blocker the moment it appears, with what it blocks.
- Record a compromise as technical debt rather than concealing it. Debt with no target
  phase is debt with no plan.
- Keep `requirementIds` on tasks and `taskIds` on requirements in step. They are checked
  in both directions.
- If a question needs the user, put it in `decisionsRequired` and **stop**. Do not choose
  on their behalf and carry on.

### On completing a task

1. Run the tests. Let the project's own test process write `test-results.json`.
2. Verify every acceptance criterion. **Never mark a task complete merely because code was
   produced.** If a criterion does not hold, the task is not complete, whatever the code
   looks like.
3. Update the requirements the task contributes to.
4. Set the task to `COMPLETE` with `completedAt`.
5. **Put the task id in the commit message.** This is the single thing that lets the
   monitor corroborate the claim at all: without it, "complete" is true only because the
   file says so. Put the id in the subject line, e.g. `T037 Dashboard navigation`.
6. Set `currentTaskId` to `null` if no task is starting immediately. `null` is correct
   between tasks and better than pointing at something finished.

### Writing status files

**Every write must be atomic.** The monitor polls and may read at any instant; a
half-written file is either a parse error or, worse, valid JSON with missing data.

1. Serialise the complete new content.
2. Write it to a temporary file **in the same directory** — `tasks.json.tmp-<random>`.
3. `fsync` where the platform supports it.
4. `rename` the temporary file over the target.

`rename` within a directory is atomic on NTFS and on POSIX filesystems: a reader sees
either the whole old file or the whole new one. The temporary file must share the target's
directory, because rename is only atomic within a filesystem. Never open the target for a
truncating write, and never write it in stages.

### Timestamps

Read the clock. Never type a timestamp by hand, and never copy one from a directory
listing: local time is not UTC, and an offset error puts every declared time out by hours
in a way that only surfaces later as a drift finding.

### What the monitor will notice

Six checks compare what these files declare against what the repository shows. They are
not there to catch bad faith; they are there because protocol adherence decays across long
sessions and context compaction.

| Check | Fires when |
| --- | --- |
| D1 | a task is `COMPLETE` with no commit referencing it and no change to its related files |
| D2 | commits are materially newer than the last activity event |
| D3 | a session claims more commits or completions than the repository shows |
| D4 | two tasks are `IN_PROGRESS`, or `currentTaskId` points at a finished or missing task, or recent commits reference other tasks |
| D5 | test results predate the current source |
| D6 | a requirement is `IMPLEMENTED` while the tasks implementing it are not complete |

A commit touching only `.project-status/` corroborates nothing. It changed the
declaration, not the software.

### The rule behind all of it

Do not mark something complete because code was produced. Drift detection exists to catch
that, but it is a control of last resort and not permission to be sloppy — it can tell that
a commit referencing a task exists, never that the work was actually done.
