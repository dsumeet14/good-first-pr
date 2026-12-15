# Mentorship programs: GSoC, LFX, Outreachy

Use this when the goal is a program, or when a ranked issue's org takes part in one. Dates move every year, so **re-check the source pages during the run** and write the result to `<run>/programs.json` (same format as `programs.json` in this folder, which was checked on 2026-12-15). `build_workbook.py` and `export_ics.py` read the run copy first.

## Deadline labels (shared with the sibling career skills)
| Label | Meaning | Fill |
|---|---|---|
| `Passed` | deadline is in the past | grey |
| `Due ≤7 days` | | red |
| `Due ≤14 days` | | orange |
| `Due ≤30 days` | | yellow |
| `Open` | more than 30 days left (the window may not have opened yet; see `opens`) | green |
| `Rolling / no deadline` | no program deadline applies (most issues) | blue |

## Google Summer of Code (GSoC)
- **Where:** https://developers.google.com/open-source/gsoc/timeline, the milestones API `https://summerofcode.withgoogle.com/api/program/<year>/` (`discover --source programs` reads it and updates `<run>/programs.json`), and the public org API `https://summerofcode.withgoogle.com/api/program/<year>/organizations/`.
- **Shape of the year:** org applications in Jan–Feb → accepted orgs announced late Feb / mid-March → contributor proposals for about two weeks in mid/late March → coding May–Aug.
- **2027 (official, read 2026-12-15):** org applications 18 Jan – 2 Feb; accepted orgs announced 18 Feb; **contributor proposals 15–30 March, 18:00 UTC**; accepted projects announced 29 April; coding starts 24 May. (The page's "30 March – 20 April" range is when orgs rank proposals, not when you apply.)
- **What helps:** a merged PR in the org before the proposal window opens. That's why the skill ranks org issues higher for `goal: program:gsoc`. Read each org's `contributor_guidance_url` and ideas list (both in the org API).
- **AI:** many orgs now publish AI-use rules for proposals (`ai_policy_url` in the API, often null). Follow them.

## LFX Mentorship (Linux Foundation; CNCF is the biggest participant)
- **Where:** https://github.com/cncf/mentoring/tree/main/programs/lfx-mentorship (one README per term, with a timeline and projects) and the LFX portal for applying.
- **Terms:** Mar–May, Jun–Aug, Sep–Nov. Mentee applications are open for about two weeks, roughly a month before each term.
- **2027 Term 1 (as checked 2026-12-15):** mentee applications 3–16 Feb 2027 (23:59 UTC). The term page status was "Planning". The project list appears after proposals close on 27 Jan 2027.
- **What helps:** a small PR to the project you'll apply for, and reading the upstream issue linked in the term README.

## Outreachy
- **Where:** https://www.outreachy.org/docs/applicant/ and the announce mailing list.
- **Shape:** two cohorts (May and December). Initial applications open about 4 months before each cohort, and include eligibility essays. Contributions happen during the contribution period, on the projects listed then.
- **May 2027 cohort (as checked 2026-12-15):** not announced. In 2026 the May-cohort initial applications ran in early February. Leave `deadline: null` until announced (it's then skipped in the `.ics` file).

## How to re-check during a run (agent D)
1. GSoC dates refresh automatically. For LFX and Outreachy, open each source page (browser or `gh api` for GitHub-hosted pages) and read the dates.
2. Update `deadline`, `opens`, `confidence` and `checked` in `<run>/programs.json`.
3. If a date isn't published, set `deadline: null` and explain in `confidence`. Never guess a date.
