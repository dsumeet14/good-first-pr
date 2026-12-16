# Discovery playbook

What each `discover` source does, what it typically yields, and what goes wrong. The yields come from a real run on 2026-12-15 with a fictional TypeScript + Python backend profile on Windows. Your numbers will differ.

## Budgets and rate limits (read this first)
- **Search API:** 30 requests/minute with a token, 10 without. GitHub's *secondary* limit for search is stricter in practice: bursts of complex queries (`-linked:pr`, `in:comments`) get a 403 "secondary rate limit" and a ~60 s timeout. `gh_client.py` spaces search calls (3.5 s with a token, doubling after each secondary hit) and shares that spacing across processes through `<run>/.cache/.search_stamp`. **Run at most 4 discovery processes at once.** Expect each search-heavy source to take 3–8 minutes.
- **Core REST:** 5,000/hour with a token, 60 without. Repo info, labels, file contents and issue lists use this.
- **GraphQL:** token only (5,000 points/hour). Repo health and issue details use it; one repo costs ~5 points.
- **Disk cache:** `<run>/.cache/` (12 h). Re-runs and parallel agents reuse it. Delete the folder to force fresh data.
- **TLS on Windows:** some Python installs can't verify GitHub's newer certificate chain (Sectigo E46 root) from the Windows store. The client then falls back to `certifi`, or pip's vendored copy of it, and logs that it did so.

## Sources

### `labels`: issue search by label in the user's languages
`is:issue is:open no:assignee -linked:pr archived:false language:<L> label:"good first issue","help wanted" updated:>=<60d>` (one query per language; comma-separated labels mean OR)
- Yield: lots of results (730 in a run on 15 December 2026), **mostly tiny repos**: tutorial projects, bounty farms, personal repos. The star floor in `vet` removes most of them.
- Use it for breadth. Don't trust its ranking.
- Pitfall: `language:` is the repo's main language, so docs issues in a TypeScript repo show up as TypeScript.

### `repos`: repo-first search, then labelled issues per repo
First the user's frameworks as GitHub topics (`topic:fastapi stars:>=<floor> good-first-issues:>=1 pushed:>=<30d>`; set `topics` in `profile.json` or the first 8 keywords are used), then per language: `good-first-issues:>=3` by stars, a 500–8,000★ band by recent activity, and `help-wanted-issues:>=3`. Then it lists the repo's labels, picks the beginner/help-wanted ones (`good first issue`, `help wanted`, `contributions welcome`, `up-for-grabs`, `easy`…) plus the `bug` label, and lists those issues through the core API. Beginner labels are picked over within hours in popular repos, so confirmed bugs are often the better find for anyone past their first PR.
- Yield: fewer, much better candidates from active, popular repos (371 candidates from 60 repos in the same run). Topic searches give the best fit.
- Pitfall: famous repos (next.js, node) show up here, and their beginner issues are raced. The vetting step catches this (`Hot repo`).

### `deps`: libraries the user already depends on
Resolves `profile.dependencies` to GitHub repos (npm registry `…/<pkg>/latest` → `repository.url`; PyPI JSON → `project_urls`; Go module paths; crates.io), then lists labelled issues. If a repo has no beginner labels it falls back to its `bug` label.
- Yield: in the same run all 16 dependencies resolved (e.g. `@prisma/client` → `prisma/orm`, `uvicorn` → `Kludex/uvicorn`), giving 46 candidates. Several big libraries (FastAPI, Pydantic, NestJS) had no open labelled issues: FastAPI uses Discussions for most reports.
- Best resume story: "fixed a bug in a library I use in production".
- Pitfall: monorepo packages resolve to the monorepo, and some packages point at a docs site instead of GitHub (left unresolved).

### `welcome`: issues where someone wrote "PRs welcome"
`"PRs welcome" OR "PR welcome" OR … in:comments is:issue is:open no:assignee -linked:pr language:<L> updated:>=<120d>`: two grouped queries per language (GitHub allows five `OR`s per query). One query per phrase hits the secondary limit within minutes.
- The phrase can come from anyone. `vet` checks it was an OWNER/MEMBER/COLLABORATOR before counting it as an invitation.
- Yield: small but high quality when the maintainer said it. They are good issues to start from, but the repo's record still matters more than the invitation.

### `programs`: GSoC and LFX organisations
- GSoC: `https://summerofcode.withgoogle.com/api/program/<year>/organizations/` (public JSON, no auth). It has `source_code` (GitHub URL) and `tech_tags`. The current year's list appears around late February; until then the previous year's orgs are the best proxy.
- LFX (CNCF): GitHub links in `cncf/mentoring/programs/lfx-mentorship/<year>/<term>/README.md` (upstream issue URLs per project).
- Orgs are ranked by how many of the user's languages and frameworks their tags list (frameworks count double), then searched with `org:<owner> label:"good first issue"`.
- Pitfall: many GSoC orgs list "python" and "javascript", so language-only matches are weak. Prefer framework/domain matches.
- Outreachy has no machine-readable project list before a round opens. Check https://www.outreachy.org/apply/project-selection/ by hand during a round.

### `targets`: repos the user named
Lists labelled issues, or the 40 newest open issues if a repo has no beginner labels.

### Manual finds
An agent can add issues it found another way (browsing a project's board, a Discord announcement the user pasted) as `<run>/discover_manual_<agent>.json`: `{"candidates":[{"repo":"o/r","number":1,"title":"…","url":"…","found_via":["…"]}]}`. They get vetted like everything else.

## What *not* to use
- Aggregator sites of "good first issues" (goodfirstissue.dev, up-for-grabs.net, etc.) are fine for inspiration, but they are snapshots that go stale and don't check claims. Feed them in as manual finds so they get vetted.
- Scraping GitHub HTML. Use the API.
- Unauthenticated runs with more than ~4 repos. The 60/hour limit runs out mid-vet.
