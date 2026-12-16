"""Write claim/plan drafts for the top-ranked issues. Standard library only.

Usage:
  python draft_claims.py --run <run_dir> [--top 10] [--out-dir <run_dir>/claims] [--today YYYY-MM-DD]

Reads <run>/final.json (written by build_workbook.py, includes reviewer overrides) or <run>/vetted.json, whichever is
newer, and <run>/repos.json.
Writes claims/<owner>-<repo>-<issue>.md. These are DRAFTS for the user to edit and post themselves:
this script never posts anything. Where a project asks for text in the contributor's own words or bans
AI-written contributions, the file contains talking points instead of a ready-to-paste comment.
"""
import argparse
import datetime as dt
import os
import re

from common import utf8_output
from core import jload
from my_prs import waiting_note

NOT_A_CHECK = re.compile(r"(?i)(^_|release|publish|deploy|docs?\b|stale|label|triage|dependabot|renovate|codeql|scorecard|crowdin|bump|backport|"
                         r"changelog|welcome|greet|lock|cla\b|notify|nightly|cron|preview|docker|image|sync|auto)")


PRIVATE_STEP = re.compile(r"(?i)^(ask|sign|install|read|check|confirm|agree|start|propose|open the pr|run the tests|find the page)\b")


def ci_checks(h):
    """Workflow files that look like the tests/lint a PR must pass."""
    names = [w for w in h.get("workflows") or [] if not NOT_A_CHECK.search(w)]
    first = [w for w in names if re.search(r"(?i)(test|lint|ci|check|build|unit|format|type|main|pr)", w)]
    return ["`%s`" % w for w in first[:3]]


def latest_ranked(run):
    """The ranked issues from the last step that ran: a quick run skips the workbook, so final.json may be from an older run."""
    final, vetted = os.path.join(run, "final.json"), os.path.join(run, "vetted.json")
    use_final = os.path.exists(final) and (not os.path.exists(vetted) or os.path.getmtime(final) >= os.path.getmtime(vetted))
    return (jload(final if use_final else vetted, {}) or {}).get("ranked", [])


def before_you_open(r, h):
    """The checks to do with the code in front of you. The reasons are in references/before_you_open.md."""
    base = h.get("default_branch") or "the default branch"
    lines = []
    if r.get("is_docs"):
        lines += ["The text is still wrong or missing on today's `%s`." % base, "The docs build or preview works, and the links go where they should."]
    else:
        lines += ["%s on today's `%s`, not on an old checkout." % ("The bug still happens" if r.get("is_bug") else "It is still missing", base),
                  "The tests run my code, not an older build or an installed copy (break the function on purpose: the tests must fail)."]
    if r.get("is_bug"):
        lines += ["Without the fix, the new test fails, and the message describes this bug. With the fix, it passes.",
                  "A control test for a nearby case that was never broken passes both with and without the fix."]
    elif not r.get("is_docs"):
        lines += ["There is a test for the new behaviour, and one showing that nothing changes when it isn't used."]
    checks = ", ".join(ci_checks(h))
    lines += ["The checks CI runs pass here too%s." % (": " + checks if checks else ""), "I read my whole diff and removed anything unrelated."]
    limit = h.get("pr_limit")
    lines.append("I have room for another PR here: `scout.py status`%s." % (" (the repo allows %d open at once)" % limit if limit else ""))
    return ["- [ ] " + x for x in lines]


def plan_lines(r, h):
    if r.get("plan_hint"):
        hint = r["plan_hint"]
        return hint if isinstance(hint, list) else [x.strip() for x in str(hint).split("\n") if x.strip()]
    base = h.get("default_branch") or "the default branch"
    checks = ", ".join(ci_checks(h))
    run = "Run the tests and linters%s before opening the PR." % (" that CI runs (%s)" % checks if checks else "")
    if r.get("is_docs"):
        return ["Find the page/section the issue points to and confirm the current text is wrong or missing.",
                "Make the change in the same style as the surrounding docs.",
                "Build or preview the docs locally if the repo has a docs build; check links.",
                "Open a PR against `%s` that references the issue." % base]
    if r.get("is_bug"):
        return ["Reproduce on `%s` using the steps in the issue%s." % (base, "" if r.get("repro") == "Yes" else " (write a minimal repro first — the report has none)"),
                "Find the cause and keep the fix small and focused.",
                "Add a regression test that fails without the fix and passes with it, plus a control for a case that already worked.",
                run]
    return ["Confirm the expected behaviour/API with a maintainer in the issue before writing much code.",
            "Implement the smallest version that solves the issue.",
            "Add tests and docs for the new behaviour.",
            run]


def main():
    utf8_output()
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="good-first-pr-run")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--out-dir")
    ap.add_argument("--today", default=dt.date.today().isoformat())
    a = ap.parse_args()
    ranked = latest_ranked(a.run)
    repos = (jload(os.path.join(a.run, "repos.json"), {}) or {}).get("repos", {})
    profile = jload(os.path.join(a.run, "profile.json"), {}) or {}
    out_dir = a.out_dir or os.path.join(a.run, "claims")
    os.makedirs(out_dir, exist_ok=True)
    uses_ai = bool(profile.get("uses_ai", True))
    written = []
    for rank, r in enumerate(ranked[: a.top], 1):
        h = repos.get(r["repo"], {})
        owner, name = r["repo"].split("/")
        path = os.path.join(out_dir, "%s-%s-%d.md" % (owner, name, r["number"]))
        pol = h.get("ai_policy", "None found")
        rules = set(h.get("ai_rules") or []) | {pol}
        own_words = bool(rules & {"Own words", "Ban"}) or "own words" in (h.get("ai_evidence") or "").lower()
        disclose = uses_ai and "Disclosure required" in rules
        reasons = set(r.get("claim_reasons") or [])
        claims = sorted(r.get("claims") or [], key=lambda c: c["days_ago"])
        summary = (r.get("summary") or "").strip()
        plan = plan_lines(r, h)

        opener = "Hi! I'd like to work on this."
        if "stale claim" in reasons or "old claim" in reasons or "recent claim" in reasons:
            c = claims[0] if claims else {"by": "the previous volunteer", "days_ago": "?"}
            opener = "Hi @%s, are you still working on this? If not, I'd be glad to pick it up." % c["by"]
        elif "reporter offered" in reasons:
            opener = "Hi @%s, you mentioned you might send a fix. Are you still planning to? If not, I'd like to take it." % r.get("reporter")
        elif "stale PR" in reasons:
            pr = next((p for p in r.get("linked_prs", []) if p["state"] == "OPEN"), None)
            opener = "Hi! I see #%s has been quiet for a while. Is it still in progress? If it's abandoned, I'd like to pick this up%s." % (
                pr["number"] if pr else "?", " (happy to build on it)" if pr else "")
        elif "stale assignment" in reasons:
            opener = "Hi! This has been assigned for a while with no activity. Is it still being worked on? If not, I'd like to take it."
        ask = "Could you assign it to me, or let me know if someone is already on it?"
        scope = h.get("claim_rule_scope")
        if r.get("ask"):  # written by the reviewer
            ask = r["ask"] + (" If it does, could you assign it to me?" if scope == "assign" and "assign" not in r["ask"].lower() else "")
            who = re.match(r"Hi (@[\w-]+),", opener)
            if who and who.group(1).lower() in ask.lower():  # the question already asks that person: don't ask twice
                opener = "Hi! I'd be glad to pick this up."
        elif "decision" in reasons:
            ask = "Before I start, which approach would you prefer? <ADD THE SPECIFIC QUESTION AFTER READING THE THREAD>"
        elif scope == "assign":
            ask = "Could you assign it to me? (The contributing guide asks for that before starting.)"
        elif "repo rule" in reasons:
            ask = "Does this plan sound right to you before I start?"
        elif "triage" in reasons or "untouched" in reasons:
            ask = "Could a maintainer confirm this is wanted before I open a PR?"
        if r.get("opener"):  # some projects have a workflow that looks for a set phrase
            opener = r["opener"]
        understanding = ("My understanding: %s" % summary) if summary else "<ONE SENTENCE IN YOUR WORDS: WHAT IS BROKEN OR MISSING>"
        # the public comment gets the approach only: chores like "sign the CLA" or "read X first" stay in your private plan
        public = r.get("approach") or [p for p in plan if not PRIVATE_STEP.search(p)] or plan
        public = public if isinstance(public, list) else [public]
        public_txt = "\n".join("%d. %s" % (i, p) for i, p in enumerate(public, 1)) if len(public) > 1 else public[0]
        plan_txt = "\n".join("%d. %s" % (i, p) for i, p in enumerate(plan, 1))

        lines = ["# Claim draft: %s" % r["title"], "",
                 "%s · `%s` · rank #%d · score %s (Fit %s%%, Landability %s%%, Effort %s, Resume value %s)" % (
                     r["url"], r["repo"], rank, r["score"], r["fit_pct"], r["landability_pct"], r["effort"], r["resume_value"]), "",
                 "> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. "
                 "Delete this file if you decide not to take the issue.", "",
                 "Labels: %s" % (" · ".join(r.get("labels", [])) or "none"), "",
                 "## Before you post", "",
                 "- [ ] Re-read the thread: checked on %s with no assignee, no open PR and no recent claim. Re-check: things move fast." % a.today]
        room = waiting_note(h.get("my_open_prs") or 0, h.get("pr_limit"))
        if room:
            lines.append("- [ ] **%s.**" % room)
        if h.get("claim_rule"):
            lines.append("- [ ] Contributing guide says%s: \"%s\"" % (" (for features and large changes)" if h.get("claim_rule_scope") == "big" else "", h["claim_rule"]))
        if h.get("pr_rule"):
            lines.append("- [ ] This repo has its own PR process: \"%s\"" % h["pr_rule"])
        if pol == "Ban":
            lines.append("- [ ] **AI-written contributions are banned here** (%s). Write the code and the text yourself." % (h.get("ai_evidence") or "see repo docs"))
        elif rules & {"Disclosure required", "Own words"}:
            lines.append("- [ ] **AI policy:** %s — \"%s\". %s" % (
                pol, (h.get("ai_evidence") or "")[:240],
                "Disclose AI help in the PR exactly as the project asks, and write the PR description yourself." if uses_ai else "Write the PR text yourself."))
        elif pol == "Strict on low-effort AI":
            lines.append("- [ ] Project is strict about low-effort AI PRs: \"%s\". Understand and test every line you submit." % (h.get("ai_evidence") or "")[:200])
        if (h.get("cla") or "").startswith("CLA"):
            lines.append("- [ ] Sign the CLA when the bot asks on your first PR.")
        if "DCO" in (h.get("cla") or ""):
            lines.append("- [ ] Sign off every commit (`git commit -s`), the DCO check fails otherwise.")
        lines.append("- [ ] Base branch: `%s`%s." % (h.get("default_branch") or "?", ("; PR template `%s` has %d checkbox%s to fill" % (h["pr_template"], h.get("pr_template_checkboxes", 0), "" if h.get("pr_template_checkboxes") == 1 else "es")) if h.get("pr_template") else ""))
        lines.append("- [ ] Setup: %s, roughly %s GB on disk (%s cost)." % (", ".join(h.get("toolchain", [])) or "unknown toolchain", h.get("disk_estimate_gb", "?"), h.get("setup_cost", "?")))
        if h.get("windows_note") and str(profile.get("os", "")).lower().startswith("win"):
            lines.append("- [ ] Windows: \"%s\" → use WSL2 or the repo's devcontainer." % h["windows_note"][:200])
        lines += ["", "## %s" % ("Talking points (write the comment in your own words)" if own_words else "Draft comment"), ""]
        if own_words:
            lines += ["This project asks for contributions in your own words, so here are the points to cover instead of ready-made text:", "",
                      "- %s" % opener, "- What you understood the problem to be (one sentence).",
                      "- Your plan in 2–3 short steps (see below).", "- %s" % ask, ""]
        else:
            comment = [opener, "", understanding, ""] + (["Plan:", public_txt] if len(public) > 1 else ["Plan: " + public_txt]) + ["", ask]
            if disclose:
                comment += ["", "_Disclosure: an AI assistant helped me find this issue and draft this comment._"]
            lines += ["```markdown"] + comment + ["```", "",
                      "_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._", ""]
        lines += ["## Your plan", "", plan_txt, "", "## Before you open the PR", ""] + before_you_open(r, h)
        lines += ["", "## Why this issue", "",
                  "- **Why it's landable:** %s" % (r.get("why") or "n/a"),
                  "- **Watch out for:** %s" % (r.get("risks") or "nothing specific found"),
                  "- **First step:** %s" % (r.get("first_step") or ""), ""]
        if r.get("checked"):
            lines += ["- **Reviewer check:** %s" % r["checked"], ""]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        written.append(path)
    print("wrote %d claim drafts to %s" % (len(written), out_dir))


if __name__ == "__main__":
    main()
