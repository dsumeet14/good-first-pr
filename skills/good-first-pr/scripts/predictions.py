"""Were the Landability scores right? build_workbook.py notes every score, and `scout.py outcomes` checks what happened since.

It counts pull requests by any outside contributor, not only the user's, so there is something to learn even from issues the
user never picked. Everything stays in <run>/predictions.json and <run>/outcomes.json on this computer.
"""
import os
import statistics

from core import INSIDER, client, days_ago, jload, jsave, now, ts
from my_prs import count, whoami
from rules import is_bot

BANDS = ((75, 101, "75 and up"), (60, 75, "60 to 74"), (40, 60, "40 to 59"), (0, 40, "under 40"))
ENOUGH = 5  # fewer decided PRs than this says nothing about a score

PR_BITS = "number state url createdAt mergedAt author { login __typename } authorAssociation repository { nameWithOwner }"
ISSUE_BITS = """
  number state
  closedByPullRequestsReferences(first: 10, includeClosedPrs: true) { nodes { __typename %s } }
  timelineItems(last: 50, itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT]) {
    nodes {
      __typename
      ... on CrossReferencedEvent { willCloseTarget source { __typename ... on PullRequest { %s } } }
      ... on ConnectedEvent { subject { __typename ... on PullRequest { %s } } }
    }
  }""" % (PR_BITS, PR_BITS, PR_BITS)


def record(run, ranked, repos):
    """Adds today's scores. The first score for an issue is kept, because a later one may already know how it ended.
    Scores from the same day are replaced: reviewers correct them while the workbook is being built."""
    path, today = os.path.join(run, "predictions.json"), now().date().isoformat()
    old = {p["key"].lower(): p for p in jload(path, []) or []}
    for rank, r in enumerate(ranked, 1):
        k = r["key"].lower()
        if k in old and old[k]["date"] != today:
            continue
        h = repos.get(r["repo"], {})
        old[k] = {"key": r["key"], "date": today, "rank": rank, "score": r["score"], "fit": r["fit_pct"], "landability": r["landability_pct"],
                  "reviewed": bool(r.get("reviewed")), "merge_rate": h.get("merge_rate"), "still_open_pct": h.get("still_open_pct"),
                  "invited": bool((r.get("maintainer_welcome") or {}).get("by")), "labels": r.get("labels", [])}
    jsave(path, sorted(old.values(), key=lambda p: (p["date"], p["rank"])))
    return len(old)


def fixing_prs(issue, full):
    """Same-repo PRs that say they close this issue, once each."""
    found = {p["number"]: p for p in (issue.get("closedByPullRequestsReferences") or {}).get("nodes") or [] if p.get("number")}
    for t in (issue.get("timelineItems") or {}).get("nodes") or []:
        p = t.get("subject") or (t.get("source") if t.get("willCloseTarget") else None) or {}
        if p.get("__typename") == "PullRequest" and p.get("number"):
            found.setdefault(p["number"], p)
    return [p for p in found.values() if ((p.get("repository") or {}).get("nameWithOwner") or full).lower() == full.lower()]


def judge(prediction, issue, me=None):
    """What happened to one issue after it was scored. Only PRs opened since then count."""
    full = prediction["key"].split("#")[0]
    prs = [p for p in fixing_prs(issue, full) if p["createdAt"][:10] >= prediction["date"]]
    mine = [p for p in prs if me and ((p.get("author") or {}).get("login") or "").lower() == me.lower()]
    outside = mine or [p for p in prs if p.get("authorAssociation") not in INSIDER and not is_bot(p.get("author"))]
    for state, word in (("MERGED", "merged"), ("OPEN", "waiting"), ("CLOSED", "closed")):
        hit = next((p for p in outside if p["state"] == state), None)
        if hit:
            days = round((ts(hit["mergedAt"]) - ts(hit["createdAt"])).total_seconds() / 86400, 1) if state == "MERGED" and hit.get("mergedAt") else None
            return {"result": word, "pr": hit["number"], "url": hit["url"], "yours": bool(mine), "days_to_merge": days}
    if any(p["state"] == "MERGED" for p in prs):
        return {"result": "fixed by the team", "yours": False}
    return {"result": "closed without a PR" if issue.get("state") == "CLOSED" else "no PR yet", "yours": False}


def fetch(gh, keys):
    """{key: issue} with the PRs that close it, 20 issues per query."""
    by_repo, out = {}, {}
    for k in keys:
        full, n = k.split("#")
        by_repo.setdefault(full, []).append(int(n))
    for full, nums in by_repo.items():
        owner, name = full.split("/")
        for i in range(0, len(nums), 20):
            body = "\n".join("i%d: issue(number: %d) { %s }" % (n, n, ISSUE_BITS) for n in nums[i:i + 20])
            d = gh.graphql("query($o:String!, $n:String!) { repository(owner:$o, name:$n) { %s } }" % body, {"o": owner, "n": name}, max_age_hours=1)
            repo = (d or {}).get("repository") or {}
            out.update({"%s#%d" % (full, n): repo["i%d" % n] for n in nums[i:i + 20] if repo.get("i%d" % n)})
    return out


def by_band(rows):
    table = []
    for lo, hi, label in BANDS:
        g = [r for r in rows if lo <= r["landability"] < hi]
        decided = [r for r in g if r["result"] in ("merged", "closed")]
        merged = [r for r in decided if r["result"] == "merged"]
        table.append({"band": label, "issues": len(g), "average": round(statistics.mean(r["landability"] for r in g)) if g else None, "decided": len(decided),
                      "merged": len(merged), "merged_pct": round(100.0 * len(merged) / len(decided)) if len(decided) >= ENOUGH else None,
                      "waiting": len([r for r in g if r["result"] == "waiting"])})
    return table


def cmd_outcomes(a):
    gh = client(a)
    made = jload(os.path.join(a.run, "predictions.json"), []) or []
    if not made:
        print("No predictions in %s yet. build_workbook.py notes them each time it builds a workbook." % a.run)
        return
    if not gh.authed:
        print("`outcomes` needs a GitHub login (`gh auth login`).")
        return
    me, issues = whoami(gh, a.run, a.user), fetch(gh, [p["key"] for p in made])
    rows = [dict(p, **judge(p, issues[p["key"]], me)) for p in made if p["key"] in issues]
    table = by_band(rows)
    jsave(os.path.join(a.run, "outcomes.json"), {"generated": now().isoformat(), "issues": rows, "bands": table})
    oldest = max(days_ago(p["date"] + "T00:00:00Z") for p in made)
    print("%s scored since %s (%d days ago)\n" % (count(len(rows), "issue"), min(p["date"] for p in made), oldest))
    print("  %-12s %7s %12s %9s %9s   %s" % ("Landability", "issues", "PRs decided", "merged", "waiting", "merged share"))
    for b in table:
        if b["issues"]:
            print("  %-12s %7d %12d %9d %9d   %s" % (b["band"], b["issues"], b["decided"], b["merged"], b["waiting"],
                                                   "%d%% (average score %d)" % (b["merged_pct"], b["average"]) if b["merged_pct"] is not None else "too few to say"))
    if len(rows) < len(made):
        print("\n%s could not be read (deleted, moved, or GitHub didn't answer) and left out." % count(len(made) - len(rows), "issue"))
    yours = [r for r in rows if r["yours"]]
    if yours:
        print("\nYour PRs")
        for r in yours:
            print("  %-8s %s  landability %d%s" % (r["result"], r["url"], r["landability"], "  in %s days" % r["days_to_merge"] if r["days_to_merge"] is not None else ""))
    if sum(b["decided"] for b in table) < ENOUGH:
        print("\nToo early to judge the scores: come back in a couple of weeks. PRs that close an issue by outside contributors count, not only yours.")
    print("\nwrote", os.path.join(a.run, "outcomes.json"))
