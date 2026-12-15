# Intake questions: ask these before any search

The results are only as good as `profile.json`. **Never ask what the CV or GitHub profile already answers** (languages, frameworks, years, current role). Ask only about preferences and constraints a CV can't show.

1. **Read first.** Pre-fill from the CV. If a GitHub username is given, run `scout.py profile --user <login>`. It returns languages by bytes, dependencies from the user's manifests, and repos where they already have merged PRs.
2. **Ask only what's still unknown**, in short rounds: at most 4 questions per round, most important first, with sensible options plus "Other". Use the multiple-choice question tool when available, otherwise a compact numbered list.
3. **Confirm the pre-filled facts in one line**, for example "I read you as strong TypeScript + Python (Express, FastAPI), basic Go. Right?", so a misread doesn't skew every score.
4. If the user says "just go", use the defaults below and list them at the top of your first update.

**Hard limit: 2 rounds, 8 questions in total.** Round 1 is always asked, minus whatever is already answered. From Round 2, ask only the questions that would change *this* person's results.

---

## Round 1: must-haves

| # | Question | Why it matters | Default |
|---|---|---|---|
| 1 | **What's the goal?** Resume/portfolio · GSoC / LFX / Outreachy · learning a codebase · a specific project you want to get into | Changes the ranking: resume value, program orgs, small-and-friendly, or one repo | Resume/portfolio |
| 2 | **Will you write the code with an AI coding agent?** (Claude Code, Copilot, Cursor…) | Repos that ban AI-written code are dropped; disclosure rules get flagged | Yes, and disclosure is fine |
| 3 | **Hours per week** you can give it | Large issues are penalised when time is short | 6 h/week |
| 4 | **Your OS** for development (Windows / macOS / Linux) | Some projects only test on Linux/macOS (e.g. Home Assistant core). Windows users get a `Windows: use Docker/WSL` flag | Ask; if unknown, assume Linux and mention it |

## Round 2: only the ones that matter for this person

| # | Question | Why it matters | Default |
|---|---|---|---|
| 5 | **Languages / stack**: confirm or correct the levels (strong / working / basic) | Fit % | From CV / GitHub bytes |
| 6 | **Disk budget** for cloning and installing dependencies (GB) | Monorepos with Docker can need 5–10 GB; the score drops when a repo is over budget | 20 GB |
| 7 | **Kinds of issues**: bugs, docs, features, tests, performance | Filters and effort | Bugs + small features, docs OK |
| 8 | **Libraries or tools you use daily** that aren't in your repos | "Fix the library you use" is the most credible story on a resume | From manifests |
| 9 | **Projects to include or avoid** (dream repos, employer conflicts, ones that burned you) | Targets and exclusions | None |
| 10 | **Big famous repos vs smaller responsive ones?** | Famous = resume value but slow reviews and races; smaller = faster merges | Mix; minimum 500★ |
| 11 | **Program details** (only if the goal is a program): which program, which cohort, eligibility already checked? | Deadline labels and the `.ics` file | Next cohort of each |
| 12 | **Already contributed somewhere?** | Returning to a repo where you've merged before has the highest landability | From `profile --user` |

## Confirm-only (state these, don't ask)

- Output: Excel workbook + `claims/` drafts (+ `deadlines.ics` for program goals).
- About 10 recommended issues; the rest are shown as ranked/skipped for transparency.
- Read-only: nothing is posted, forked or starred; the user posts the claim drafts themselves.
- Uses the `gh` login if present (read-only), otherwise a smaller unauthenticated run.

## Standard requirements (apply even if the user didn't mention them)
- Every recommended issue is **open, unassigned, with no active PR and no fresh claim**, checked against live data on the run date.
- The repo **merges outside contributors' PRs** (measured, not assumed), and its AI policy is respected.
- Each top issue comes with a **claim draft** and a short **plan**, and its risks are named honestly.
- Every candidate dropped is listed on **Skipped** with the reason.
