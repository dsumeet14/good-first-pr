# Claim draft: Build tooling: assert devDependencies and TS project references align

https://github.com/graphile/crystal/issues/2987 · `graphile/crystal` · rank #1 · score 82.5 (Fit 89%, Landability 71%, Effort M, Resume value High)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: Claim first

## Before you post

- [ ] Re-read the thread: checked on 2026-12-16 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Base branch: `main`.
- [ ] Setup: Node/yarn, needs Postgres, roughly 1.0 GB on disk (Medium cost).

## Draft comment

```markdown
Hi @Abhijadhav03, are you still working on this? If not, I'd be glad to pick it up.

My understanding: Add a check that each package's workspace dependencies in package.json match the project references in its tsconfig, in both directions, and that lists all mismatches at once.

Plan: I'd add a script like benjies-depcheck.mjs that compares each package's workspace dependencies with its tsconfig references in both directions and reports all mismatches together, then run it in lint.yml.

Should peerDependencies count, and would you like the existing mismatches fixed in the same PR?
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Write a Node script in scripts/ modelled on benjies-depcheck.mjs: read each workspace package.json and its tsconfig files (some packages keep their references in tsconfig.build.json)
2. Compare workspace dependencies with references in both directions, collect every error, print them together and exit 1
3. Fix the mismatches on main, for example @graphile/simplify-inflection references four packages that are missing from its package.json, and pgl depends on tamedevil without a reference; then check that `yarn build` still works
4. Add the script to package.json and to .github/workflows/lint.yml

## Before you open the PR

- [ ] It is still missing on today's `main`, not on an old checkout.
- [ ] The tests run my code, not an older build or an installed copy (break the function on purpose: the tests must fail).
- [ ] There is a test for the new behaviour, and one showing that nothing changes when it isn't used.
- [ ] The checks CI runs pass here too: `ci`, `lint.yml`, `posttest.yml`.
- [ ] I read my whole diff and removed anything unrelated.
- [ ] I have room for another PR here: `scout.py status`.

## Why this issue

- **Why it's landable:** The lead maintainer opened it in March 2026 with clear rules for what should fail, and labelled it good-first-bug. A similar script (scripts/benjies-depcheck.mjs) already runs in lint.yml and can serve as the model.
- **Watch out for:** Main doesn't pass such a check yet: a quick comparison found about 40 mismatches in 13 packages, so they must be fixed or excluded in the same PR. The issue leaves open whether peerDependencies count. Someone asked to be assigned in April 2026; nobody replied and they have opened no PR.
- **First step:** Ask whether peerDependencies count and whether the existing mismatches should be fixed in the same PR.

- **Reviewer check:** 2026-12-16: read the thread (1 comment, an unanswered claim from 2026-04-05) and timeline; PR search by number, keywords and the claimer's name found nothing. Read benjies-depcheck.mjs and lint.yml, and compared every package.json on main with its tsconfig files: about 40 mismatches. Effort raised from S to M because those need sorting out too.
