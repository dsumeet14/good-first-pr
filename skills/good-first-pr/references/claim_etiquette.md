# Claim comments that maintainers actually answer

A claim comment is the first thing a maintainer sees from you. Its job is to show you understood the issue, have a credible plan, and won't waste their time. Keep it to 4–8 lines.

## Do
- **Show you read it.** Give one sentence in your own words about what's broken or missing, plus anything you found when reproducing ("reproduced on main with the snippet above; it fails because X").
- **Give a short plan.** Two or three steps, naming files or functions if you found them, and the test you'll add.
- **Ask one clear question** if something is undecided ("flag or new default?"). Otherwise ask to be assigned, or say you'll open a PR in N days.
- **Follow the repo's rules.** If CONTRIBUTING says "ask to be assigned first", wait for the reply. If it says "no need to ask", post a short heads-up and open the PR.
- **Disclose AI help where the project asks.** Put it in the PR description the way they want it (checkbox, sentence, trailer). If the project wants text in your own words, write the comment and the PR description yourself.
- **Hold at most 2–3 claims at a time**, and only on issues you'll really do this month.
- **Follow through or release it.** If you can't continue, say so in the issue so someone else can pick it up.

## Don't
- "Can I work on this?" with nothing else, especially on an issue that already has those comments.
- Claim an issue someone claimed recently. Ask the previous person instead (the draft does this when the claim is old).
- Paste a long AI-written analysis, or @-mention maintainers to ask for review on day one.
- Open a PR before the maintainer has confirmed a design question you yourself raised.

## After the claim
Reproducing the bug, proving the test and following up on the PR are covered in `before_you_open.md`.

## Templates the drafts use
**Plain claim:**
> Hi! I'd like to work on this. My understanding: <one sentence>. Plan: 1) … 2) … 3) add a test that fails without the fix. Could you assign it to me, or let me know if someone is already on it?

**Old claim exists:**
> Hi @<previous>, are you still working on this? If not, I'd be glad to pick it up.

**Reporter offered a fix:**
> Hi @<reporter>, you mentioned you might send a fix. Are you still planning to? If not, I'd like to take it.

**Needs a decision first:**
> Before I start, which approach would you prefer: <A> or <B>? I'm happy to do either.

**Own-words projects:** the draft has talking points only. Write the sentences yourself.
