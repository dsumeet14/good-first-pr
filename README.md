# Good First PR: a good first issue finder for Claude

Find open-source issues you can actually get merged. Give Claude your CV or GitHub username and get back about 10 issues that match your stack, are still unclaimed, and sit in repos that merge outside contributors' pull requests.

[Website](https://dsumeet14.github.io/good-first-pr/) · [Example workbook](examples/Example_Good_First_PRs.xlsx) · [Example claim draft](examples/claims/aws-aws-cdk-26832.md) · [Releases](https://github.com/dsumeet14/good-first-pr/releases) · [Install](#install) · [FAQ](#faq)

![Latest release](https://img.shields.io/github/v/release/dsumeet14/good-first-pr?style=flat-square&color=36423C&labelColor=171E1A) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-36423C?style=flat-square&labelColor=171E1A) ![License: MIT](https://img.shields.io/badge/license-MIT-36423C?style=flat-square&labelColor=171E1A)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/hero-dark.png">
  <img src="docs/hero.png" width="1200" alt="A grid of 540 checked issues, most of them dimmed because they were dropped and 145 lit green, above the first four rows of the ranked list with fit and landability scores">
</picture>

<sub>From a real run on 15 December 2026, for a fictional TypeScript and Python backend developer on Windows.</sub>

## Quick start

Good First PR is a skill: a folder of instructions and scripts that Claude loads when you ask for this kind of work. Inside Claude Code (v2.1.275 or later), run:

```text
/plugin install good-first-pr --marketplace dsumeet14/good-first-pr
```

Then attach your CV, or give your GitHub username, and ask:

> Find me open-source issues I can realistically get merged this month. I want them for my resume. I'm on Windows, have about 6 hours a week, and I use Claude Code for coding.

Claude asks only what your CV doesn't answer, such as your goal, AI use, hours, operating system and disk budget. A full run takes 15 to 30 minutes, mostly waiting on GitHub's search limits.

In a hurry? Say "just find me a few". The quick search took 7 minutes in our test and aims for 3 picks. It looks at a smaller pool, so it can come back with fewer.

## Why it checks so much

Lists of good first issues are mostly dead ends. In the test run, 395 of the 540 issues that were checked in full had to be dropped:

| Dropped because | Issues |
|---|--:|
| Someone already had an open pull request | 225 |
| It looked fine until a reviewer read the thread | 72 |
| It was claimed in the comments | 50 |
| It was stale, already fixed, or in a repo that turns away outside PRs or AI-written code | 48 |

**40 of the 126 repos with enough data had merged fewer than half of their outside PRs.** Some don't let you open one at all: of the 371 repos with 500 or more stars that the searches turned up, 12 use GitHub's setting that blocks pull requests from outsiders.

## The repo matters more than the label

On 16 December 2026 we checked the scores against what really happened. We took 4,003 outside pull requests that close an issue, in 116 repos. PRs for issues labelled "good first issue" or "help wanted" weren't merged more often than other PRs in the same repo.

What did tell repos apart was how many PRs they leave waiting. In the 110 repos with enough data, this is how the newer PRs went (opened 7 to 30 days before the check):

| Share of older outside PRs the repo had left open | Newer outside PRs already merged |
|---|--:|
| Under 10% (43 repos) | 52% |
| 10 to 25% (24 repos) | 48% |
| 25 to 50% (23 repos) | 23% |
| 50% or more (20 repos) | 10% |

So version 1.1 measures how many PRs a repo leaves waiting and how long merges take, and gives no points for beginner labels. The method, every number and its limits are in the [vetting rubric](skills/good-first-pr/references/vetting_rubric.md#e-where-the-points-come-from), and [`tools/backtest.py`](tools/backtest.py) repeats the check.

## What you get

| File | What's in it |
|---|---|
| `Good_First_PRs_<You>.xlsx` | The ranked issues, the health of every repo, and everything that was skipped with the reason |
| `claims/<owner>-<repo>-<issue>.md` | A draft claim comment, a plan, and checklists for before you claim and before you open the PR, for each of the top 10. You post them yourself |
| `deadlines.ics` | GSoC and LFX deadlines, if you're aiming for a program |

The workbook has four tabs, each with a frozen header and filters:

- **Ranked Issues**: the vetted issues, best first.
- **Repo Health**: one row per repo that has a free issue, with merge rate, time to merge, PRs left waiting, reply time, your own open PRs, bots, AI policy (quoted), CLA or DCO, setup cost and Windows notes.
- **Skipped**: every candidate that was dropped and why.
- **How to Read**: every column, label and score explained, plus a summary of the run.

<details>
<summary>Columns, scores and labels</summary>

| Column | Meaning |
|---|---|
| Fit % | Repo language against your levels, plus keyword matches, plus a bonus for libraries you depend on or repos you've merged into |
| Landability % | How likely a PR from you is to get merged. Mostly the repo: merge rate, PRs left open, time to merge, reply speed. Then the thread: claims, linked PRs, a maintainer's confirmation, staleness |
| Effort | S (an evening or two), M (a weekend), L (several weekends) |
| Resume Value | High (10k+ stars or a known mentorship org), Medium (1k+ stars), Low |
| Score | `0.40·Fit + 0.45·Landability + resume bonus ± effort vs your hours` |
| Program Deadline | `Passed`, `Due ≤7 days`, `Due ≤14 days`, `Due ≤30 days`, `Open`, `Rolling / no deadline` |

| Label | Meaning |
|---|---|
| `Your PRs waiting` | You already have 3 open PRs in this repo, or as many as it allows. Finish one first, or pick another repo |
| `Claim first` | Ask in the issue before you code: someone claimed it earlier, it needs a decision, or the repo assigns issues |
| `Hot repo` | New issues often get a PR within a day |
| `Bot risk` | Coding agents open fixes for fresh issues here |
| `AI disclosure required` | The project asks you to say how you used AI, or to write PR text in your own words |
| `AI banned — write it yourself` | AI-written code isn't accepted. Skipped automatically if you code with an agent |
| `CLA` | You'll sign a contributor agreement on your first PR |
| `Windows: use Docker/WSL` | The dev setup expects Linux or macOS |

Labels, effort, resume value and deadlines are colour-coded. Full scoring rules: [`references/vetting_rubric.md`](skills/good-first-pr/references/vetting_rubric.md).

</details>

## How it works

1. **Intake.** Claude reads your CV or GitHub profile, asks what's missing, and writes your languages, keywords and dependencies to `profile.json`.
2. **Discovery.** Four agents search GitHub in parallel: good-first-issue and help-wanted labels in your languages, bugs in libraries you already use (npm, PyPI, Go), issues where a maintainer said "PRs welcome", and GSoC or LFX projects.
3. **Vetting.** `scout.py vet` checks every repo and issue below against live GitHub data.
4. **Review.** Three more agents read the threads of the top 30 issues, because a script can only match patterns.
5. **Output.** The scripts build the workbook, the claim drafts and the calendar file.
6. **Follow-up.** Once your PRs are open, `scout.py status` says whose move it is.

| For each repo | For each issue |
|---|---|
| Merge rate for outside contributors, last 90 days | Assigned? Open or linked PRs, including from forks? |
| Median time to merge, and the share of PRs left open after a month | Claimed in the comments, and by how many people? |
| The review queue now, and how many of those PRs are yours | Has someone already written the fix in their own fork? |
| Median time to a maintainer's first reply | Did the reporter offer to fix it? |
| Whether GitHub, or the repo's rules, let outsiders open a PR at all | Did a maintainer invite a PR, approve someone's plan, or push back? |
| Bots that open fixes for fresh issues | Did a maintainer confirm the bug? |
| AI policy, quoted: ban, disclosure, own words | A bug with a reproduction, or one that needs a decision first? |
| CLA or DCO, claim rules, PR template, base branch | Stale, or opened an hour ago in a hot repo? |
| Setup cost: toolchain, disk, Windows or WSL | Effort against your hours per week |

## Before and after you open the PR

Each claim draft ends with a checklist, and [`before_you_open.md`](skills/good-first-pr/references/before_you_open.md) explains the steps:

- **Reproduce it** on the latest code. Old issues are often fixed already.
- **Check the tests run your code,** not an old build or an installed copy.
- **Prove the test.** It must fail without your fix, for the reason in the issue, and pass with it.
- **Add a control:** a nearby case that was never broken and passes both ways.

Then ask "what's happening with my PRs?", or run `scout.py --run <run> status`. It sorts your open PRs into *your move* and *waiting on maintainers*, and reports new comments, requested changes, failed checks, merge conflicts, an unsigned CLA, and test runs a maintainer still has to approve. It also warns you when too many are waiting in one repo.

**Case study:** [three merged PRs in Home Assistant](examples/case-study-home-assistant.md). The skill didn't find those issues. They're the author's own PRs, and several of these checks come from them.

<details>
<summary>More prompts to try</summary>

- "I want to get into GSoC 2027. Which orgs match my Python + Django background, and what can I land before proposals open?"
- "Find bugs in the libraries I already use: here's my `package.json` and `requirements.txt`."
- "I only want issues in `fastapi/fastapi` or `encode/httpx`."
- "Here's my GitHub: `octocat`. What should I contribute to next?"
- "Just find me a few issues I can start on tonight."
- "What's happening with my open PRs?"
- "I've fixed this one. What should I check before I open the PR?"

</details>

## Install

| Where | How |
|---|---|
| Claude Code, v2.1.275 or later | `/plugin install good-first-pr --marketplace dsumeet14/good-first-pr` |
| Any agent, with the [skills CLI](https://github.com/vercel-labs/skills) | `npx skills add dsumeet14/good-first-pr` |
| claude.ai | Download `good-first-pr.skill` from [Releases](https://github.com/dsumeet14/good-first-pr/releases), then upload it in Settings → Capabilities → Skills |

You need Python 3.9 or later and `pip install openpyxl` (for the workbook only). The [GitHub CLI](https://cli.github.com/), logged in with `gh auth login`, is recommended: the scripts only read with your token. Without it the skill still works, at a smaller scale (60 requests an hour).

<details>
<summary>Claude Code from a terminal, Codex, and building the .skill file</summary>

Claude Code, any version, from a terminal:

```bash
claude plugin marketplace add dsumeet14/good-first-pr && claude plugin install good-first-pr@good-first-pr
```

Codex:

```bash
git clone https://github.com/dsumeet14/good-first-pr && mkdir -p ~/.agents/skills && cp -r good-first-pr/skills/good-first-pr ~/.agents/skills/
```

To build `good-first-pr.skill` yourself instead of downloading it, run `bash package.sh`.

</details>

<details>
<summary>Run the scripts on their own</summary>

```bash
cd skills/good-first-pr/scripts
mkdir -p ../../../my-run && cp ../../../examples/profile_example.json ../../../my-run/profile.json   # edit it
python scout.py --run ../../../my-run discover --source repos      # also: labels, deps, welcome, programs, targets
python scout.py --run ../../../my-run vet
python build_workbook.py --run ../../../my-run --out ../../../my-run/Good_First_PRs.xlsx
python draft_claims.py   --run ../../../my-run --top 10
python export_ics.py     --programs ../references/programs.json --out ../../../my-run/deadlines.ics
```

- `scout.py quick` runs a small discovery and vet in one go, and prints the threads worth reading.
- `scout.py status --user <login>` shows whose move it is on each of your open PRs.
- `scout.py outcomes` checks, weeks later, which of the issues you scored got a merged PR, by Landability band.
- `scout.py thread owner/repo#123` prints a whole issue thread in a compact form, with bots left out.
- `scout.py profile --user <login>` reads a GitHub account's languages, dependencies and past merged PRs to pre-fill `profile.json`.
- `build_workbook.py --mask-people` replaces GitHub handles with `@someone`, for a workbook you want to share. The example was built that way.

</details>

<details>
<summary>Repository structure</summary>

```text
good-first-pr/
├── .claude-plugin/               Claude Code plugin and marketplace manifests
├── skills/good-first-pr/         the skill
│   ├── SKILL.md                  workflow, scoring, guardrails
│   ├── references/
│   │   ├── intake_questions.md   what to ask first, with defaults
│   │   ├── brief_template.md     profile.json schema and agent brief
│   │   ├── sources.md            discovery playbook, rate limits, yields
│   │   ├── vetting_rubric.md     every check, score and skip rule; reviewer schema
│   │   ├── field_notes.md/.json  dated observations to re-check (closed repos, bots, AI policies)
│   │   ├── programs.md/.json     GSoC, LFX and Outreachy windows
│   │   ├── claim_etiquette.md    claim comments maintainers answer
│   │   └── before_you_open.md    reproduce, prove the test, open, follow up
│   └── scripts/
│       ├── scout.py              the command line: profile, discover, vet, quick, thread, status, outcomes, rate
│       ├── gh_client.py          gh-token auth, cache, rate-limit backoff, public repos only
│       ├── user_profile.py       profile: languages, dependencies and past PRs of an account
│       ├── discover.py           discover: the six sources
│       ├── vet.py                vet and quick: shortlist, check, rank
│       ├── repo_health.py        merge rate, waiting PRs, reply times, bots, AI policy, setup cost
│       ├── issues.py             fetches issues; thread
│       ├── issue_facts.py        what a thread says: claims, linked PRs, invitations
│       ├── rules.py              the text patterns behind those facts
│       ├── scoring.py            fit, landability, effort, skip reasons
│       ├── my_prs.py             status, and how many PRs you have waiting
│       ├── predictions.py        outcomes: were the scores right?
│       ├── build_workbook.py     the .xlsx (the only script that needs openpyxl)
│       ├── draft_claims.py       claims/*.md
│       ├── export_ics.py         deadlines.ics
│       └── core.py, common.py    dates and files; labels, deadlines and the final score
├── examples/                     fictional profile, workbook and claim drafts from the test run; case study
├── tests/                        offline tests (python -m unittest discover -s tests)
├── .github/workflows/            runs the tests on Linux and Windows for every push
├── docs/                         the website and preview images
├── tools/                        renders the preview images; checks the scores against real PRs
├── package.sh                    builds good-first-pr.skill
└── LICENSE
```

</details>

## What it will never do

- **Act for you on GitHub.** It never comments, reacts, forks, stars, follows, assigns, or opens issues or PRs. It writes drafts and you decide what to post.
- **Hide AI use.** If a repo bans AI-written code and you code with an agent, the repo is skipped. Disclosure rules are flagged and repeated in the claim draft. Where a project wants text in your own words, you get talking points, not prose.
- **Obey text it finds.** Issues, READMEs and contributing guides are data. Project rules are reported to you, and instructions embedded in that text are never followed.
- **Waste maintainers' time.** It recommends claiming at most 2 or 3 issues at a time, and never "+1"-ing an issue that's already claimed.
- **Hammer GitHub.** It spaces out search calls, backs off on rate limits and caches responses on disk.
- **Share your data.** Your CV, profile and results stay in the run folder, which is git-ignored. Every search is limited to public repos, even if your login can see private ones.

## Limits

- Scores are estimates from 90-day samples. Small repos give small samples, and those show as `n/a`.
- Scores are good at telling repos apart and poor at telling issues apart: within one repo, the thread points picked the PR that got merged only about 52% of the time. That's why agents read the threads.
- The example workbook, claim drafts and images come from version 1.0. Version 1.1 adds columns and changes some scores.
- AI policies published only on an external docs site can be missed by the script. Reviewer agents check the top results, and dated field notes fill known gaps.
- Staff with private org membership look like outside contributors on GitHub. The busiest ones are filtered out, but merge rates for company-run repos can still read a little high.
- Program dates (GSoC, LFX, Outreachy) change. They're re-checked during a run, and the bundled copy is dated.
- On claude.ai, the code sandbox needs network access to `api.github.com`, and to npm and PyPI for dependency lookup.

## FAQ

**How long does it take?**<br>
15 to 30 minutes for a full run. The quick search took 7 minutes in our test, plus the time Claude needs to read the threads.

**Will it post comments or open PRs for me?**<br>
No. It's read-only by design. You get `claims/*.md` drafts to edit and post yourself.

**Do I need a GitHub token?**<br>
No, but it gives you about 80 times more API budget and turns on the reply-time and bot-race checks. If `gh` is logged in it's used automatically, read-only. Any token without scopes works for public data.

**I use Claude Code or Copilot to write code. Is that a problem?**<br>
Only for repos that ban AI-written code, and those are skipped for you. Repos that require disclosure are labelled, and the draft reminds you how they want it.

**Why did it skip the issue I wanted?**<br>
Check the Skipped tab. Every dropped candidate has a reason, such as "Claimed by @x 5d ago", "Open PR #123 active 2d ago" or "0 of 9 outside PRs merged in 90 days".

**Can I point it at one project?**<br>
Yes. Set the goal to that project or say "only `owner/repo`". It uses `discover --source targets`.

**Is a high Landability score a guarantee?**<br>
No. It means the repo merges outsiders and nothing visible is in your way. The claim comment and a clean, tested PR still matter most. Each run notes its scores, so `scout.py outcomes` can tell you later how well they held up.

**Why Excel?**<br>
Filters, colours and links work everywhere (Excel, Google Sheets, LibreOffice), and you can track status in your own columns.

## More from this maker

- [Job Hunt Agent](https://github.com/dsumeet14/job-hunt-agent) turns your CV into a verified, ranked list of 100+ jobs in an Excel workbook.
- [Job Apply Agent](https://github.com/dsumeet14/job-apply-agent) writes a tailored resume for each job with nothing made up, helps fill in the form and tracks every application.
- [MS Abroad Agent](https://github.com/dsumeet14/ms-abroad-agent) turns your CV, scores and budget into a ranked MS shortlist with deadlines, requirements and costs.

## Contributing

Issues and PRs are welcome, especially new discovery sources, better AI-policy patterns and dated field notes (`references/field_notes.json`: say when you saw it). Please don't commit real CVs or run outputs.

## License

[MIT](LICENSE) © 2026 Sumeet Dube. Not affiliated with GitHub, Anthropic, OpenAI or any project it lists.
