# Claim draft: @graphile/simplify-inflection not using _schemaPrefix

https://github.com/graphile/crystal/issues/2410 · `graphile/crystal` · rank #3 · score 75.7 (Fit 88%, Landability 70%, Effort M, Resume value High)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: none

## Before you post

- [ ] Re-read the thread: checked on 2026-12-15 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Base branch: `main`.
- [ ] Setup: Node/yarn, needs Postgres, roughly 1.0 GB on disk (Medium cost).

## Draft comment

```markdown
Hi! I'd like to work on this.

My understanding: The simplify-inflection plugin ignores `_schemaPrefix`, so relation names lose the prefix that other names keep (`kids` instead of `fooKids`).

Plan:
1. Apply `_schemaPrefix` in `singleRelation`, `singleRelationBackwards` and `_manyRelation` in simplify-inflection.
2. Add a schema-prefix case to the plugin's tests, based on the example in this issue.
3. Add a changeset with a major bump for the plugin, as you described in August.

Is `fooKids` / `fooEmployer`, as in the report, the naming you'd want?
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Reproduce with the plugin linked in the issue against a two-schema test database
2. In `graphile-build/graphile-simplify-inflection/src/index.ts`, apply `_schemaPrefix` in `singleRelation`, `singleRelationBackwards` and `_manyRelation`
3. Add a schema-prefix case to the plugin's test fixtures and update the snapshots
4. Add a changeset with a major bump: the maintainer said this is a breaking change for the plugin

## Why this issue

- **Why it's landable:** The maintainer wrote that they'd be happy for someone to take it on; labelled help-wanted and good-first-bug
- **Watch out for:** No activity for 476d
- **First step:** Say you'll do it as a major version of the plugin, as the maintainer asked, and confirm the expected names

- **Reviewer check:** Read the whole thread and searched the repo's PRs on 2026-12-15: no claim, no PR; the plugin still never mentions `_schemaPrefix` on main.
