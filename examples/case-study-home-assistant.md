# Case study: three merged PRs in Home Assistant

**This skill did not find these issues.** The PRs are by its author, in [home-assistant/core](https://github.com/home-assistant/core), and were opened in December 2026. They are here because they show what gets a PR merged, and the checks in version 1.1 come from them and from the PRs that didn't go as smoothly. All numbers are from public GitHub data, read on 16 December 2026.

| | [Hive, #197832](https://github.com/home-assistant/core/pull/197832) | [Utility Meter, #198329](https://github.com/home-assistant/core/pull/198329) | [Yamaha MusicCast, #198330](https://github.com/home-assistant/core/pull/198330) |
|---|---|---|---|
| The bug | A failed command showed the user a raw library error | Renaming a tariff selector made a meter count its energy source more than once | A device that dropped off during discovery crashed the setup flow |
| Issue opened to PR opened | 6 h 39 min | 6 h 6 min | 1 h 9 min |
| PR opened to merged | 3 days | 13 h | 13 h |
| Lines added outside tests | 32 | 4 | 10 |
| Lines added in tests | 138 | 83 | 32 |
| Labels on the issue | Only the integration's name | Only the integration's name | Only the integration's name |

## What they have in common

**The repo merges outside PRs.** Measured with this skill, Home Assistant merged 61 of the 71 outside PRs that were decided in the sample (86%), from 43 different people, in a median of 1.5 days. 11% of the older ones were still open. That record says more about your chances than any label on the issue.

**No beginner label.** None of the three issues was marked "good first issue". They were ordinary bug reports.

**A small fix with a larger test.** Every PR added at least three times as many lines of tests as of code. That gives a reviewer a short change to read and proof that it works.

**The test was checked too.** The first version of the Utility Meter test was wrong, and running it without the fix is what showed it. The merged version fails on the old code and passes on the new. This is now step 3 of [`before_you_open.md`](../skills/good-first-pr/references/before_you_open.md).

## What the skill would have said

It would have been careful with all three. Home Assistant gets the `Hot repo` label, and issues less than three days old lose 15 points there, because somebody else is often faster. Being quick on a fresh bug can work, as it did here, but it's a race. The skill prefers issues you can still win next week.

It would also say something now. On 16 December the author had three more PRs open in the same repo, so `scout.py vet` adds `Your PRs waiting` and suggests finishing one first or picking another repo.
