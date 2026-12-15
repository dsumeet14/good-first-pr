# Vetting rubric

What `scout.py vet` measures, how scores are computed, when an issue is skipped, and what reviewer agents check by hand. All data comes from public GitHub, read on the run date.

## A. Repo health (one row per repo on the **Repo Health** tab)

| Check | How | Notes |
|---|---|---|
| **Outside-contributor merge rate** | GraphQL search of PRs created 90→60, 60→30 and 30→7 days ago (50 per window, spread across the quarter). Outside = `authorAssociation` not OWNER/MEMBER/COLLABORATOR and not a bot. Rate = merged / (merged + closed unmerged), shown when ≥3 are decided | PRs from the last 7 days are excluded because they haven't had time to be decided. Private org members can show as CONTRIBUTOR, which slightly overstates outsiders |
| **Accepts outside PRs?** | `No` if CONTRIBUTING/README says so (ignored when ≥5 outside PRs were merged at ≥30%), or ≥6 decided outside PRs and 0 merged, or a field note says closed and live data shows fewer than 2 merges. `Gated` if automation closes outside PRs that break a rule (see below). `Vouch needed` if the docs mention a vouch or invite. `Rarely` if under 20% of ≥8 decided outside PRs were merged (Landability capped at 35). `Yes` if ≥2 outside PRs were merged. Otherwise `Unclear` | Live merges override an old field note, and the workbook says so |
| **PR gate** | ≥2 outside PRs closed with an automated message ("closed because you are not assigned to the linked issue"). Kinds: `assign`, `issue` (needs an approved/labelled issue), `template`, `other` | Gated closures are left out of the merge rate. Stale-bot closures are not a gate: they count as closed unmerged. If the message names a label the issue must carry, issues without it are skipped |
| **Merged elsewhere** | Closed PRs whose last comments say they landed via Gerrit, a maintainer's commit, etc. | Counted as merged |
| **Median first maintainer reply** | For outside PRs and issues older than 7 days: time to the first insider comment or review (not by the author or a bot), or the merge time. **Unanswered items count as still waiting** | "Mostly no reply" when more than half were never answered. Bots running under normal accounts (`*-bot`, `*-automation`) and comments that say they were auto-generated don't count as a reply. `n/a` below 5 data points or without a token |
| **Replied within 7 days** | Share of outside items older than 7 days that got an insider reply within 7 days | |
| **New issues with a PR within 24h** | Issues opened by outsiders 60→3 days ago: share with a same-repo PR by *someone other than the reporter* within 24h of opening. The workbook records whether those PRs came from insiders, outsiders or bots | ≥20% → `Hot repo` |
| **Coding-agent PRs** | PRs opened by coding agents (Copilot, Devin, Jules, Sweep, Claude, Codex, `*-agent`…). Release, translation and dependency bots are ignored: they don't compete for issues | ≥3 in the sample, or ≥2 bot PRs on fresh issues, or a field note → `Bot risk` |
| **AI policy** | Sentences containing an AI term (minus the repo's own name) in CONTRIBUTING, the PR template, AI-policy files (`AI_POLICY.md`…) and the README, classified as `Ban` / `Own words` / `Disclosure required` / `Strict on low-effort AI` / `AI-friendly` (ships AGENTS.md, CLAUDE.md, copilot-instructions…) / `None found` | Evidence is quoted. "AI-assisted is fine, AI-generated isn't" counts as strict, not as a ban. Policies on external docs sites are missed, so reviewers check. A dated field note fills a gap but is marked "re-check" |
| **CLA / DCO** | CONTRIBUTING mentions it, a CLA bot commented on sampled PRs, `.github/dco.yml` exists, or a workflow is named `dco` | |
| **Claim / assignment rule** | CONTRIBUTING phrases like "ask to be assigned", "comment on the issue first", "issues must be triaged" | Adds `Claim first` to every issue in the repo |
| **Setup cost** | Root files → toolchain (Node/pnpm monorepo, Python/uv, Rust, Go, JVM, C/C++, Docker Compose, devcontainer) and a rough disk estimate (clone × 1.6 + dependencies) | Low / Medium / High. Compared against `disk_budget_gb` |
| **Windows note** | Docs mention WSL, "Linux or macOS", "not supported on Windows"…, or a field note | Only flags when the user is on Windows |
| **PR template / base branch / CI workflows** | Template path and checkbox count, default branch, `.github/workflows` file names | Reminders for the claim draft |

## B. Issue checks

| Check | Effect |
|---|---|
| Closed, or not a code/docs task (announcement, meta, "looking for blogs") | Skip |
| **Assigned** within 120 days | Skip. Older: −15 and `Claim first` ("ask before starting") |
| **Open PR in the same repo** active within 60 days | Skip. Stale: −12 and `Claim first` ("ask if abandoned") |
| A **merged PR that closes it** | Skip ("fixed, issue still open") |
| **Claim comment** ("can I work on this", "/assign", "I'm working on it"…) | Maintainer claim within 90 days → skip. Outsider claim within 21 days → skip, unless maintainers said "no need to ask". 21–90 days → −12, `Claim first`. ≥3 different claimers → −10 "crowded" |
| **Reporter offered to fix** (checked template box or "I can submit a PR"), issue under 60 days old | −18, `Claim first` |
| **Maintainer invitation** ("PRs welcome", "happy to accept a PR"…) by an insider | +12, or +5 when it's over a year old. Posted by triage automation: +4 |
| Beginner/help-wanted label | +5 |
| **Maintainer pushback** ("won't fix", "by design", "this is out of scope", "we'll handle it internally", "I'm working on this") | Skip, unless a maintainer also invited a PR |
| Needs-decision labels/comments (needs design/discussion/RFC) | −20, `Claim first` |
| Title starts with RFC / Proposal / Discussion and no maintainer invited a PR | −12, `Claim first` |
| Needs-info / can't-reproduce labels | −10 |
| Triage labels (needs triage, unconfirmed) | −5, `Claim first` |
| Bug **without a reproduction** (no code block, no steps) | −8 (partial −3) |
| Age over 3 years / 2 years / 1 year | −20 / −12 / −5 ("check it still applies") |
| No human comment for over 2 years | Skip ("Dormant") |
| No activity for over 1 year / 180 days | −12 / −5 |
| Nobody from the project has commented or labelled it (and it's over 30 days old) | −5, `Claim first` |
| Hot repo: opened under 3 days ago / under 14 days ago / older | −15 / −8 / −3 |
| Bot risk | −10 |
| Repo merge rate | ±25 around 50%. Too few outside PRs to judge: −5 |
| Reply speed | ≤24h +8, ≤72h +4, ≤7d 0, ≤30d −8, slower −15, most never answered −15. Fewer than 40% of outside items answered within 7 days: −5 |
| Vouch needed | −15, `Claim first` |
| PRs auto-closed unless you're assigned or the issue is approved | −6, `Claim first` |

**Repo-level skips:** not accepting outside PRs; AI ban when `uses_ai` is true; avoid list; archived; setup over 2× the disk budget. Before vetting: under the star floor, or no push in 120 days.

**Landability** = 60 + the adjustments above, clamped to 5–95.
**Fit** = 10 + language (strong 45 / working 32 / basic 20 / other 5; docs issues at least 30) + 7 per keyword hit (max 35) + 18 if the user depends on the repo + 8 if they've merged there before. Capped at 97.
**Score** = 0.40·Fit + 0.45·Landability + resume bonus (High 10, Medium 5; ×1.5 when the goal is a resume) ± effort against hours per week (≤4 h: S +5 / L −10; ≤10 h: S +2 / L −5), +10 for a program org when the goal is a program, +15 for the target repo, −10 if over the disk budget.

**Shortlist (before vetting).** `vet` ranks repos and issues by a cheap first pass: language, keyword hits, dependency, stars, beginner label, "PRs welcome", and age. Issues 3–180 days old get a boost; issues over 1, 2 and 3 years old are pushed down. The top 100 repos × 4 issues get the full checks. Change that with `--max-repos` and `--per-repo`.

## C. Reviewer agents: what to check by hand

For each issue in your batch, read the **whole** thread (`gh issue view N --repo o/r --comments`) and any linked PR (`gh pr view`). Then answer:
1. **Still available?** No assignee, no open PR (search the repo's PRs for the issue number too: `gh pr list --repo o/r --search "N in:body"`), and no claim in the last ~3 weeks that a maintainer acknowledged.
2. **Is a fix wanted?** Has a maintainer confirmed the bug or agreed to the feature? If they want a design discussion first, mark `Claim first` and say what to ask.
3. **Doable for this person?** Language, size, setup, their hours. Set `effort` and adjust `fit_pct` if the script's keyword match was misleading.
4. **Repo rules.** If the AI policy, CLA or claim rule looks wrong or `None found`, open CONTRIBUTING / the docs site and correct it with a repo override.
5. **Summary + plan.** One plain-English sentence on what's broken or missing, plus 3–4 concrete plan steps (files, functions or commands if you found them).

Write `<run>/review_<agent>.json`, a JSON list:
```json
[
  {"key": "owner/repo#123",
   "summary": "Date parser returns UTC instead of local time when the input has no offset.",
   "plan_hint": ["Reproduce with the snippet in the issue on main", "Fix tz handling in src/parse.ts:parseDate", "Add tests for offset-less input", "Run pnpm test"],
   "checked": "Read 9 comments + PR search on 2026-12-15: no claim, no PR; maintainer confirmed the bug.",
   "fit_pct": 80, "landability_pct": 72, "effort": "S",
   "add_labels": ["Claim first"], "remove_labels": [],
   "risks_add": "Maintainer prefers a config flag over changing defaults.",
   "first_step": "Ask whether a flag or a default change is preferred"},
  {"key": "owner/repo#456", "skip_reason": "PR #789 from a fork already fixes this (not cross-linked)", "checked": "…"},
  {"repo": "owner/repo", "ai_policy": "Disclosure required", "ai_evidence": "Docs site: 'Please disclose any use of AI tools in your PR description.'", "claim_rule": "…"}
]
```
Only include the fields you're changing. Scores are recomputed from your values. Never post, react or assign anything.

## D. Hand-check before delivering (the orchestrator does this for the top 10)
- Open each of the top 10 issue links: open, unassigned, no PR in the sidebar's Development section, no fresh "I'm on it".
- Spot-check 2–3 Repo Health rows against the repo's recent closed PRs (is the merge rate plausible?).
- Make sure no top-10 issue is in a repo whose AI policy conflicts with `uses_ai`.
