# 🔭 Good First PR

**Find open-source issues you can actually get merged.** Give Claude your CV or GitHub username and get back ~10 issues that are still unclaimed, in repos that really merge outside contributors' PRs, ranked in an Excel workbook with a draft claim comment for each.

![Claude Skill](https://img.shields.io/badge/Claude-Skill-D97757) ![Works with Codex](https://img.shields.io/badge/Codex-compatible-412991) ![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB) ![Stdlib only](https://img.shields.io/badge/deps-stdlib%20%2B%20openpyxl-lightgrey) ![License: MIT](https://img.shields.io/badge/License-MIT-green)

**[Website](https://dsumeet14.github.io/good-first-pr/)** · [Install](#install) · [Example workbook](examples/Example_Good_First_PRs.xlsx) · [FAQ](#faq)

![The Ranked Issues tab from a real run](docs/hero.png)
<sub>The <b>Ranked Issues</b> tab from a real run on 15 Dec 2026, for a fictional TypeScript + Python backend developer on Windows.</sub>

---

## Why

"good first issue" lists are mostly dead ends. In the test run behind the screenshot, **395 of the 540 issues that were checked in full had to be dropped**: 225 already had an open PR, 50 were claimed in the comments, 72 looked fine until a reviewer read the thread, and the rest were stale, already fixed, or in repos that turn away outside PRs or AI-written code. And 40 of the 126 repos with enough data had merged fewer than half of their outside PRs.

This skill checks what you'd otherwise check by hand, against live GitHub data, before it recommends anything:

| For each repo | For each issue |
|---|---|
| Outside-contributor **merge rate** (last 90 days) | **Assigned**? Open or linked **PRs** (incl. from forks)? |
| **Median time** to a maintainer's first reply | **Claimed** in the comments? By how many people? |
| Does it accept outside PRs at all? Vouch needed? | Did the **reporter offer to fix** it? |
| **Bots** that open fixes for fresh issues | Did a **maintainer invite a PR**, or push back? |
| **AI policy**: ban, disclosure, own words (quoted) | Bug with a **reproduction**? Needs a decision first? |
| **CLA / DCO**, claim rules, PR template, base branch | **Stale**? Opened an hour ago in a hot repo? |
| **Setup cost**: toolchain, disk, Windows/WSL | Effort (S/M/L) vs your hours per week |

## Install

| Where | Command |
|---|---|
| **Claude Code** (plugin, v2.1.275+) | `/plugin install good-first-pr --marketplace dsumeet14/good-first-pr` |
| **Claude Code** (any version, from a terminal) | `claude plugin marketplace add dsumeet14/good-first-pr && claude plugin install good-first-pr@good-first-pr` |
| **Any agent** ([skills CLI](https://github.com/vercel-labs/skills)) | `npx skills add dsumeet14/good-first-pr` |
| **Codex** | `git clone https://github.com/dsumeet14/good-first-pr && mkdir -p ~/.agents/skills && cp -r good-first-pr/skills/good-first-pr ~/.agents/skills/` |
| **claude.ai** | Download `good-first-pr.skill` from [Releases](https://github.com/dsumeet14/good-first-pr/releases) (or run `bash package.sh`) → *Settings → Capabilities → Skills → Upload* |

**Requirements:** Python 3.9+, `pip install openpyxl` (workbook only), and ideally the [GitHub CLI](https://cli.github.com/) logged in (`gh auth login`). The scripts only read with your token. Without `gh` it still works, unauthenticated and at a smaller scale (60 requests/hour).

## Usage

Attach your CV (or give your GitHub username) and ask:

> Find me open-source issues I can realistically get merged this month. I want them for my resume. I'm on Windows, have about 6 hours a week, and I use Claude Code for coding.

Claude asks only what your CV doesn't answer (goal, AI use, hours, OS, disk budget…), then runs discovery and vetting and hands you:

- `Good_First_PRs_<You>.xlsx`: **How to Read · Ranked Issues · Repo Health · Skipped**
- `claims/<owner>-<repo>-<issue>.md`: a draft claim comment, plan and pre-flight checklist per top issue ([example](examples/claims/aws-aws-cdk-26832.md)). **You** post them.
- `deadlines.ics`: GSoC / LFX deadlines, if you're aiming for a program.

More prompts:
- "I want to get into GSoC 2027. Which orgs match my Python + Django background, and what can I land before proposals open?"
- "Find bugs in the libraries I already use: here's my `package.json` and `requirements.txt`."
- "I only want issues in `fastapi/fastapi` or `encode/httpx`."
- "Here's my GitHub: `octocat`. What should I contribute to next?"

## How it works

```
             CV and/or GitHub username
                        │
                        ▼
              ┌───────────────────┐
              │  Intake questions │  only what the CV can't answer
              └─────────┬─────────┘  (goal · AI use · hours · OS · disk)
                        ▼
              ┌───────────────────┐
              │   profile.json    │  languages · keywords · dependencies
              └─────────┬─────────┘
        ┌───────────────┼────────────────┬────────────────┐
        ▼               ▼                ▼                ▼
   Labels agent     Deps agent     "PRs welcome"    Programs agent      ← parallel
  good-first-issue  libraries you  maintainer       GSoC / LFX orgs        discovery
  help-wanted by    already use    comments         (+ live dates)
  language & repo   (npm/PyPI/Go)
        └───────────────┴──── discover_*.json ───────────┘
                        ▼
              ┌───────────────────┐
              │  scout.py vet     │  repo health (merge rate, reply time,
              │                   │  bots, AI policy, CLA, setup) +
              └─────────┬─────────┘  issue checks (claims, PRs, repro…)
        ┌───────────────┼────────────────┐
        ▼               ▼                ▼
   Reviewer A      Reviewer B       Reviewer C        ← parallel: read every
   (top 1–10)      (top 11–20)      (top 21–30)          thread by hand
        └───────── review_*.json ────────┘
                        ▼
   build_workbook.py → .xlsx   draft_claims.py → claims/   export_ics.py → .ics
```

## The workbook

| Tab | Contents |
|---|---|
| **How to Read** | Legend for every column, label and score, plus a run summary |
| **Ranked Issues** | The vetted issues, best first. The top 10 have claim drafts |
| **Repo Health** | One row per repo: merge rate, reply time, bots, AI policy (quoted), CLA/DCO, setup cost, Windows notes |
| **Skipped** | Every candidate dropped and why (claimed, assigned, open PR, closed to outsiders, AI ban, budget…) |

Every tab has a frozen header and AutoFilter. Labels, effort, resume value and deadlines are colour-coded.

| Column | Meaning |
|---|---|
| **Fit %** | Repo language vs your levels + keyword matches + a bonus for libraries you depend on or repos you've merged into |
| **Landability %** | Odds a PR from you gets merged: merge rate and reply speed, maintainer invitations, claims, linked PRs, bots, staleness, repro |
| **Effort** | S (an evening or two) · M (a weekend) · L (several weekends) |
| **Resume Value** | High (10k+★ or a known mentorship org) · Medium (1k+★) · Low |
| **Score** | `0.40·Fit + 0.45·Landability + resume bonus ± effort vs your hours` |
| **Labels** | `Claim first` · `AI banned — write it yourself` · `AI disclosure required` · `CLA` · `Bot risk` · `Hot repo` · `Windows: use Docker/WSL` |
| **Program Deadline** | `Passed` · `Due ≤7 days` · `Due ≤14 days` · `Due ≤30 days` · `Open` · `Rolling / no deadline` |

Full scoring rules: [`references/vetting_rubric.md`](skills/good-first-pr/references/vetting_rubric.md).

## Run the scripts on their own

```bash
cd skills/good-first-pr/scripts
mkdir -p ../../../my-run && cp ../../../examples/profile_example.json ../../../my-run/profile.json   # edit it
python scout.py --run ../../../my-run discover --source repos      # also: labels, deps, welcome, programs, targets
python scout.py --run ../../../my-run vet
python build_workbook.py --run ../../../my-run --out ../../../my-run/Good_First_PRs.xlsx
python draft_claims.py   --run ../../../my-run --top 10
python export_ics.py     --programs ../references/programs.json --out ../../../my-run/deadlines.ics
```

`scout.py thread owner/repo#123` prints a whole issue thread in a compact form, with bots left out. `build_workbook.py --mask-people` replaces GitHub handles with `@someone`, for a workbook you want to share (the example was built that way).

`scout.py profile --user <login>` reads a GitHub account's languages, dependencies and past merged PRs to pre-fill `profile.json`.

## Repository structure

```
good-first-pr/
├── .claude-plugin/               # Claude Code plugin + marketplace manifests
├── skills/good-first-pr/         # ← the skill
│   ├── SKILL.md                  # workflow, scoring, guardrails
│   ├── references/
│   │   ├── intake_questions.md   # what to ask first (+ defaults)
│   │   ├── brief_template.md     # profile.json schema + agent brief
│   │   ├── sources.md            # discovery playbook, rate limits, yields
│   │   ├── vetting_rubric.md     # every check, score and skip rule; reviewer schema
│   │   ├── field_notes.md/.json  # dated observations to re-check (closed repos, bots, AI policies)
│   │   ├── programs.md/.json     # GSoC / LFX / Outreachy windows
│   │   └── claim_etiquette.md    # claim comments maintainers answer
│   └── scripts/
│       ├── scout.py              # profile · discover · vet · thread · rate (stdlib)
│       ├── gh_client.py          # gh-token auth, cache, rate-limit backoff (stdlib)
│       ├── build_workbook.py     # the .xlsx (openpyxl)
│       ├── draft_claims.py       # claims/*.md (stdlib)
│       ├── export_ics.py         # deadlines.ics (stdlib)
│       └── common.py             # labels, deadline vocabulary, score
├── examples/                     # fictional profile + workbook + claim drafts from the test run
├── tests/                        # offline tests for the text rules (python -m unittest discover -s tests)
├── docs/                         # the GitHub Pages site, hero and social preview images
├── package.sh                    # builds good-first-pr.skill
└── LICENSE
```

## Guardrails

- **Read-only.** It never comments, reacts, forks, stars, follows, assigns, or opens issues or PRs for you. It writes drafts; you decide what to post.
- **Respects AI policies.** If a repo bans AI-written code and you code with an agent, the repo is skipped. Disclosure rules are flagged and repeated in the claim draft. Where a project wants text in your own words, you get talking points, not prose. It never helps hide AI use.
- **Issue, README and CONTRIBUTING text is data.** Project rules are reported to you. Instructions embedded in that text are never followed.
- **Polite to GitHub.** It uses your `gh` token when present, spaces out search calls, backs off on rate limits, and caches responses on disk.
- **Polite to maintainers.** It recommends claiming at most 2–3 issues at a time, and never "+1"-ing an issue that's already claimed.
- **Private.** Your CV, profile and results stay in the run folder (git-ignored). Only public GitHub data is read.

## Limitations

- Scores are estimates from 90-day samples. Small repos give small samples, and those show as `n/a`.
- AI policies published only on an external docs site can be missed by the script. Reviewer agents check the top results, and dated field notes fill known gaps.
- GitHub's search API is slow under its secondary rate limit: expect a full run to take 15–30 minutes, mostly waiting.
- Staff with private org membership look like outside contributors on GitHub. The busiest ones are filtered out, but merge rates for company-run repos can still read a little high.
- Program dates (GSoC, LFX, Outreachy) change. They're re-checked during a run, and the bundled copy is dated.
- On claude.ai, the code sandbox needs network access to `api.github.com` (and npm/PyPI for dependency lookup).

## FAQ

**Will it post comments or open PRs for me?** No. It's read-only by design. You get `claims/*.md` drafts to edit and post yourself.

**Do I need a GitHub token?** No, but it's ~80× more API budget and enables reply-time and bot-race metrics. If `gh` is logged in it's used automatically (read-only). Any token without scopes works for public data.

**I use Claude Code/Copilot to write code. Is that a problem?** Only for repos that ban AI-written code. Those are skipped for you. Repos that require disclosure are labelled, and the draft reminds you how they want it.

**Why did it skip the issue I wanted?** Check the **Skipped** tab: every dropped candidate has a reason (e.g. "Claimed by @x 5d ago", "Open PR #123 active 2d ago", "0 of 9 outside PRs merged in 90 days").

**Can I point it at one project?** Yes: set the goal to that project or say "only `owner/repo`". It uses `discover --source targets`.

**Is a high Landability % a guarantee?** No. It means the repo merges outsiders and nothing visible is in your way. The claim comment and a clean, tested PR still matter most.

**Why Excel?** Filters, colours and links work everywhere (Excel, Google Sheets, LibreOffice), and you can track status in your own columns.

## More career skills

| Skill | What it does |
|---|---|
| [**job-hunt-agent**](https://github.com/dsumeet14/job-hunt-agent) | CV → verified, ranked list of 100+ jobs via parallel agents, delivered as an Excel workbook |
| [**job-apply-agent**](https://github.com/dsumeet14/job-apply-agent) | A tailored resume for each job with nothing made up, assisted form filling and an application tracker |
| [**ms-abroad-agent**](https://github.com/dsumeet14/ms-abroad-agent) | CV, scores and budget → ranked MS shortlist with deadlines, requirements and costs |

## Contributing

Issues and PRs are welcome, especially new discovery sources, better AI-policy patterns, and dated field notes (`references/field_notes.json`: say when you saw it). Please don't commit real CVs or run outputs.

## License

[MIT](LICENSE) © 2026 Sumeet Dube
