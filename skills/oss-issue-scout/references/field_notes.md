# Field notes: dated observations to re-check

These come from making real contributions by hand in December 2026 (merged PRs into `home-assistant/core` and `medusajs/medusa`, plus a lot of dead ends). **They are priors, not facts.** Projects change their policies often. `scout.py vet` shows each note next to live data. When the two disagree, live data wins and the workbook says so.

The machine-readable copy is `field_notes.json`. To add your own, put `<run>/field_notes.json` in the same format (the run's notes are merged with these). Always include the month you observed it.

## Repos that were closed to outside PRs (observed 2026-12)
`twentyhq/twenty`, `formbricks/formbricks`, `novuhq/novu`, `drizzle-team/drizzle-orm`, `colinhacks/zod`, `mastra-ai/mastra`, `dubinc/dub.link` (formerly `dubinc/dub`), `documenso/documenso`, `openai/openai-agents-python` (observed as "openai-agents"; the JS SDK wasn't checked).

How the live check treats them: if the 90-day sample shows 2 or more merged outside PRs, the repo is marked `Yes`, with a note that this contradicts the field note.

## Repos that needed a vouch (observed 2026-12)
`triggerdotdev/trigger.dev`, `hatchet-dev/hatchet`: an outside contributor needed a maintainer's vouch before PRs were considered.

## Repos where bots raced fresh issues (observed 2026-12)
`medusajs/medusa`, `PostHog/posthog`: a bot opened a fix PR for new issues within about a day. Older, more involved issues are still possible. Avoid anything opened in the last few days.

## AI policies (observed 2026-12)
- `immich-app/immich`: banned LLM-written code.
- `blakeblackshear/frigate`, `Arize-ai/phoenix`, `louislam/uptime-kuma`, `home-assistant/core`: required AI disclosure and/or PR text in your own words.

## Platform
- `home-assistant/core`: the test suite effectively runs only on Linux or the Docker devcontainer. On Windows, use WSL2 or the devcontainer.

## General patterns
- **Fresh issues in popular repos usually got a PR within a day.** An issue under ~48 hours old in a 20k-star repo is a race, not an opportunity. The `Hot repo` metric measures this per repo.
- **"good first issue" is a weak signal.** Many are claimed in the comments within hours. Several "can I work on this?" comments with no PR means a crowded issue, not a free one.
- **The reporter often fixes it.** Issue templates with a ticked "I'm willing to submit a PR" box usually lead to a PR from the reporter.
- **Merged PRs need maintainer attention.** A repo that merges outside PRs but takes 3+ weeks to reply will stall a resume timeline. Weigh reply time as much as merge rate.
