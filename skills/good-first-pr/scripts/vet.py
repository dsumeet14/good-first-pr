"""`scout.py vet`: shortlist the candidates, check repos and issues, write repos.json and vetted.json.
`scout.py quick`: a small discovery and vet in one go, for about three picks."""
import argparse
import concurrent.futures as cf
import glob
import os
import sys
import time

from core import REF, client, days_ago, jload, jsave, load_profile, now
from discover import cmd_discover, load_program_data
from gh_client import RateLimited, log
from issues import fetch_issue_rest, fetch_issues_graphql
from my_prs import open_pr_counts, waiting_note
from repo_health import repo_health
from scoring import prelim, score_issue

GOOD_ODDS = 50  # landability a quick pick needs


def load_candidates(run):
    """Everything discovery found, once per issue, plus the issues reviewers approved or rejected in an earlier pass."""
    cands = {}
    for f in sorted(glob.glob(os.path.join(run, "discover_*.json"))):
        for c in (jload(f, {}) or {}).get("candidates", []):
            k = "%s#%s" % (c["repo"].lower(), c["number"])
            if k in cands:
                cands[k]["found_via"] = sorted(set(cands[k]["found_via"]) | set(c["found_via"]))
            else:
                cands[k] = c
    approved, rejected = set(), {}
    for f in sorted(glob.glob(os.path.join(run, "review_*.json"))):
        for o in jload(f, []) or []:
            if isinstance(o, dict) and o.get("key") and "#" in o["key"]:
                k = o["key"].lower()
                if o.get("skip_reason"):
                    rejected[k] = o["skip_reason"]
                    approved.discard(k)
                else:
                    approved.add(k)
                    rejected.pop(k, None)
                    if k not in cands:  # picked by hand, or no longer returned by discovery
                        cands[k] = {"repo": o["key"].split("#")[0], "number": int(o["key"].split("#")[1]), "title": o.get("title", ""),
                                    "url": "https://github.com/%s/issues/%s" % tuple(o["key"].split("#")), "found_via": ["reviewer pick"]}
    return cands, approved, rejected


def skip_row(key, repo, c, reason, stage=None):
    row = {"key": key, "repo": repo, "title": c.get("title"), "url": c.get("url"), "reason": reason, "detail": "", "found_via": c.get("found_via")}
    if stage:
        row["stage"] = stage
    return row


def drop_repo(info, c, profile, dep_repos):
    """Why a whole repo isn't worth checking, or None."""
    name = info["full_name"].lower()
    known = name in dep_repos or c.get("dep") or name in {t.lower() for t in profile["target_repos"]}
    floor = profile["dep_min_stars"] if known else profile["min_stars"]
    if info.get("private"):
        return "Private repo (only public data is read)"
    if info.get("archived"):
        return "Repo archived"
    if not (info.get("permissions") or {}).get("push"):  # a setting on GitHub, not a policy somebody wrote down
        if info.get("has_pull_requests") is False:
            return "Pull requests are turned off in this repo"
        if info.get("pull_request_creation_policy") == "collaborators_only":
            return "GitHub blocks PRs from outsiders here (only collaborators can open one)"
    if (info.get("stargazers_count") or 0) < floor:
        return "Below star floor (%d < %d)" % (info.get("stargazers_count") or 0, floor)
    if name in {r.lower() for r in profile["avoid_repos"]}:
        return "On your avoid list"
    if days_ago(info.get("pushed_at")) and days_ago(info.get("pushed_at")) > 120:
        return "Repo inactive (no push in %dd)" % days_ago(info["pushed_at"])
    return None


def shortlist(gh, a, cands, approved, rejected, profile, dep_repos):
    """Cheap first pass: repo info only. Returns ([(repo, issues to check)], skipped rows)."""
    repos = sorted({c["repo"] for c in cands.values()})
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        infos = {r.lower(): info for r, info in zip(repos, ex.map(lambda r: gh.get("/repos/%s" % r), repos))}
    skipped, by_repo = [], {}
    for k, c in cands.items():
        info = infos.get(c["repo"].lower())
        if not info:
            skipped.append(skip_row(k, c["repo"], c, "Repo not found"))
            continue
        reason = drop_repo(info, c, profile, dep_repos)
        if reason:
            skipped.append(skip_row(k, info["full_name"], c, reason, "prefilter"))
            continue
        c["_pre"] = prelim(c, info, profile, dep_repos)
        by_repo.setdefault(info["full_name"], []).append(c)
    # keep the most promising repos/issues within the API budget; issues a reviewer approved always stay in
    # (a rejected issue keeps its slot, so a re-run doesn't swap in another one nobody has read)
    for repo, items in by_repo.items():
        for c in items:
            k = "%s#%s" % (repo, c["number"])
            if k.lower() in approved:
                c["_pre"] += 1000
            elif k.lower() in rejected:
                c["_rejected"] = True
                skipped.append(skip_row(k, repo, c, rejected[k.lower()], "reviewed"))
    ranked = sorted(by_repo.items(), key=lambda kv: -max(x["_pre"] for x in kv[1]))
    if not gh.authed:
        a.max_repos, a.per_repo = min(a.max_repos, 4), min(a.per_repo, 2)

    def over_budget(repo, items, why):
        skipped.extend(skip_row("%s#%s" % (repo, c["number"]), repo, c, why, "budget") for c in items if not c.get("_rejected"))
    for repo, items in ranked[a.max_repos:]:
        over_budget(repo, items, "Not vetted (outside top %d repos by first-pass fit)" % a.max_repos)
    work = []
    for repo, items in ranked[: a.max_repos]:
        items.sort(key=lambda x: -x["_pre"])
        over_budget(repo, items[a.per_repo:], "Not vetted (only top %d issues per repo)" % a.per_repo)
        items = [x for x in items[: a.per_repo] if not x.get("_rejected")]
        if items:
            work.append((repo, items))
    return work, skipped


def check_repo(gh, repo, items, judge, issues_first=False):
    """Repo health plus every shortlisted issue in it. Returns (health, rows).
    issues_first: don't measure the repo when none of its issues is free. One call instead of about eight, and health is None."""
    def unread(c, why):
        return {"key": "%s#%s" % (repo, c["number"]), "repo": repo, "title": c.get("title"), "url": c.get("url"), "skip_reason": why, "found_via": c.get("found_via")}
    try:
        nums = [c["number"] for c in items]
        found = fetch_issues_graphql(gh, repo, nums) if gh.authed else {n: fetch_issue_rest(gh, repo, n) for n in nums}

        def rows(h):
            return [judge.issue(c, found[c["number"]], h) if found.get(c["number"]) else unread(c, "Issue not readable (deleted, transferred or a PR)") for c in items]
        if issues_first:
            early = rows({"repo": repo})
            if all(x["skip_reason"] for x in early):
                return None, [dict(x, landability_pct=None) for x in early]
        h = judge.health(repo)
        return h, rows(h)
    except RateLimited as e:
        log("  rate limit hit on", repo, e)
        why = "Not vetted (GitHub rate limit): run vet again later"
    except Exception as e:  # one odd repo must not end the run
        log("  could not vet", repo, "-", type(e).__name__, e)
        why = "Not vetted (unexpected data from GitHub: %s)" % type(e).__name__
    return {"repo": repo, "error": why}, [unread(c, why) for c in items]


class Judge:
    """What every check needs: the profile, the field notes, the program orgs and the user's own open PRs."""

    def __init__(self, gh, run, profile, dep_repos):
        self.gh, self.dep_repos = gh, dep_repos
        self.notes = jload(os.path.join(REF, "field_notes.json"), {}).get("notes", []) + (jload(os.path.join(run, "field_notes.json"), {}) or {}).get("notes", [])
        self.programs = load_program_data(run)
        self.program_orgs = jload(os.path.join(run, "program_orgs.json"), {}) or {}
        self.login = profile.get("github") or (jload(os.path.join(run, "github_profile.json"), {}) or {}).get("github")
        self.profile = dict(profile, github=self.login)
        self.mine = open_pr_counts(gh, self.login) if self.login else {}

    def health(self, repo):
        h = repo_health(self.gh, repo, self.profile, self.notes)
        h["my_open_prs"] = self.mine.get(h["repo"].lower(), 0) if self.login else None
        return h

    def issue(self, c, node, h):
        return score_issue(c, node, h, self.profile, self.program_orgs, self.programs, self.dep_repos)


def promising(rows):
    """Free issues with a fair chance of a merge, best first, one per repo: a short list shouldn't depend on one team's mood."""
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: -(r.get("score") or 0)):
        if not r.get("skip_reason") and r["landability_pct"] >= GOOD_ODDS and r["repo"] not in seen:
            seen.add(r["repo"])
            out.append(r)
    return out


def run_checks(gh, work, judge, workers, enough=None, all_repos=False):
    """Checks every repo in `work`, issues first unless `all_repos`. With `enough`, stops once that many issues are promising.
    Returns (health by repo, rows, the work that was left)."""
    health, rows, done = {}, [], 0
    step = 2 * workers if enough else max(1, len(work))
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i in range(0, len(work), step):
            for h, out in ex.map(lambda item: check_repo(gh, item[0], item[1], judge, not all_repos), work[i:i + step]):
                if h:
                    health[h["repo"]] = h
                rows += out
                done += 1
                if done % 5 == 0:
                    log("  %d/%d repos done | calls %s" % (done, len(work), gh.calls))
            if enough and len(promising(rows)) >= enough:
                return health, rows, work[i + step:]
    return health, rows, []


def cmd_vet(a):
    gh = client(a)
    profile = load_profile(a.run)
    cands, approved, rejected = load_candidates(a.run)
    if not cands:
        sys.exit("No discover_*.json candidates in %s — run `scout.py discover` first." % a.run)
    dep_repos = {v.lower() for v in (jload(os.path.join(a.run, "deps_resolved.json"), {}) or {}).values() if v}
    log("%d candidate issues across %d repos" % (len(cands), len({c['repo'].lower() for c in cands.values()})))
    work, skipped = shortlist(gh, a, cands, approved, rejected, profile, dep_repos)
    log("vetting %d repos / %d issues (workers=%d, authed=%s)" % (len(work), sum(len(x[1]) for x in work), a.workers, gh.authed))

    judge = Judge(gh, a.run, profile, dep_repos)
    health, results, left = run_checks(gh, work, judge, a.workers, getattr(a, "enough", None), getattr(a, "all_repos", False))
    skipped += [skip_row("%s#%s" % (repo, c["number"]), repo, c, "Not vetted (a quick run stops once it has enough)", "budget") for repo, items in left for c in items]
    failed = [k for k, h in health.items() if h.get("error")]
    if failed:
        log("%s%d of %d repos could not be vetted: %s" % ("WARNING: " if len(failed) > 0.1 * len(work) else "", len(failed), len(work), ", ".join(failed[:8])))
    ranked = sorted([r for r in results if not r.get("skip_reason")], key=lambda r: -r["score"])
    for r in results:
        if r.get("skip_reason"):
            skipped.append({"key": r["key"], "repo": r["repo"], "title": r.get("title"), "url": r.get("url"), "reason": r["skip_reason"],
                            "detail": r.get("risks", ""), "found_via": r.get("found_via"), "stage": "vetted",
                            "fit_pct": r.get("fit_pct"), "landability_pct": r.get("landability_pct")})
    meta = {"generated": now().isoformat(), "authed": gh.authed, "calls": gh.calls, "candidates": len(cands),
            "repos_vetted": len(work) - len(left), "repos_measured": len(health), "issues_vetted": len(results), "ranked": len(ranked), "skipped": len(skipped),
            "profile_name": profile.get("name"), "goal": profile.get("goal"), "quick": bool(getattr(a, "enough", None))}
    jsave(os.path.join(a.run, "repos.json"), {"meta": meta, "repos": health})
    jsave(os.path.join(a.run, "vetted.json"), {"meta": meta, "ranked": ranked, "skipped": skipped})
    print("ranked %d, skipped %d (of %d candidates) | calls %s" % (len(ranked), len(skipped), len(cands), gh.calls))
    for r in ranked[:12]:
        print("  %5.1f  fit %2d  land %2d  %s  %-45s %s" % (r["score"], r["fit_pct"], r["landability_pct"], r["effort"],
                                                          r["key"][:45], " | ".join(r["labels"])))
    for repo, h in health.items():
        note = waiting_note(h.get("my_open_prs") or 0, h.get("pr_limit"))
        if note:
            print("NOTE: " + note.replace(" here", " in " + repo, 1))
    return ranked


def cmd_quick(a):
    """About 20 searches instead of 60. Issues are checked before repos, and it stops once there are three times as many promising
    issues as asked for, because someone still has to read the threads and most won't survive that."""
    t0, profile = time.time(), load_profile(a.run)
    sources = ["repos", "welcome"] + (["deps"] if any((profile.get("dependencies") or {}).values()) else []) + (["targets"] if profile["target_repos"] else [])
    base = {"run": a.run, "verbose": a.verbose, "workers": a.workers}
    for src in sources:
        cmd_discover(argparse.Namespace(source=src, pages=1, per_query=15, max_repos=30 if src == "repos" else 12, languages=2, topics=6, **base))
    picks = promising(cmd_vet(argparse.Namespace(max_repos=a.max_repos, per_repo=4, enough=3 * a.picks, **base)))[: 3 * a.picks]
    print("\n%.1f minutes." % ((time.time() - t0) / 60), end=" ")
    if not picks:
        print("Nothing with fair odds in this small pool. Run the full search: more sources, 150 repos.")
        return
    if len(picks) < a.picks:
        print("Only %d with fair odds in this small pool. The full search checks 150 repos." % len(picks), end=" ")
    print("Read these threads, then keep the best %d:" % min(a.picks, len(picks)))
    print("  scout.py --run %s thread %s" % (a.run, " ".join(r["key"] for r in picks)))
