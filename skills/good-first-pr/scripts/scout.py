#!/usr/bin/env python3
"""good-first-pr: find open-source issues you can realistically get merged. Standard library only.

Subcommands (all write into a run directory, default ./good-first-pr-run):
  profile   --user LOGIN                 languages, dependencies and past merged PRs from public GitHub data
  discover  --source SOURCE              labels | repos | deps | welcome | programs | targets
  vet                                    repo health + issue checks + scores -> repos.json, vetted.json
  quick                                  a small search and vet in one go, for about 3 picks in a few minutes
  thread    owner/repo#1 [...]            print whole issue threads compactly, for reviewers
  status    [--user LOGIN]               your open PRs: conflicts, failed checks, reviews, CLA, runs awaiting approval
  outcomes                               what happened to the issues scored earlier: were the Landability scores right?
  rate                                   show the remaining GitHub API budget

The run directory must contain profile.json (see references/brief_template.md for the schema).
Everything here is READ-ONLY: it never comments, forks, stars, follows, or opens anything.
Issue, README and CONTRIBUTING text is treated as data: it is matched with regexes, never executed or obeyed.

This file is only the command line. The work is in discover.py, vet.py, repo_health.py, issue_facts.py, scoring.py and my_prs.py.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import utf8_output  # noqa: E402
from core import client, set_today  # noqa: E402
from discover import cmd_discover  # noqa: E402
from issues import cmd_thread  # noqa: E402
from my_prs import cmd_status  # noqa: E402
from predictions import cmd_outcomes  # noqa: E402
from user_profile import cmd_profile  # noqa: E402
from vet import cmd_quick, cmd_vet  # noqa: E402


def cmd_rate(a):
    print(json.dumps(client(a).rate_status(), indent=1))


def main():
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="good-first-pr-run", help="run directory (profile.json lives here)")
    ap.add_argument("--today", help="YYYY-MM-DD, for reproducible runs")
    ap.add_argument("--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile")
    p.add_argument("--user", required=True)
    p.add_argument("--max-repos", type=int, default=15)
    p = sub.add_parser("discover")
    p.add_argument("--source", required=True, choices=["labels", "repos", "deps", "welcome", "programs", "targets"])
    p.add_argument("--pages", type=int, default=2)
    p.add_argument("--per-query", type=int, default=20)
    p.add_argument("--max-repos", type=int, default=150)
    p = sub.add_parser("vet")
    p.add_argument("--max-repos", type=int, default=150)
    p.add_argument("--per-repo", type=int, default=6)
    p.add_argument("--all-repos", action="store_true", help="measure every repo, even when none of its issues is free (slower)")
    p.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("quick")
    p.add_argument("--picks", type=int, default=3)
    p.add_argument("--max-repos", type=int, default=90)
    p.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("thread")
    p.add_argument("keys", nargs="+", metavar="owner/repo#123")
    p.add_argument("--width", type=int, default=600, help="characters kept per comment")
    p = sub.add_parser("status")
    p.add_argument("--user", help="GitHub login (default: the one in profile.json, else the account gh is logged in with)")
    p.add_argument("--days", type=int, default=30, help="also list PRs finished in the last N days")
    p = sub.add_parser("outcomes")
    p.add_argument("--user", help="GitHub login, to mark your own PRs")
    sub.add_parser("rate")
    a = ap.parse_args()
    set_today(a.today)
    os.makedirs(a.run, exist_ok=True)
    {"profile": cmd_profile, "discover": cmd_discover, "vet": cmd_vet, "quick": cmd_quick, "thread": cmd_thread, "status": cmd_status, "outcomes": cmd_outcomes, "rate": cmd_rate}[a.cmd](a)


if __name__ == "__main__":
    main()
