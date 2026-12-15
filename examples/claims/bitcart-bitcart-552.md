# Claim draft: Add alternate exchange rate providers

https://github.com/bitcart/bitcart/issues/552 · `bitcart/bitcart` · rank #7 · score 69.4 (Fit 80%, Landability 62%, Effort S, Resume value Medium)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: Claim first · CLA

## Before you post

- [ ] Re-read the thread: checked on 2026-12-15 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Contributing guide says (for features and large changes): "If you are contributing significant changes, please discuss with the assignee of the issue first before starting to work on the issue."
- [ ] Sign the CLA when the bot asks on your first PR.
- [ ] Base branch: `master`.
- [ ] Setup: Python (uv), roughly 0.8 GB on disk (Low cost).

## Draft comment

```markdown
Hi! I'd like to work on this.

My understanding: Bitcart only has CoinGecko, Kraken and a fiat exchange rate source. More native exchanges would keep rates working when CoinGecko is down.

Plan: I'd add one exchange first, built like `kraken.py` (a `BaseExchange` subclass with `fetch_quotes()`), with tests that mock the HTTP responses.

Which exchange would help you most? I saw that #668 tried KuCoin and Coinbase and was closed over the CLA, so I don't want to duplicate it if it's coming back.
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Ask the maintainer which exchange they want first (a closed PR #668 tried KuCoin and Coinbase but was closed only because the author did not sign the CLA); sign the CLA
2. Copy the pattern in api/ext/exchanges/kraken.py: subclass BaseExchange from api/ext/exchanges/base.py and implement fetch_quotes() returning a Quotes dict like BTC_USD to Decimal
3. Exchanges are auto-loaded by load_exchanges() in api/services/exchange_rate.py, which imports every module in api/ext/exchanges, so no registration step is needed
4. Add tests/test_exchanges/test_<name>.py modelled on test_kraken.py with mocked HTTP responses, then run pytest and the prek hooks

## Why this issue

- **Why it's landable:** Outside PRs merged: 3 of 6 decided in 90d (50%), from 3 people; Maintainers reply in ~2d (median); Labelled 'good first issue'; Opened by a maintainer
- **Watch out for:** Merged PR #590 mentions it: check it isn't already fixed; 1 earlier attempt closed (#668): read why; No activity for 255d; The earlier PR author may reopen #668. CLA must be signed before review. Maintainer wants human-reviewed work, not agent-only PRs. Issue is quiet since April.
- **First step:** Comment asking which exchange to add and confirm #668 is not being reopened

- **Reviewer check:** Read the issue (no comments, no assignee), PR search (#590 merged Kraken work, #668 closed for CLA), CONTRIBUTING.md, api/ext/exchanges/kraken.py and exchange_rate.py on 2026-12-15.
