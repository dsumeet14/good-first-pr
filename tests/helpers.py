"""Fake GitHub data for the offline tests. Every name here is made up."""
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "good-first-pr", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import core  # noqa: E402

TODAY = "2026-12-15"
core.set_today(TODAY)


def at(days_ago, hours=0):
    """An ISO time `days_ago` days before the fake today (noon)."""
    return (core.now() - dt.timedelta(days=days_ago, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def person(login, kind="User"):
    return {"login": login, "__typename": kind}


def comment(login, days_ago, body, role="NONE", kind="User"):
    return {"author": person(login, kind), "authorAssociation": role, "createdAt": at(days_ago), "body": body}


def issue(**over):
    """A healthy bug report: 30 days old, reproducible, nobody on it."""
    n = {"number": 7, "title": "Crash when saving an empty form", "url": "https://github.com/acme/app/issues/7", "state": "OPEN", "createdAt": at(30), "updatedAt": at(5),
         "author": person("reporter"), "authorAssociation": "NONE", "body": "Steps to reproduce:\n1. Open the form\n2. Save\n```\nTypeError in form.py\n```",
         "labels": {"nodes": [{"name": "bug"}]}, "assignees": {"nodes": []}, "comments": {"totalCount": 0, "nodes": []},
         "closedByPullRequestsReferences": {"nodes": []}, "timelineItems": {"nodes": []}}
    n.update(over)
    return n


def health(**over):
    """A repo that merges outsiders quickly."""
    h = {"repo": "acme/app", "language": "Python", "stars": 5000, "merge_rate": 0.8, "merged": 16, "closed_unmerged": 4, "merged_people": 12,
         "ttfr_median_h": 20, "answered_7d_pct": 90, "still_open_pct": 5, "merge_median_days": 2.0, "accepts_outside": "Yes", "ai_policy": "None found",
         "cla": "None found", "disk_estimate_gb": 1, "field_notes": [], "default_branch": "main"}
    h.update(over)
    return h


PROFILE = {"languages": {"Python": "strong"}, "keywords": ["forms"], "uses_ai": True, "os": "linux", "goal": "resume", "hours_per_week": 6, "disk_budget_gb": 20,
           "avoid_repos": [], "target_repos": [], "past_contrib_repos": []}


def pr(**over):
    """An open PR by @me, pushed 3 days ago, checks green, nobody has replied."""
    p = {"number": 12, "title": "Fix crash on empty form", "url": "https://github.com/acme/app/pull/12", "isDraft": False, "createdAt": at(4), "updatedAt": at(3),
         "mergeable": "MERGEABLE", "reviewDecision": "REVIEW_REQUIRED", "headRefOid": "abc", "baseRefName": "main", "author": person("me"),
         "repository": {"nameWithOwner": "acme/app"}, "labels": {"nodes": []}, "comments": {"nodes": []}, "reviews": {"nodes": []}, "reviewThreads": {"nodes": []},
         "commits": {"nodes": [{"commit": {"committedDate": at(3), "statusCheckRollup": {"contexts": {"nodes": [check("tests", "SUCCESS")]}}}}]}}
    p.update(over)
    return p


def check(name, conclusion):
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED", "conclusion": conclusion}


def checks(*pairs):
    return {"nodes": [{"commit": {"committedDate": at(3), "statusCheckRollup": {"contexts": {"nodes": [check(*x) for x in pairs]}}}}]}


def review(login, days_ago, state, role="MEMBER", kind="User"):
    return {"author": person(login, kind), "authorAssociation": role, "state": state, "submittedAt": at(days_ago)}
