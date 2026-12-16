"""The user's own pull requests: how many are open in each repo, and `scout.py status`, what each one is waiting for.

Read-only, public repos only. It says whose move it is; replying, pushing and re-requesting a review stay with the user.
"""
import collections
import os
import re
import sys
import time

from core import INSIDER, ago, client, day, days_ago, jload, jsave, now, ts
from gh_client import log
from rules import CLA_BOT, is_auto_text, is_bot

WAITING_LIMIT = 3  # this many open PRs in one repo is enough; a repo's own limit can be lower
QUIET_DAYS = 14    # after this long without a word, one polite comment is fine

CLA_CHECK = re.compile(r"(?i)(^|[^a-z])(easy)?cla([^a-z]|$)|contributor license")
DCO_CHECK = re.compile(r"(?i)(^|[^a-z])dco([^a-z]|$)|sign(ed)?[- ]?off")
CLA_UNSIGNED = re.compile(r"(?i)(not (yet )?signed|(please|need to|must|have to|should) (\w+ ){0,3}sign|sign (our|the) (contributor|cla))")
CLA_LABEL = re.compile(r"(?i)^(needs?[- :]cla|cla[- :/]*(needed|no|not[- ]signed|required|missing))$")
STALE_LABEL = re.compile(r"(?i)^(stale|inactive|no[- ]?(recent[- ])?activity)\b")
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE"}
PENDING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}

OPEN_Q = """
query($q:String!) {
  search(query:$q, type:ISSUE, first:50) {
    issueCount
    nodes {
      ... on PullRequest {
        number title url isDraft createdAt updatedAt mergeable reviewDecision headRefOid baseRefName author { login __typename }
        repository { nameWithOwner }
        labels(first: 15) { nodes { name } }
        comments(last: 30) { nodes { author { login __typename } authorAssociation createdAt body } }
        reviews(last: 30) { nodes { author { login __typename } authorAssociation state submittedAt } }
        reviewThreads(last: 50) { nodes { isResolved comments(last: 1) { nodes { author { login __typename } createdAt } } } }
        commits(last: 1) { nodes { commit { committedDate statusCheckRollup { contexts(first: 100) { totalCount nodes {
          __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state } } } } } } }
      }
    }
  }
}"""

DONE_Q = """
query($q:String!) {
  search(query:$q, type:ISSUE, first:50) {
    nodes { ... on PullRequest { number title url state createdAt mergedAt closedAt repository { nameWithOwner } } }
  }
}"""


def whoami(gh, run, given=None):
    """The GitHub login to report on: --user, the profile, or the account `gh` is logged in with."""
    if given:
        return given.lstrip("@")
    for name, key in (("profile.json", "github"), ("github_profile.json", "github")):
        login = (jload(os.path.join(run, name), {}) or {}).get(key)
        if login:
            return login
    return (((gh.graphql("query { viewer { login } }") or {}).get("viewer")) or {}).get("login") if gh.authed else None


def mine_query(login, rest):
    # -user: leaves out the user's own repos, is:public keeps private ones out of the run directory
    return "is:pr is:public author:%s -user:%s %s" % (login, login, rest)


def open_pr_counts(gh, login):
    """{repo in lower case: PRs by this user that are open and ready for review}."""
    items = gh.search_issues(mine_query(login, "is:open draft:false"), sort="updated", per_page=100)
    return collections.Counter("/".join((it.get("repository_url") or "").split("/")[-2:]).lower() for it in items)


def waiting_note(n, limit=None):
    """The warning for a repo where the user already has `n` open PRs, or '' while there's room."""
    cap = min(WAITING_LIMIT, limit or WAITING_LIMIT)
    if n < cap:
        return ""
    rule = " (the repo allows %d)" % limit if limit and n >= limit else ""
    return "You already have %d open PR%s here%s: finish one first, or pick another repo" % (n, "" if n == 1 else "s", rule)


def names(items, n=3):
    items = list(dict.fromkeys(items))
    return ", ".join(items[:n]) + (" and %d more" % (len(items) - n) if len(items) > n else "")


def who(x):
    return (x.get("author") or {}).get("login")


def nodes(x, key):
    return (x.get(key) or {}).get("nodes") or []


def count(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def check_summary(checks):
    """'26 passed, 15 skipped'. Skipped checks are normal in big repos, so '26 of 41 passed' would look like a failure."""
    if not checks:
        return "none have run"
    kinds = collections.Counter("passed" if s == "SUCCESS" else "failed" if s in FAILED else "running" if s in PENDING else "skipped" for _, s in checks)
    return ", ".join("%d %s" % (kinds[k], k) for k in ("passed", "failed", "running", "skipped") if kinds[k])


def when_text(days):
    return "today" if days < 1 else "yesterday" if days < 2 else ago(int(days))


def judge_pr(p, me, runs):
    """Whose move is it? `runs` are the workflow runs on the PR's latest commit. Returns the PR with todo, waiting and notes."""
    todo, waiting, notes = [], [], []
    me = me.lower()
    commit = next(iter(nodes(p, "commits")), {}).get("commit") or {}
    pushed = ts(commit.get("committedDate")) or ts(p["createdAt"])

    def is_me(x):
        return (who(x) or "").lower() == me
    comments = [c for c in nodes(p, "comments") if not is_bot(c.get("author")) and not is_auto_text(c.get("body"))]
    reviews = [r for r in nodes(p, "reviews") if not is_bot(r.get("author")) and r.get("submittedAt")]
    spoke = max([pushed] + [ts(c["createdAt"]) for c in comments if is_me(c)] + [ts(r["submittedAt"]) for r in reviews if is_me(r)])
    others = [(ts(c["createdAt"]), who(c)) for c in comments if not is_me(c)] + [(ts(r["submittedAt"]), who(r)) for r in reviews if not is_me(r)]

    # ---- the branch and its checks
    if p.get("mergeable") == "CONFLICTING":
        todo.append("Fix the merge conflict with `%s`" % (p.get("baseRefName") or "the base branch"))
    checks = [(c.get("name") or c.get("context") or "?", (c.get("conclusion") or c.get("state") or c.get("status") or "").upper())
              for c in nodes(commit.get("statusCheckRollup") or {}, "contexts")]
    cla = [(n, s) for n, s in checks if CLA_CHECK.search(n)]
    dco = [(n, s) for n, s in checks if DCO_CHECK.search(n)]
    ask = next((c for c in reversed(nodes(p, "comments")) if CLA_BOT.search(who(c) or "")), None)
    labels = [x["name"] for x in nodes(p, "labels")]
    if any(s in FAILED for _, s in cla) or any(CLA_LABEL.search(x) for x in labels) or (not cla and ask and CLA_UNSIGNED.search(ask.get("body") or "")):
        todo.append("Sign the contributor agreement (CLA)")
    if any(s in FAILED | {"ACTION_REQUIRED"} for _, s in dco):
        todo.append("Sign off your commits (DCO)")
    failed = [n for n, s in checks if s in FAILED and (n, s) not in cla and (n, s) not in dco]
    if failed:
        todo.append("Look at %s: %s" % (count(len(set(failed)), "failed check"), names(failed)))
    held = [r.get("name") or "?" for r in runs if r.get("conclusion") == "action_required" or r.get("status") in ("action_required", "waiting")]
    if held:
        waiting.append("%s can't start until a maintainer approves: %s" % (count(len(held), "workflow run"), names(held)))
    elif any(s in PENDING for _, s in checks):
        waiting.append("Checks are still running")

    # ---- reviews and comments
    last = {}
    for r in sorted(reviews, key=lambda r: r["submittedAt"]):
        if not is_me(r) and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[who(r)] = r
    asked = [r for r in last.values() if r["state"] == "CHANGES_REQUESTED"]
    for r in asked:
        when = ts(r["submittedAt"])
        if when > spoke:
            todo.append("Make the changes @%s asked for %s" % (who(r), when_text(days_ago(when))))
        else:
            waiting.append("@%s asked for changes; you've updated since (%s), so it needs another look from them" % (who(r), when_text(days_ago(spoke))))
    # somebody spoke after the user's last comment or push
    fresh = [(t, n) for t, n in others if t > spoke and n not in {who(r) for r in asked}]
    if fresh and p.get("reviewDecision") != "APPROVED":
        todo.append("Read and answer @%s (%s)" % (max(fresh)[1], when_text(days_ago(max(fresh)[0]))))
    threads = [next(iter(nodes(t, "comments")), {}) for t in nodes(p, "reviewThreads") if not t.get("isResolved")]
    people = [c for c in threads if c and not is_bot(c.get("author")) and not is_me(c)]
    bots = [c for c in threads if c and is_bot(c.get("author"))]
    if any(ts(c["createdAt"]) > spoke for c in people):
        todo.append("Answer %s" % count(len(people), "open review comment"))
    elif people:
        notes.append("%s still marked unresolved: reply, or resolve the ones you've fixed" % count(len(people), "review comment"))
    if bots:
        notes.append("%s from a review bot still open" % count(len(bots), "comment"))
    if any(STALE_LABEL.search(x) for x in labels):
        todo.append("It's marked stale: comment or push, or it may be closed")
    if p.get("isDraft"):
        todo.append("Still a draft: mark it ready when you want a review")

    insider = [t for t in ([ts(c["createdAt"]) for c in comments if c.get("authorAssociation") in INSIDER and not is_me(c)]
                           + [ts(r["submittedAt"]) for r in reviews if r.get("authorAssociation") in INSIDER and not is_me(r)])]
    if not todo:
        if p.get("reviewDecision") == "APPROVED" or any(r["state"] == "APPROVED" and r.get("authorAssociation") in INSIDER for r in last.values()):
            waiting.append("Approved: a maintainer still has to merge it")
        elif not asked:
            waiting.append("Waiting for a review%s" % ("" if insider else ", no maintainer has replied yet"))
        quiet = days_ago(max([spoke] + [t for t, _ in others]))
        if quiet >= QUIET_DAYS and not held:
            notes.append("Nobody has said anything for %d days: one polite comment is fine" % quiet)
    return {"repo": p["repository"]["nameWithOwner"], "number": p["number"], "title": p.get("title") or "", "url": p.get("url"), "draft": bool(p.get("isDraft")),
            "opened_days": int(days_ago(p["createdAt"])), "checks": check_summary(checks),
            "your_move": bool(todo), "todo": todo, "waiting": waiting, "notes": notes}


def fetch_open(gh, login):
    q = mine_query(login, "is:open sort:updated-desc")
    d = gh.graphql(OPEN_Q, {"q": q}, use_cache=False)
    if not d:  # an empty list would read as "you have no open PRs"
        sys.exit("GitHub didn't answer, so the state of your PRs is unknown. Try again in a minute.")
    found = (d.get("search") or {}).get("nodes") or []
    if any(p.get("mergeable") == "UNKNOWN" for p in found):  # GitHub works this out when first asked
        time.sleep(4)
        again = gh.graphql(OPEN_Q, {"q": q}, use_cache=False)
        found = ((again or {}).get("search") or {}).get("nodes") or found
    return found


def cmd_status(a):
    gh = client(a)
    login = whoami(gh, a.run, a.user)
    if not login:
        sys.exit("Whose PRs? Pass --user LOGIN, or log in with `gh auth login`.")
    if not gh.authed:
        sys.exit("`status` needs a GitHub login (`gh auth login`, or a GITHUB_TOKEN without any scopes).")
    prs = []
    for p in fetch_open(gh, login):
        try:
            runs = (gh.get("/repos/%s/actions/runs" % p["repository"]["nameWithOwner"], {"head_sha": p["headRefOid"], "per_page": 100}, use_cache=False) or {}).get("workflow_runs") or []
        except Exception as e:  # Actions turned off, or the fork is gone: the rest of the report still stands
            log("  no workflow runs for", p.get("url"), "-", type(e).__name__)
            runs = []
        prs.append(judge_pr(p, login, runs))
    d = gh.graphql(DONE_Q, {"q": mine_query(login, "is:closed closed:>=%s sort:updated-desc" % day(a.days))}, use_cache=False)
    done = [{"repo": p["repository"]["nameWithOwner"], "number": p["number"], "title": p["title"], "url": p["url"], "merged": bool(p.get("mergedAt")),
             "closed_at": p.get("mergedAt") or p.get("closedAt")} for p in ((d or {}).get("search") or {}).get("nodes") or []]
    per_repo = collections.Counter(p["repo"] for p in prs if not p["draft"])
    full = [waiting_note(n).replace(" here", " in " + r) for r, n in per_repo.most_common() if waiting_note(n)]
    jsave(os.path.join(a.run, "status.json"), {"generated": now().isoformat(), "user": login, "open": prs, "finished": done, "warnings": full})

    yours, theirs = [p for p in prs if p["your_move"]], [p for p in prs if not p["your_move"]]
    print("%s open for @%s: %d need you, %d wait on maintainers" % (count(len(prs), "pull request"), login, len(yours), len(theirs)))
    for title, group in (("YOUR MOVE", yours), ("WAITING ON MAINTAINERS", theirs)):
        if group:
            print("\n" + title)
        for p in group:
            print("  %s#%d  %s" % (p["repo"], p["number"], p["title"][:90]))
            print("    opened %s, checks: %s  %s" % (when_text(p["opened_days"]), p["checks"], p["url"]))
            for mark, lines in (("->", p["todo"]), ("..", p["waiting"]), ("  ", p["notes"])):
                for x in lines:
                    print("    %s %s" % (mark, x))
    if full:
        print("\nTOO MANY IN ONE PLACE")
        for x in full:
            print("  " + x)
    if not d:
        print("\nGitHub didn't answer when asked for your finished PRs, so they are missing here.")
    if done:
        print("\nFINISHED IN THE LAST %d DAYS: %d merged, %d closed without merging" % (a.days, len([x for x in done if x["merged"]]), len([x for x in done if not x["merged"]])))
        for x in done:
            print("  %-6s %s#%d  %s" % ("merged" if x["merged"] else "closed", x["repo"], x["number"], x["title"][:80]))
    print("\nwrote %s (read-only: nothing was posted)" % os.path.join(a.run, "status.json"))
