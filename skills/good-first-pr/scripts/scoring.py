"""Turning one issue plus its repo's health into Fit, Landability, effort, labels and skip reasons.

score_issue() runs the checks in order. Each check adds reasons for and against to a Verdict, moves its landability,
or gives a reason to skip. The points are listed in references/vetting_rubric.md: change both together, and only with
evidence. tools/backtest.py in the repository checks them against pull requests that were really merged or not.
"""
import datetime as dt
import math
import re

from common import overall_score
from core import ago, days_ago, fmt_hours, now
from issue_facts import read_issue
from my_prs import waiting_note
from rules import (
    GFI_LABEL, HARD_BLOCK_LABEL, HARD_BLOCK_RX, INFO_LABEL, L_LABEL, NOT_CODE_RX, PLATFORMS, PROPOSAL_RX, SOFT_BLOCK_LABEL, S_LABEL,
    S_TITLE, TRIAGE_LABEL, WELCOME_LABEL, fix_language, is_bot)


class Verdict:
    """What the checks have found about one issue so far."""

    def __init__(self):
        self.pos, self.neg = [], []  # reasons for and against, in the order they appear in the workbook
        self.claim_first = []        # why to ask in the issue before coding
        self.flags = []              # workbook labels
        self.skip = None             # the first reason to drop the issue
        self.land = 60.0


# ----------------------------------------------------------------------------- profile match

def kw_hits(profile, text):
    hits = []
    for k in profile["keywords"]:
        k2 = k.lower().strip()
        if k2 and re.search(r"(?<![a-z0-9])" + re.escape(k2) + r"(?![a-z0-9])", text):
            hits.append(k)
    return hits


def kw_points(profile, hits, cap=35):
    """The first ten keywords are the user's frameworks; later ones are usually generic ('cli', 'queue')."""
    core = {k.lower() for k in profile["keywords"][:10]}
    return min(cap, sum(10 if h.lower() in core else 4 for h in hits))


def prelim(c, info, profile, dep_repos):
    """Cheap first pass over candidates, before any issue is fetched."""
    langs = {k.lower(): str(v).lower() for k, v in profile["languages"].items()}
    lvl = langs.get((info.get("language") or "").lower())
    labels = c.get("labels_gh") or []
    s = {"strong": 40, "working": 28, "intermediate": 28, "medium": 28, "basic": 15}.get(lvl, 0)
    s += kw_points(profile, kw_hits(profile, " ".join([info.get("description") or "", " ".join(info.get("topics") or []), c.get("title") or "",
                                                       " ".join(labels)]).lower()), 40)
    s += 15 if info["full_name"].lower() in dep_repos else 0
    s += min(15, 3 * math.log10(max(10, info.get("stargazers_count") or 10)))
    s += 6 if any(GFI_LABEL.search(x) for x in labels) else 0
    s += 9 if any(("maintainer comment" in v or "PRs welcome" in v) for v in c.get("found_via", [])) else 0
    age = days_ago(c.get("created_at")) or 0
    quiet = days_ago(c.get("updated_at")) or 0
    s -= 8 if age < 2 else 0
    s += 6 if 3 <= age <= 180 else 0
    s -= 20 if age > 1095 else 12 if age > 730 else 5 if age > 365 else 0
    s -= 6 if quiet > 180 else 0
    s -= 40 if NOT_CODE_RX.search(c.get("title") or "") else 0
    s += 4 if any(re.search(r"(?i)(confirmed|accepted|triaged|ready|contributions?.?welcome|pr.?welcome)", x) for x in labels) else 0
    s -= 2 * max(0, (c.get("comments") or 0) - 8) ** 0.5
    return s


# ----------------------------------------------------------------------------- is it still available?

def set_own_work_aside(v, f, me):
    """The user's own claim, assignment or offer doesn't make an issue taken."""
    me = (me or "").lower()
    if not me:
        return
    mine = [cl for cl in f.claims if (cl["by"] or "").lower() == me]
    told = next((cl for cl in mine if cl.get("go_ahead_from")), None)
    if me in {a.lower() for a in f.assignees}:
        v.pos.append("It's assigned to you")
    elif told:
        v.pos.append("@%s told you to go ahead (%s)" % (told["go_ahead_from"], ago(told["days_ago"])))
    elif mine:
        v.neg.append("You asked for it %s: wait for an answer before you start" % ago(min(cl["days_ago"] for cl in mine)))
    f.claims = [cl for cl in f.claims if cl not in mine]
    f.claimers = {cl["by"] for cl in f.claims}
    f.assignees = [a for a in f.assignees if a.lower() != me]
    f.driver = None if (f.driver or "").lower() == me else f.driver
    f.offered = f.offered and (f.reporter or "").lower() != me


def merged_mentions(f):
    """Merged PRs opened after the issue that mention it without closing it."""
    return [p for p in f.linked if p["same_repo"] and p["state"] == "MERGED" and not p["closing"] and (p["opened_days"] or 0) <= f.age and not p["bot"]]


def check_taken(v, f, me=None):
    """Closed, assigned, or already being fixed in a pull request."""
    if f.state != "OPEN":
        v.skip = "Issue is closed"
    elif NOT_CODE_RX.search(f.title):
        v.skip = "Not a code or docs task (announcement, meta or community issue)"
    here = [p for p in f.linked if p["same_repo"]]
    merged_closing = [p for p in here if p["state"] == "MERGED" and p["closing"]]
    if merged_closing and not v.skip:
        v.skip = "Fixed by merged PR #%d (issue still open)" % merged_closing[0]["number"]
    if f.fixed and not v.skip:
        v.skip = "A maintainer says it's fixed (issue still open): " + f.fixed
    open_prs = sorted([p for p in here if p["state"] == "OPEN"], key=lambda p: p["updated_days"])
    if open_prs and not v.skip:
        p = open_prs[0]
        if me and (p["author"] or "").lower() == me.lower():
            v.skip = "You already have PR #%d open for it" % p["number"]
        elif p["updated_days"] < 60:
            v.skip = "Open PR #%d by @%s (active %dd ago)" % (p["number"], p["author"], p["updated_days"])
        else:
            v.neg.append("Open PR #%d by @%s inactive %dd — ask if abandoned" % (p["number"], p["author"], p["updated_days"]))
            v.claim_first.append("stale PR")
    if f.assignees and not v.skip:
        d = days_ago(f.assigned_at) if f.assigned_at else f.age
        if d is None or d < 120:
            v.skip = "Assigned to @%s%s" % (f.assignees[0], (" (%dd ago)" % d) if d is not None else "")
        else:
            v.neg.append("Assigned to @%s %dd ago, nothing since — ask before starting" % (f.assignees[0], d))
            v.claim_first.append("stale assignment")
    mentions = merged_mentions(f)
    if mentions and not v.skip:
        own = next((p for p in mentions if p["author"] in f.outsiders), None)
        if own and len(mentions) == 1:
            v.skip = "Likely fixed: merged PR #%d by @%s, who worked on it in the thread" % (own["number"], own["author"])
        elif len(mentions) >= 2:
            v.neg.append("%d merged PRs already mention it (%s): check what is left" % (len(mentions), ", ".join("#%d" % p["number"] for p in mentions[:4])))
            v.claim_first.append("partly done")
        else:
            v.neg.append("Merged PR #%d mentions it: check it isn't already fixed" % mentions[0]["number"])


def check_claims(v, f):
    """Someone said they'd do it."""
    if not f.claims or v.skip:
        return
    last = sorted(f.claims, key=lambda cl: (cl["days_ago"], 0 if cl.get("go_ahead_from") else 1))[0]
    if last["insider"] and last["days_ago"] < 90:
        v.skip = "Maintainer @%s said they're on it (%dd ago)" % (last["by"], last["days_ago"])
    elif last["days_ago"] < 45 and last.get("go_ahead_from"):
        v.skip = "@%s told @%s to go ahead %dd ago" % (last["go_ahead_from"], last["by"], last["days_ago"])
    elif last["days_ago"] < 21 and not f.no_assign:
        v.skip = "Claimed by @%s %dd ago" % (last["by"], last["days_ago"])
    elif last["days_ago"] < 21:
        v.neg.append("@%s claimed it %dd ago (maintainers say no need to ask — still a race)" % (last["by"], last["days_ago"]))
        v.claim_first.append("recent claim")
    elif last["days_ago"] <= 90:
        v.neg.append("Claimed by @%s %dd ago with no PR — ask if still working" % (last["by"], last["days_ago"]))
        v.claim_first.append("stale claim")
    else:
        v.neg.append("Old claim by @%s (%dd ago), no PR" % (last["by"], last["days_ago"]))
        v.claim_first.append("old claim")
    if len(f.claimers) >= 3:
        v.neg.append("Crowded: %d people asked to work on it" % len(f.claimers))


def check_wanted(v, f):
    """A blocking label, or a maintainer said no."""
    hard = [x for x in f.labels if HARD_BLOCK_LABEL.search(x)]
    if hard and not v.skip:
        v.skip = "Label '%s'" % hard[0]
    if f.pushback and not v.skip and not f.welcome and HARD_BLOCK_RX.search(f.pushback[-1]):
        v.skip = "Maintainer: " + f.pushback[-1]


def check_repo_rules(v, f, h, profile):
    """Rules that close a PR however good it is."""
    if not v.skip and h.get("accepts_outside") == "No":
        v.skip = "Repo not accepting outside PRs (%s)" % h.get("accepts_evidence", "")
    if not v.skip and h.get("gate_label"):
        if h["gate_label"].lower() not in {x.lower() for x in f.labels}:
            v.skip = "Repo auto-closes PRs unless the issue has the '%s' label (this one doesn't)" % h["gate_label"]
        else:
            v.pos.append("Has the '%s' label this repo requires for PRs" % h["gate_label"])
    elif not v.skip and h.get("gate_kind") == "assign":
        v.neg.append("PRs are auto-closed unless you are assigned to the issue first")
        v.claim_first.append("gate")
    elif not v.skip and h.get("gate_rule"):
        v.neg.append("Repo auto-closes PRs that break its rule: \"%s\"" % h["gate_rule"][:160])
        if h.get("gate_kind") != "template":
            v.claim_first.append("gate")
    if not v.skip and h.get("ai_policy") == "Ban" and profile.get("uses_ai"):
        v.skip = "AI-written code banned and you plan to use an AI agent"
    if not v.skip and f.repo.lower() in {r.lower() for r in profile.get("avoid_repos", [])}:
        v.skip = "On your avoid list"
    if not v.skip and h.get("archived"):
        v.skip = "Repo archived"


# ----------------------------------------------------------------------------- fit

def fit_score(v, f, h, profile, dep_repos):
    """Returns (fit %, the explanation shown next to it)."""
    langs = {k.lower(): str(level).lower() for k, level in profile["languages"].items()}
    lvl = langs.get((h.get("language") or "").lower())
    points = 45 if lvl == "strong" else 32 if lvl in ("working", "intermediate", "medium") else 20 if lvl == "basic" else 5
    share = h.get("known_code_pct")
    if share is not None and share < 60:
        points = round(points * (0.4 + share / 100.0))
    thread = f.title + "\n" + f.body[:8000] + "\n" + "\n".join((x.get("body") or "")[:2000] for x in f.comments if not is_bot(x.get("author")))
    fix_lang = fix_language(thread) or ("Nix" if re.search(r"(?i)\b(nixpkgs|nix flake|flake\.nix)\b", f.title) else "")
    foreign = bool(fix_lang) and fix_lang.lower() not in langs and not (fix_lang == "TypeScript" and "javascript" in langs)
    if foreign:
        points = round(points * 0.25)
    if f.is_docs:
        points = max(points, 30)
    text = " ".join([h.get("description") or "", " ".join(h.get("topics") or []), f.title, f.body[:4000], f.label_text]).lower()
    hits = kw_hits(profile, text)
    dep = f.repo.lower() in dep_repos
    past = f.repo.lower() in {r.lower() for r in profile.get("past_contrib_repos", [])}
    fit = min(97, 10 + points + (kw_points(profile, hits, 12 if foreign else 35) if hits else -8) + (18 if dep else 0) + (8 if past else 0))
    why = "%s (%s)" % (h.get("language") or "?", lvl or "not in your stack")
    if foreign:
        why += "; the files named in the thread are %s" % fix_lang
        v.neg.append("The fix looks like %s, which isn't in your stack" % fix_lang)
    if share is not None and share < 60:
        why += "; only %d%% of the code is in your languages" % share
    if hits:
        why += "; matches " + ", ".join(hits[:6])
    if dep:
        why += "; you depend on it"
    if past:
        why += "; you've merged PRs here before"
    return fit, why


# ----------------------------------------------------------------------------- landability

def land_repo_record(v, h):
    """Does this repo merge outside PRs, and does anyone answer?"""
    rate = h.get("merge_rate")
    if rate is not None:
        v.land += (rate - 0.5) * 50
        (v.pos if rate >= 0.5 else v.neg).append("Outside PRs merged: %d of %d decided in 90d (%d%%), from %d %s" % (
            h["merged"], h["merged"] + h["closed_unmerged"], round(rate * 100), h.get("merged_people", 0), "person" if h.get("merged_people") == 1 else "people"))
        if h["merged"] >= 4 and h.get("merged_people", 9) <= 2:
            v.land -= 8
            v.neg.append("Nearly all merged outside PRs come from the same %s" % ("person" if h["merged_people"] == 1 else "two people"))
    else:
        v.land -= 5
        v.neg.append("Too few outside PRs in 90d to judge merge rate")
    waiting, days = h.get("still_open_pct"), h.get("merge_median_days")
    if waiting is not None and waiting >= 25:  # a merge rate only counts PRs somebody decided
        v.land -= 15 if waiting >= 50 else 8
        v.neg.append("%d%% of outside PRs are still open a month or more after opening" % waiting)
    if days is not None:
        v.land -= 10 if days > 14 else 5 if days > 7 else 0
        (v.neg if days > 7 else v.pos).append("Merged outside PRs took a median of %s" % fmt_hours(days * 24))
    reply = h.get("ttfr_median_h")
    if h.get("ttfr_unanswered"):
        v.land -= 15
        v.neg.append("Most outside PRs/issues get no human maintainer reply")
    elif reply is not None:
        if reply <= 24:
            v.land += 8
            v.pos.append("Maintainers reply fast (median %s)" % fmt_hours(reply))
        elif reply <= 72:
            v.land += 4
            v.pos.append("Maintainers reply in ~%s (median)" % fmt_hours(reply))
        elif reply <= 168:
            pass
        elif reply <= 720:
            v.land -= 8
            v.neg.append("Slow first response (median %s)" % fmt_hours(reply))
        else:
            v.land -= 15
            v.neg.append("Very slow first response (median %s)" % fmt_hours(reply))
    if h.get("answered_7d_pct") is not None and h["answered_7d_pct"] < 40:
        v.land -= 5
        v.neg.append("Only %d%% of outside PRs/issues got a maintainer reply within 7 days" % h["answered_7d_pct"])
    if h.get("gate_kind") in ("assign", "issue"):
        v.land -= 6
    if h.get("accepts_outside") == "Vouch needed":
        v.land -= 15
        v.neg.append("Needs a maintainer vouch before PRs are considered")
        v.claim_first.append("vouch")


def land_thread(v, f):
    """What people said and did in the issue."""
    if f.welcome and not f.welcome["auto"]:
        v.land += 6 if f.welcome["days_ago"] <= 365 else 3
        v.pos.append("Maintainer @%s invited a PR (%s)" % (f.welcome["by"], ago(f.welcome["days_ago"])))
    elif f.welcome:
        v.land += 2
        v.pos.append("Triage automation invites a PR, posted as @%s (%s)" % (f.welcome["by"], ago(f.welcome["days_ago"])))
    elif any(WELCOME_LABEL.search(x) for x in f.labels):  # no points: these PRs don't get merged more often than others
        v.pos.append("Labelled %s" % ", ".join("'%s'" % x for x in f.labels if WELCOME_LABEL.search(x))[:80])
    if f.mentioned and not v.skip:
        v.neg.append("@%s pointed to a PR that GitHub doesn't list on the issue: %s. Check whether it's still open" % (next(iter(f.mentioned.values())), ", ".join(f.mentioned)))
        v.claim_first.append("PR in a comment")
        v.land -= 15
    if f.claims and not v.skip:
        v.land -= 12 if min(cl["days_ago"] for cl in f.claims) <= 90 else 4
        if len(f.claimers) >= 3:
            v.land -= 10
    if "stale assignment" in v.claim_first:
        v.land -= 15
    if "stale PR" in v.claim_first:
        v.land -= 12
    attempts = [p for p in f.linked if p["same_repo"] and p["state"] == "CLOSED"]
    if attempts:
        v.neg.append("%d earlier attempt%s closed (%s): read why" % (len(attempts), "" if len(attempts) == 1 else "s", ", ".join("#%d" % p["number"] for p in attempts[:3])))
        v.land -= 3 if len(attempts) == 1 else 10 if len(attempts) == 2 else 16
    elsewhere = [p for p in f.linked if not p["same_repo"]]
    if elsewhere:
        v.neg.append("Referenced from %d PR(s) in other repos/forks" % len(elsewhere))
    if f.offered and f.age < 60 and f.reporter not in f.claimers:
        v.land -= 18
        v.neg.append("Reporter @%s offered to fix it (%dd ago)" % (f.reporter, f.age))
        v.claim_first.append("reporter offered")
    elif f.offered and f.age < 60:
        v.land -= 10
    if f.insider_issue:
        v.land += 3
        v.pos.append("Opened by a maintainer")
    elif f.confirmed:
        v.land += 10
        v.pos.append("A maintainer confirmed it in the thread")
    elif not f.insiders_spoke and f.age > 7:
        v.land -= 8
        v.neg.append("No maintainer has replied in the thread")
        v.claim_first.append("untouched")
    if "partly done" in v.claim_first:
        v.land -= 18
    elif merged_mentions(f) and not v.skip:
        v.land -= 10
    if f.driver and f.driver not in f.claimers and not v.skip:
        v.land -= 18
        v.neg.append("@%s is actively working through it in the thread" % f.driver)
        v.claim_first.append("active contributor")


def land_competition(v, f, h, profile):
    """Hardware you lack, odd PR processes, bots and crowds."""
    mine = str(profile.get("os", "")).lower()
    needs = [name for name, rx, key in PLATFORMS if rx.search(f.title + " " + f.label_text) and not mine.startswith(key)]
    if needs:
        v.land -= 12
        v.neg.append("You may need %s to reproduce or test it" % needs[0])
    if h.get("pr_rule"):
        v.land -= 4
        v.neg.append("The repo has its own PR process: see Repo Health")
    if h.get("bot_risk"):
        v.land -= 10
        v.flags.append("Bot risk")
        v.neg.append("Bot risk: " + (h.get("bot_evidence") or "automation opens fix PRs"))
    if h.get("hot"):
        v.flags.append("Hot repo")
        if f.age < 3:
            v.land -= 15
            v.neg.append("Opened %.0fh ago in a hot repo — likely a race" % (f.age * 24))
        elif f.age < 14:
            v.land -= 8
            v.neg.append("Fresh issue in a hot repo (%dd old)" % f.age)
        else:
            v.land -= 3
        if h.get("fresh_issue_pr24_pct") is not None:
            v.neg.append("%d%% of new issues here get a PR within 24h" % h["fresh_issue_pr24_pct"])


def check_my_prs(v, h):
    """Points off the rank when the user already has enough waiting here. It doesn't change the odds of a merge, so landability stays."""
    n = h.get("my_open_prs") or 0
    note = waiting_note(n, h.get("pr_limit"))
    if note:
        v.flags.append("Your PRs waiting")
        v.neg.append(note)
        return -15
    if n:
        v.neg.append("You already have %d open PR%s here" % (n, "" if n == 1 else "s"))
    return 0


def land_readiness(v, f):
    """Is it ready to code: decided, triaged, reproducible, still alive?"""
    soft = [x for x in f.labels if SOFT_BLOCK_LABEL.search(x)]
    if not soft and not f.pushback and PROPOSAL_RX.search(f.title) and not (f.welcome and not f.welcome["auto"]):
        v.land -= 12
        v.neg.append("Proposal or discussion thread: get a maintainer's go-ahead before coding")
        v.claim_first.append("decision")
    if soft or f.pushback:
        v.land -= 10
        v.neg.append("Needs a decision first: " + (", ".join("'%s'" % x for x in soft) if soft else f.pushback[-1]))
        v.claim_first.append("decision")
    info = [x for x in f.labels if INFO_LABEL.search(x)]
    if info:
        v.land -= 10
        v.neg.append("Label '%s' — needs reproduction/info" % info[0])
    triage = [x for x in f.labels if TRIAGE_LABEL.search(x)]
    if triage:
        v.land -= 5
        v.neg.append("Not triaged yet ('%s')" % triage[0])
        v.claim_first.append("triage")
    if f.repro == "No":
        v.land -= 4
        v.neg.append("Bug report has no reproduction")
    elif f.repro == "Partial":
        v.land -= 2
    elif f.repro == "Yes":
        v.pos.append("Reproduction included")
    if f.age > 1095:
        v.land -= 12
        v.neg.append("Opened %.1f years ago — check it still applies" % (f.age / 365.0))
    elif f.age > 730:
        v.land -= 8
        v.neg.append("Opened %.1f years ago — check it still applies" % (f.age / 365.0))
    elif f.age > 365:
        v.land -= 3
    if f.last_activity > 730 and not v.skip:
        v.skip = "Dormant: opened %.1f years ago, no human comment for %.1f years" % (f.age / 365.0, f.last_activity / 365.0)
    elif f.last_activity > 365:
        v.land -= 12
        v.neg.append("No activity for %dd" % f.last_activity)
    elif f.last_activity > 180:
        v.land -= 5
        v.neg.append("No activity for %dd" % f.last_activity)
    if not f.linked and not f.claims and not f.assignees:
        v.pos.append("No claims, assignees or linked PRs")


# ----------------------------------------------------------------------------- labels, effort, value

def label_issue(v, h, profile):
    if v.claim_first:
        v.flags.insert(0, "Claim first")
    policy = h.get("ai_policy")
    if policy == "Ban":
        v.flags.append("AI banned — write it yourself")
    elif policy in ("Disclosure required", "Own words") or "Disclosure required" in (h.get("ai_rules") or []):
        v.flags.append("AI disclosure required")
    if (h.get("cla") or "").startswith("CLA"):
        v.flags.append("CLA")
    if str(profile.get("os", "")).lower().startswith("win") and h.get("windows_note"):
        v.flags.append("Windows: use Docker/WSL")
    return list(dict.fromkeys(v.flags))


def effort_size(f):
    small = bool(S_LABEL.search(f.label_text)) or bool(S_TITLE.search(f.title))
    large = bool(L_LABEL.search(f.label_text)) or len(f.body) > 5000 or len(f.comments) > 25
    effort = "M" if small == large else "S" if small else "L"
    return "M" if f.repro == "No" and effort == "S" else effort


def resume_value(f, h, program, effort):
    stars = h.get("stars") or 0
    value = 2 if stars >= 10000 else 1 if stars >= 1000 else 0
    if program and stars >= 2000:
        value = 2
    if f.is_docs and effort == "S":
        value = max(0, value - 1)
    return ["Low", "Medium", "High"][value]


def nearest_deadline(programs, prog_names):
    best, today = None, now().date()
    for p in (programs or {}).get("programs", []):
        if not any(p.get("match", "").lower() in n.lower() for n in prog_names):
            continue
        d = p.get("deadline")
        if not d:
            continue
        dd = dt.date.fromisoformat(d)
        if best is None or (dd >= today and (dd < dt.date.fromisoformat(best["deadline"]) or dt.date.fromisoformat(best["deadline"]) < today)):
            best = {"name": p.get("name"), "deadline": d, "note": p.get("note", ""), "source": p.get("source", "")}
    return best


def first_step(claim_first):
    if "decision" in claim_first:
        return "Ask the maintainer which approach they want before coding"
    if "PR in a comment" in claim_first:
        return "Open the PR linked in the thread: if it's still alive, pick another issue"
    if "stale PR" in claim_first:
        return "Ask on the stale PR/issue whether it's abandoned before starting"
    return "Post the claim draft and wait for a maintainer reply" if claim_first else "Reproduce it locally, then post the claim draft with your plan"


# ----------------------------------------------------------------------------- the whole issue

def score_issue(c, node, h, profile, program_orgs, programs, dep_repos):
    f, v = read_issue(c, node, h["repo"]), Verdict()
    set_own_work_aside(v, f, profile.get("github"))
    check_taken(v, f, profile.get("github"))
    check_claims(v, f)
    check_wanted(v, f)
    check_repo_rules(v, f, h, profile)
    fit, fit_detail = fit_score(v, f, h, profile, dep_repos)
    land_repo_record(v, h)
    land_thread(v, f)
    land_competition(v, f, h, profile)
    land_readiness(v, f)
    if h.get("claim_rule") and (h.get("claim_rule_scope") != "big" or not (f.is_bug or f.is_docs)):
        v.claim_first.append("repo rule")
    if h.get("accepts_outside") == "Rarely":
        v.land = min(v.land, 35)
    land = max(5, min(95, round(v.land)))
    score_adj = check_my_prs(v, h)
    labels, effort = label_issue(v, h, profile), effort_size(f)
    program = program_orgs.get(f.repo.split("/")[0].lower())
    resume = resume_value(f, h, program, effort)
    budget = float(profile.get("disk_budget_gb") or 20)
    if h.get("disk_estimate_gb", 0) > budget:
        score_adj -= 10
        v.neg.append("Setup needs ~%s GB, over your %s GB budget" % (h["disk_estimate_gb"], budget))
        if h["disk_estimate_gb"] > 2 * budget and not v.skip:
            v.skip = "Setup needs ~%s GB, far over your %s GB disk budget" % (h["disk_estimate_gb"], budget)
    return {
        "key": "%s#%d" % (f.repo, f.number), "repo": f.repo, "number": f.number, "title": f.title, "url": f.url, "found_via": f.found_via,
        "labels_gh": f.labels, "created_at": f.created, "updated_at": f.updated, "age_days": round(f.age), "last_activity_days": round(f.last_activity),
        "comments": f.comment_count, "is_bug": f.is_bug, "is_docs": f.is_docs, "repro": f.repro,
        "linked_prs": f.linked, "assignees": f.assignees, "claims": f.claims, "reporter": f.reporter, "reporter_offered": f.offered,
        "maintainer_welcome": f.welcome, "blockers": f.pushback, "program": ", ".join(program["programs"]) if program else "",
        "deadline": nearest_deadline(programs, program["programs"]) if program else None,
        "fit_pct": fit, "fit_detail": fit_detail, "landability_pct": land, "effort": effort, "resume_value": resume,
        "score": round(overall_score(fit, land, resume, effort, profile, bool(program), f.repo) + score_adj, 1), "score_adj": score_adj,
        "program_match": bool(program), "labels": labels, "why": "; ".join(v.pos), "risks": "; ".join(v.neg),
        "first_step": first_step(v.claim_first), "claim_reasons": v.claim_first, "skip_reason": v.skip,
        "body_excerpt": re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", " ", f.body, flags=re.S))[:600],
    }
