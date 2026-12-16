#!/usr/bin/env python3
"""Do the Landability points match what really happened? Checks them against outside PRs that were already opened.

Usage: python tools/backtest.py --run <run_dir> [--issues]        (needs a GitHub token, and a run made with
       `scout.py vet --all-repos`, so that repos with nothing free count too)

1. Repos: takes the outside PRs opened 30-90 days ago in each vetted repo, and asks how well each repo measure predicts the
   share of the next PRs (opened 7-30 days ago) that were merged.
2. Issues (--issues): for outside PRs that close an issue, rebuilds the issue as it was when the PR was opened (later comments
   removed) and compares how often PRs with and without each signal were merged, inside the same repo.

Read-only. Results are written to <run>/backtest.json. Limits: labels are read as they are today, not as they were, and only
issues somebody opened a PR for can be judged.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "good-first-pr", "scripts"))
import core  # noqa: E402
from common import utf8_output  # noqa: E402
from gh_client import log  # noqa: E402
from issue_facts import read_issue  # noqa: E402
from repo_health import merge_speed, outside_only, sample_items, sort_outcomes  # noqa: E402
from rules import WELCOME_LABEL  # noqa: E402
from scoring import Verdict, land_readiness, land_repo_record, land_thread  # noqa: E402

LINKED_Q = """
query($q:String!) {
  search(query:$q, type:ISSUE, first:40) {
    nodes {
      ... on PullRequest {
        number createdAt closedAt mergedAt state authorAssociation author { login __typename }
        comments(first: 5) { nodes { author { login __typename } authorAssociation createdAt body } }
        lastComments: comments(last: 3) { nodes { author { login __typename } authorAssociation body } }
        closingIssuesReferences(first: 1) {
          nodes {
            number title body state createdAt authorAssociation author { login __typename } repository { nameWithOwner }
            labels(first: 20) { nodes { name } }
            comments(first: 40) { nodes { author { login __typename } authorAssociation createdAt body } }
          }
        }
      }
    }
  }
}"""


def ranks(x):
    s, r, i = sorted(range(len(x)), key=lambda k: x[k]), [0.0] * len(x), 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and x[s[j + 1]] == x[s[i]]:
            j += 1
        for k in range(i, j + 1):
            r[s[k]] = (i + j) / 2.0
        i = j + 1
    return r


def rank_corr(x, y):
    """Spearman correlation: 0 means no link, 1 means the order matches perfectly."""
    a, b = ranks(x), ranks(y)
    ma, mb = st.mean(a), st.mean(b)
    top = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    bottom = (sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b)) ** 0.5
    return round(top / bottom, 2) if bottom else None


def age(p):
    return core.days_ago(p["createdAt"])


def repo_rows(gh, repos):
    rows = []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for full, (prs, *_) in zip(repos, ex.map(lambda r: sample_items(gh, r), repos)):
            outside, _ = outside_only(prs)
            before, after = sort_outcomes([p for p in outside if age(p) >= 30]), [p for p in outside if age(p) < 30]
            merged, closed, still = (len(before[k]) for k in ("merged", "closed", "open"))
            if merged + closed < 3 or merged + closed + still < 5 or len(after) < 4:
                continue
            h = {"merged": merged, "closed_unmerged": closed, "merge_rate": merged / float(merged + closed), "merged_people": 9}
            h.update(merge_speed(before))
            v = Verdict()
            land_repo_record(v, h)
            rows.append({"repo": full, "merge_rate": h["merge_rate"], "still_open": -(h["still_open_pct"] or 0), "days_to_merge": -(h["merge_median_days"] or 0),
                         "days_n": h["merge_days_n"], "points": v.land, "next": len([p for p in after if p.get("mergedAt")]) / float(len(after)), "next_n": len(after)})
    return rows


def report_repos(rows):
    y = [r["next"] for r in rows]
    print("\nREPOS: %d repos. How well does each measure, taken from PRs opened 30-90 days ago, rank the share of the next PRs merged?" % len(rows))
    out = {"repos": len(rows), "merge_rate": rank_corr([r["merge_rate"] for r in rows], y), "still_open": rank_corr([r["still_open"] for r in rows], y),
           "points": rank_corr([r["points"] for r in rows], y)}
    timed = [r for r in rows if r["days_n"] >= 3]
    out["days_to_merge"] = rank_corr([r["days_to_merge"] for r in timed], [r["next"] for r in timed])
    for k, label in (("merge_rate", "merge rate of decided PRs"), ("still_open", "share still open (fewer is better)"),
                     ("days_to_merge", "median days to merge (fewer is better)"), ("points", "the repo part of Landability")):
        print("  %-42s %s" % (label, out[k]))
    for lo, hi in ((0, 10), (10, 25), (25, 50), (50, 101)):
        g = [r for r in rows if lo <= -r["still_open"] < hi]
        if g:
            print("  %3d-%d%% still open: %2d repos, %d%% of the next PRs merged" % (lo, min(hi, 100), len(g), round(100 * sum(r["next"] * r["next_n"] for r in g) / sum(r["next_n"] for r in g))))
    return out


def signals(f):
    human = f.welcome and not f.welcome["auto"]
    return {
        "maintainer invited a PR": bool(human), "good-first-issue or help-wanted label": not human and any(WELCOME_LABEL.search(x) for x in f.labels),
        "maintainer opened it": f.insider_issue, "maintainer confirmed it": f.confirmed and not f.insider_issue,
        "no maintainer reply after a week": not f.insider_issue and not f.insiders_spoke and f.age > 7,
        "pushback or needs a decision": bool(f.pushback), "bug without a reproduction": f.repro == "No",
        "someone else claimed it": bool(f.claims), "reporter offered a fix": f.offered and f.age < 60 and not f.mine,
        "1 to 2 years old": 365 < f.age <= 730, "over 2 years old": f.age > 730, "PR within 3 days of the issue": f.age < 3,
    }


def issue_rows(gh, repos):
    def fetch(full):
        out = []
        for lo, hi in ((90, 60), (60, 30)):
            d = gh.graphql(LINKED_Q, {"q": "repo:%s is:pr linked:issue created:%s..%s sort:created-desc" % (full, core.day(lo), core.day(hi))})
            if not d:
                log("  no answer for one window of", full)
            out += [n for n in ((d or {}).get("search") or {}).get("nodes") or [] if n]
        return list({p["number"]: p for p in out}.values())  # the windows share a border day
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        found = list(zip(repos, ex.map(fetch, repos)))
    rows, clock = [], core._now
    for full, prs in found:
        done = sort_outcomes(outside_only(prs)[0])
        for key in ("merged", "closed", "open"):  # closed by automation is about the rule, not the issue
            for p in done[key]:
                issue = next(iter((p.get("closingIssuesReferences") or {}).get("nodes") or []), None)
                if not issue or (issue.get("repository") or {}).get("nameWithOwner", "").lower() != full.lower():
                    continue
                core._now = core.ts(p["createdAt"])  # judge the issue as it stood at that moment
                who = (p.get("author") or {}).get("login")
                seen = [c for c in (issue.get("comments") or {}).get("nodes") or [] if core.ts(c["createdAt"]) < core._now and (c.get("author") or {}).get("login") != who]
                if core.ts(issue["createdAt"]) > core._now:
                    continue  # the issue was filed after the PR
                f = read_issue({"number": issue["number"]}, dict(issue, state="OPEN", comments={"nodes": seen}), full)
                f.mine = f.reporter == who
                v = Verdict()
                land_thread(v, f)
                land_readiness(v, f)
                rows.append({"repo": full, "pr": p["number"], "merged": key == "merged", "signals": signals(f), "points": v.land - 60})
    core._now = clock
    by_repo = {}
    for r in rows:
        by_repo.setdefault(r["repo"], []).append(r)
    for g in by_repo.values():
        for r in g:
            r["usual"] = (sum(x["merged"] for x in g) - r["merged"]) / float(len(g) - 1) if len(g) >= 4 else None
    return [r for r in rows if r["usual"] is not None]


def spread(diffs):
    random.seed(7)
    means = sorted(st.mean(random.choices(diffs, k=len(diffs))) for _ in range(1000))
    return means[25], means[974]


def pick_rate(rows, key=lambda r: r["points"]):
    """How often the points put a merged PR above an unmerged one from the same repo. 50% is a coin flip."""
    by_repo, wins, pairs = {}, 0.0, 0
    for r in rows:
        by_repo.setdefault(r["repo"], ([], []))[0 if r["merged"] else 1].append(key(r))
    for yes, no in by_repo.values():
        for a in yes:
            for b in no:
                wins += 1 if a > b else 0.5 if a == b else 0
                pairs += 1
    return 100.0 * wins / pairs if pairs else None


def report_issues(rows):
    print("\nISSUES: %d outside PRs that close an issue, opened 30-90 days ago in %d repos; %d%% merged." % (
        len(rows), len({r["repo"] for r in rows}), round(100 * st.mean(r["merged"] for r in rows))))
    print("  'vs usual' compares each PR with the merge rate of the other PRs in the same repo. The range is a 95% bootstrap interval.")
    out = {"prs": len(rows), "signals": [], "pick_rate": round(pick_rate(rows), 1)}
    for name in rows[0]["signals"]:
        g = [r for r in rows if r["signals"][name]]
        if len(g) < 10:
            print("  %-42s %4d PRs  too few to say" % (name, len(g)))
            out["signals"].append({"signal": name, "prs": len(g)})
            continue
        d = [r["merged"] - r["usual"] for r in g]
        lo, hi = spread(d)
        verdict = "helps" if lo > 0 else "hurts" if hi < 0 else "no clear effect"
        row = {"signal": name, "prs": len(g), "merged_pct": round(100 * st.mean(r["merged"] for r in g)), "vs_usual": round(100 * st.mean(d)),
               "range": [round(100 * lo), round(100 * hi)], "verdict": verdict}
        out["signals"].append(row)
        print("  %-42s %4d PRs  merged %3d%%  vs usual %+3d points (%+d to %+d)  %s" % (name, len(g), row["merged_pct"], row["vs_usual"], *row["range"], verdict))
    print("  Issue points rank a merged PR above an unmerged one from the same repo %.1f%% of the time (50%% = coin flip)." % out["pick_rate"])
    third = sorted(rows, key=lambda r: r["points"])
    n = len(third) // 3
    for label, g in (("lowest third by issue points", third[:n]), ("middle third", third[n:-n]), ("highest third", third[-n:])):
        print("  %-30s points %+3d to %+3d  merged %d%%  vs usual %+d points" % (label, g[0]["points"], g[-1]["points"], round(100 * st.mean(r["merged"] for r in g)), round(100 * st.mean(r["merged"] - r["usual"] for r in g))))
    return out


def main():
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="good-first-pr-run")
    ap.add_argument("--today")
    ap.add_argument("--issues", action="store_true", help="also test the issue signals (about two GitHub queries per repo)")
    a = ap.parse_args()
    a.verbose = False
    core.set_today(a.today)
    repos = [k for k, h in ((core.jload(os.path.join(a.run, "repos.json"), {}) or {}).get("repos") or {}).items() if not h.get("error")]
    if not repos:
        sys.exit("No repos.json in %s: run scout.py vet first." % a.run)
    gh = core.client(a)
    if not gh.authed:
        sys.exit("The backtest needs a GitHub token (gh auth login).")
    log("checking %d repos" % len(repos))
    result = {"generated": dt.date.today().isoformat(), "as_of": core.now().date().isoformat(), "repos": report_repos(repo_rows(gh, repos))}
    if a.issues:
        result["issues"] = report_issues(issue_rows(gh, repos))
    core.jsave(os.path.join(a.run, "backtest.json"), result)
    print("\nwrote", os.path.join(a.run, "backtest.json"), "| calls", gh.calls)


if __name__ == "__main__":
    main()
