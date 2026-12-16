# Claim draft: Worker can loose a connection to postgres upon updates

https://github.com/bitcart/bitcart/issues/666 · `bitcart/bitcart` · rank #3 · score 71.5 (Fit 89%, Landability 63%, Effort M, Resume value Medium)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: Claim first · CLA

## Before you post

- [ ] Re-read the thread: checked on 2026-12-16 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Contributing guide says (for features and large changes): "If you are contributing significant changes, please discuss with the assignee of the issue first before starting to work on the issue."
- [ ] Sign the CLA when the bot asks on your first PR.
- [ ] Base branch: `master`.
- [ ] Setup: Python (uv), roughly 0.8 GB on disk (Low cost).

## Draft comment

```markdown
Hi! I'd like to work on this.

My understanding: When Postgres restarts, for example during an update, Bitcart's backend and worker don't recover properly and background jobs such as the invoice expiry loop can stop.

Plan: I'd first reproduce it by restarting Postgres while the worker runs, then test whether pool_pre_ping is enough or the expiry loop also needs to handle the disconnect. I'd also add a timeout to the database part of /health/ready, like the Redis one from #696, with tests for both.

Is anyone on your side already working on this, or can I take it?
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Run Postgres, Redis and the worker, restart Postgres, and note which loop stops and with which error
2. Try pool_pre_ping=True in create_async_engine_core (api/db.py); also check manage_invoice_expiration in api/services/payment_processor.py, where the request scope is opened outside log_errors, so an error there would end the loop
3. Put a timeout around the database check in ready() in api/views/health.py, like REDIS_READINESS_TIMEOUT
4. Add tests: a dropped connection (tests/test_redis.py has a proxy that does this for Redis) and a slow database next to test_health_does_not_wait_for_redis in tests/test_views/test_views.py

## Before you open the PR

- [ ] The bug still happens on today's `master`, not on an old checkout.
- [ ] The tests run my code, not an older build or an installed copy (break the function on purpose: the tests must fail).
- [ ] Without the fix, the new test fails, and the message describes this bug. With the fix, it passes.
- [ ] A control test for a nearby case that was never broken passes both with and without the fix.
- [ ] The checks CI runs pass here too: `ci.yml`.
- [ ] I read my whole diff and removed anything unrelated.
- [ ] I have room for another PR here: `scout.py status`.

## Why this issue

- **Why it's landable:** The maintainer opened it, labelled it a high-priority bug, and on 2026-12-02 edited it to name what to check: pool_pre_ping or handling disconnect errors, and a readiness check that fails fast. Neither is on master yet: api/db.py doesn't set pool_pre_ping, and the database part of /health/ready has no timeout while the Redis part does.
- **Watch out for:** The cause isn't confirmed, so reproduce it before changing anything. The maintainer fixed the matching Redis problem himself in #696 and may do this one too. Tests need Postgres and Redis, and tests/conftest.py turns on uvloop, which the lock file leaves out on Windows, so plan on WSL or Docker. CLA required, and the maintainer closed PR #656 partly for being 'clearly vibecoded'.
- **First step:** Comment that you'd like to take it, then reproduce it by restarting Postgres while the worker runs

- **Reviewer check:** 2026-12-16: read the issue (no comments, last edited 2026-12-02), PR #696, the 12 open PRs, commits since 2026-11-01, and api/db.py, api/worker.py, api/views/health.py, api/redis.py and payment_processor.py on master. Open, unassigned, no PR for it, not fixed. Effort set to M because it needs a real Postgres reproduction.
