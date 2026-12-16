# Claim draft: Click-to-edit doesn't focus reference fields (and other non-text fields) in the sidebar

https://github.com/tinacms/tinacms/issues/7871 · `tinacms/tinacms` · rank #7 · score 60.8 (Fit 47%, Landability 60%, Effort M, Resume value High)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: Claim first · CLA

## Before you post

- [ ] Re-read the thread: checked on 2026-12-16 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Sign the CLA when the bot asks on your first PR.
- [ ] Base branch: `main`; PR template `.github/PULL_REQUEST_TEMPLATE.md` has 0 checkboxes to fill.
- [ ] Setup: Node/pnpm monorepo, roughly 3.9 GB on disk (Medium cost).

## Draft comment

```markdown
Hi! I'd be glad to pick this up.

My understanding: In visual editing, clicking a toggle, radio, checkbox, button-toggle, color or list field opens the sidebar but doesn't focus the field, because those components ignore the focus flag the form passes down.

Plan: I'd follow #7994 and make the toggle, radio-group, checkbox-group, button-toggle and color fields focus when experimental_focusIntent is set, with a test for each. List and group-list could follow in a separate PR.

@abafdez, are you already working on any of these fields, or can I take them?
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Read merged PR #7994 and reference-focus.test.tsx, then reproduce with a toggle or radio field in examples/next/kitchen-sink
2. In packages/tinacms/src/toolkit/fields/components, add the ref and focus effect used in select.tsx to toggle.tsx, radio-group.tsx, checkbox-group.tsx and button-toggle.tsx, and to the swatch button in color-picker/color-picker.tsx (color-field-plugin.tsx has to pass the flag on)
3. Add a focused and a not-focused test per field, in the style of reference-focus.test.tsx
4. Add a changeset, sign the commit, write "Part of #7871" in the PR and leave list and group-list for a second PR

## Before you open the PR

- [ ] The bug still happens on today's `main`, not on an old checkout.
- [ ] The tests run my code, not an older build or an installed copy (break the function on purpose: the tests must fail).
- [ ] Without the fix, the new test fails, and the message describes this bug. With the fix, it passes.
- [ ] A control test for a nearby case that was never broken passes both with and without the fix.
- [ ] The checks CI runs pass here too: `build-starter-templates.yml`, `main.yml`, `playwright-prebuilt-admin.yml`.
- [ ] I read my whole diff and removed anything unrelated.
- [ ] I have room for another PR here: `scout.py status`.

## Why this issue

- **Why it's landable:** Maintainer Eli Kent (kulesy) asked for the issue to stay open when approving the reference-field fix (#7994), because toggle, radio, checkbox, color and list fields "still ignore the flag". That PR came from an outside contributor, touched three files and was merged on 2026-11-05, so it is a template for the rest.
- **Watch out for:** On 2026-11-05 @abafdez wrote that they had built a test collection for these fields and would share a PR soon; it isn't clear whether that covers the fix, so ask. Radio and checkbox inputs are visually hidden, so focusing them may show nothing without a focus style. List fields are harder: a TODO in fields-builder.tsx says focus on list items isn't handled. This is React UI work, not backend. The CLA must be signed, and the maintainer said main only takes signed commits.
- **First step:** Comment to ask @abafdez whether they are fixing the remaining fields, and say which ones you would take

- **Reviewer check:** Read the issue, both comments and PRs #7994, #7873 and #8017 on 2026-12-16: open, unassigned, no open PR for the remaining fields. Read the toggle, radio, checkbox, button-toggle and color components on main: none uses experimental_focusIntent. CONTRIBUTING says you don't need to wait to be assigned. Landability raised from 24 to 60: the script counted #7994 as mostly done and missed the maintainer's comment on that PR asking to keep the issue open. Fit lowered from 59 to 47: the only keyword match was "cli", which appears in the version list.
