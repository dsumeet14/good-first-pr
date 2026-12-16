"""The whole flow offline: vet, workbook and drafts on one made-up repo. Also the promises about privacy and about only reading."""
import argparse
import contextlib
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helpers import PROFILE, SCRIPTS, at, issue, person
import core
import gh_client
import repo_health
import user_profile
import vet


def run_script(name, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *args], capture_output=True, text=True, encoding="utf-8")


class FakeGitHub:
    """Just enough of GitHub for one repo with two issues."""
    authed, calls = True, {}

    def __init__(self, my_prs=0):
        self.my_prs = my_prs

    def get(self, path, params=None, **k):
        if path == "/repos/acme/app":
            return {"full_name": "acme/app", "html_url": "https://github.com/acme/app", "stargazers_count": 5000, "language": "Python", "default_branch": "main",
                    "pushed_at": at(1), "size": 1000, "owner": {"type": "Organization"}}
        if path == "/repos/acme/secret":
            return {"full_name": "acme/secret", "stargazers_count": 9999, "language": "Python", "pushed_at": at(1), "private": True}
        if path.endswith("/languages"):
            return {"Python": 1000}
        if path.endswith("/contents/"):
            return [{"name": "CONTRIBUTING.md", "path": "CONTRIBUTING.md"}, {"name": "pyproject.toml", "path": "pyproject.toml"}]
        return None

    def get_raw_file(self, owner, repo, path):
        return "You can have at most 2 open PRs at a time." if path == "CONTRIBUTING.md" else None

    def search_issues(self, q, **k):
        return [{"repository_url": "https://api.github.com/repos/acme/app"}] * self.my_prs

    def graphql(self, query, variables=None, **k):
        if "repository(owner" in query:
            return {"repository": {"i7": issue(), "i8": issue(number=8, state="CLOSED", url="https://github.com/acme/app/issues/8")}}
        if "reviews(first: 8)" in query:  # the sample of recent PRs
            nodes = [{"number": i, "createdAt": at(40 + i), "mergedAt": at(38 + i), "state": "MERGED", "authorAssociation": "CONTRIBUTOR", "author": person("dev%d" % i)} for i in range(5)]
            return {"search": {"issueCount": 5, "nodes": nodes}}
        return None


class Offline(unittest.TestCase):
    def vet(self, my_prs=0):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run = tmp.name
        found = [{"repo": r, "number": n, "title": "Crash", "url": "https://github.com/%s/issues/%d" % (r, n), "found_via": ["test"], "created_at": at(30), "updated_at": at(5)}
                 for r, n in (("acme/app", 7), ("acme/app", 8), ("acme/secret", 1))]
        for name, doc in (("profile.json", dict(PROFILE, github="me")), ("discover_labels.json", {"candidates": found})):
            with open(os.path.join(run, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        out = io.StringIO()
        with mock.patch.object(vet, "client", lambda a: FakeGitHub(my_prs)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            vet.cmd_vet(argparse.Namespace(run=run, max_repos=10, per_repo=5, workers=1, verbose=False))
        with open(os.path.join(run, "vetted.json"), encoding="utf-8") as f:
            return run, json.load(f), out.getvalue()

    def test_vet_then_drafts(self):
        run, doc, _ = self.vet()
        self.assertEqual([r["key"] for r in doc["ranked"]], ["acme/app#7"])
        reasons = {s["key"]: s["reason"] for s in doc["skipped"]}
        self.assertEqual(reasons["acme/app#8"], "Issue is closed")
        self.assertIn("Private repo", reasons["acme/secret#1"])
        r = run_script("draft_claims.py", "--run", run, "--today", "2026-12-15")  # no workbook needed, as in a quick run
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(run, "claims", "acme-app-7.md"), encoding="utf-8") as f:
            draft = f.read()
        self.assertIn("## Before you open the PR", draft)
        self.assertIn("Without the fix, the new test fails", draft)
        self.assertIn("the repo allows 2 open at once", draft)

    def test_a_question_to_the_claimer_is_asked_once(self):
        run, doc, _ = self.vet()
        claim = {"claim_reasons": ["stale claim"], "claims": [{"by": "eager", "days_ago": 60, "insider": False}]}
        for ask, opener in (("Is it still wanted?", "Hi @eager, are you still working on this?"), ("@eager, can I take the rest?", "Hi! I'd be glad to pick this up.")):
            doc["ranked"][0].update(claim, ask=ask)
            with open(os.path.join(run, "vetted.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f)
            run_script("draft_claims.py", "--run", run)
            with open(os.path.join(run, "claims", "acme-app-7.md"), encoding="utf-8") as f:
                self.assertIn(opener, f.read())

    def test_warned_when_the_repo_limit_is_reached(self):
        _, doc, printed = self.vet(my_prs=2)
        self.assertIn("Your PRs waiting", doc["ranked"][0]["labels"])
        self.assertIn("You already have 2 open PRs in acme/app (the repo allows 2)", printed)

    def test_quick_skips_the_repo_checks_when_nothing_is_free(self):
        gh, judge = FakeGitHub(), mock.MagicMock()
        judge.issue.side_effect = lambda c, node, h: {"key": "acme/app#%d" % c["number"], "repo": "acme/app", "skip_reason": None if c["number"] == 7 else "Issue is closed", "landability_pct": 80, "score": 60}
        judge.health.return_value = {"repo": "acme/app"}
        taken, free = {"number": 8}, {"number": 7}
        h, rows = vet.check_repo(gh, "acme/app", [taken], judge, issues_first=True)
        self.assertEqual((h, judge.health.call_count, rows[0]["landability_pct"]), (None, 0, None))
        health, rows, left = vet.run_checks(gh, [("acme/app", [free]), ("acme/app2", [free]), ("acme/app3", [free])], judge, 1, enough=1)
        self.assertEqual((len(rows), len(left)), (2, 1))  # stops after the batch that gave enough

    def test_an_old_workbook_does_not_hide_a_new_run(self):
        run, _, _ = self.vet()
        final = os.path.join(run, "final.json")
        with open(final, "w", encoding="utf-8") as f:
            json.dump({"ranked": []}, f)
        os.utime(final, (1, 1))
        self.assertIn("wrote 1 claim drafts", run_script("draft_claims.py", "--run", run).stdout)


class ClosedRepos(unittest.TestCase):
    def drop(self, **info):
        base = {"full_name": "acme/app", "stargazers_count": 5000, "pushed_at": at(1), "has_pull_requests": True, "pull_request_creation_policy": "all"}
        return vet.drop_repo(dict(base, **info), {}, dict(PROFILE, min_stars=500, dep_min_stars=200), set())

    def test_github_settings_that_block_outsiders(self):
        self.assertIsNone(self.drop())
        self.assertIn("only collaborators", self.drop(pull_request_creation_policy="collaborators_only"))
        self.assertIn("turned off", self.drop(has_pull_requests=False))
        self.assertIsNone(self.drop(pull_request_creation_policy="collaborators_only", permissions={"push": True}))  # you are one of them


class TimedOut(unittest.TestCase):
    """GitHub sometimes gives up on a big search. The numbers must say so instead of quietly using what's left."""

    def sample(self, fails):
        gh, asked = mock.Mock(authed=True), []

        def graphql(query, variables, **k):
            lo, hi = variables["q"].split("created:")[1].split(" ")[0].split("..")
            asked.append((lo, hi))
            return None if fails(lo, hi) else {"search": {"issueCount": 1, "nodes": [{"number": len(asked)}]}}
        gh.graphql = graphql
        prs, _, total, gap = repo_health.sample_items(gh, "acme/app")
        return len(prs), total, gap, asked

    def test_a_window_is_retried_in_two_halves(self):
        first = (core.day(90), core.day(60))
        n, total, gap, asked = self.sample(lambda lo, hi: (lo, hi) == first)
        self.assertEqual((4, 4, 0), (n, total, gap))
        self.assertEqual([(core.day(90), core.day(75)), (core.day(74), core.day(60))], asked[1:3])

    def test_days_that_stay_unread_are_counted(self):
        self.assertEqual((2, 2, 31), self.sample(lambda lo, hi: lo >= core.day(90) and hi <= core.day(60))[:3])


class Client(unittest.TestCase):
    def test_a_connection_cut_halfway_is_retried(self):
        class Reply(io.BytesIO):
            headers = {}

            def __init__(self, body, broken=False):
                super().__init__(body)
                self.broken = broken

            def read(self, *a):
                if self.broken:
                    raise http.client.IncompleteRead(b"{", 40)
                return super().read(*a)
        replies = [Reply(b"", broken=True), Reply(b'{"ok": true}')]
        with mock.patch("urllib.request.urlopen", lambda *a, **k: replies.pop(0)), mock.patch("time.sleep"):
            self.assertEqual(gh_client.GitHub(token="x").get("/rate_limit", use_cache=False), {"ok": True})


class Promises(unittest.TestCase):
    def test_every_search_is_public_only(self):
        gh = gh_client.GitHub(token="x")
        asked = []
        with mock.patch.object(gh, "get", lambda path, params=None, **k: asked.append(params["q"])):
            gh.search_issues("is:pr author:me is:merged")
            gh.search_repos("language:Python is:public")
        self.assertEqual(asked, ["is:pr author:me is:merged is:public", "language:Python is:public"])

    def test_profile_never_asks_for_private_prs(self):
        gh, asked = mock.MagicMock(authed=True, calls={}), []
        gh.pages.return_value = []
        gh.search_issues.side_effect = lambda q, **k: asked.append(q) or []
        with tempfile.TemporaryDirectory() as run, mock.patch.object(user_profile, "client", lambda a: gh), contextlib.redirect_stdout(io.StringIO()):
            user_profile.cmd_profile(argparse.Namespace(run=run, user="me", max_repos=5))
        self.assertIn("is:public", asked[0].split())

    def test_scripts_only_read(self):
        for name in sorted(os.listdir(SCRIPTS)):
            if name.endswith(".py"):
                with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
                    text = f.read()
                self.assertIsNone(re.search(r"\bmutation\b\s*[({]|[\"'](PUT|PATCH|DELETE)[\"']", text), name)
                posts = re.findall(r"[\"']POST[\"'], ([^,)]+)", text)
                self.assertTrue(all("/graphql" in p for p in posts), (name, posts))

    def test_every_command_is_documented(self):
        r = run_script("scout.py", "--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(os.path.dirname(SCRIPTS), "SKILL.md"), encoding="utf-8") as f:
            skill = f.read()
        for cmd in ("profile", "discover", "vet", "quick", "thread", "status", "outcomes", "rate"):
            self.assertRegex(r.stdout, r"(?m)^  %s\b" % cmd)
            self.assertIn("`%s`" % cmd, skill)


if __name__ == "__main__":
    unittest.main()
