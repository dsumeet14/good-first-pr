"""`scout.py status` must say whose move it is, and never call a PR healthy because its tests didn't run."""
import unittest
from unittest import mock

from helpers import at, checks, comment, person, pr, review
import my_prs


def judge(runs=(), **over):
    return my_prs.judge_pr(pr(**over), "me", list(runs))


class WhoseMove(unittest.TestCase):
    def test_nothing_wrong_means_waiting(self):
        r = judge()
        self.assertFalse(r["your_move"])
        self.assertEqual(r["waiting"], ["Waiting for a review, no maintainer has replied yet"])

    def test_conflict_is_yours(self):
        self.assertIn("merge conflict with `main`", judge(mergeable="CONFLICTING")["todo"][0])

    def test_failed_check_is_named(self):
        r = judge(commits=checks(("tests", "FAILURE"), ("lint", "SUCCESS"), ("docs", "SKIPPED")))
        self.assertEqual(r["todo"], ["Look at 1 failed check: tests"])
        self.assertEqual(r["checks"], "1 passed, 1 failed, 1 skipped")

    def test_runs_awaiting_approval_are_not_a_pass(self):
        r = judge([{"name": "Build & Test", "conclusion": "action_required", "status": "completed"}, {"name": "CLA", "conclusion": "success"}])
        self.assertFalse(r["your_move"])
        self.assertEqual(r["waiting"][0], "1 workflow run can't start until a maintainer approves: Build & Test")

    def test_unsigned_cla(self):
        self.assertEqual(judge(commits=checks(("license/cla", "FAILURE")))["todo"], ["Sign the contributor agreement (CLA)"])
        asked = comment("cla-assistant", 3, "Thank you! Please sign our Contributor License Agreement.", kind="Bot")
        self.assertIn("Sign the contributor agreement (CLA)", judge(comments={"nodes": [asked]})["todo"])

    def test_signed_cla_is_quiet(self):
        asked = comment("cla-assistant", 3, "Please sign our Contributor License Agreement.", kind="Bot")
        self.assertEqual(judge(comments={"nodes": [asked]}, commits=checks(("license/cla", "SUCCESS")))["todo"], [])

    def test_a_check_that_only_contains_cla_letters(self):
        self.assertEqual(judge(commits=checks(("clang-tidy", "FAILURE")))["todo"], ["Look at 1 failed check: clang-tidy"])


class Conversation(unittest.TestCase):
    def test_changes_requested_before_and_after_a_push(self):
        self.assertIn("Make the changes @boss asked for", judge(reviews={"nodes": [review("boss", 1, "CHANGES_REQUESTED")]})["todo"][0])
        r = judge(reviews={"nodes": [review("boss", 4, "CHANGES_REQUESTED")]})  # pushed 3 days ago, after the review
        self.assertFalse(r["your_move"])
        self.assertIn("another look", r["waiting"][0])

    def test_a_later_approval_replaces_the_request(self):
        r = judge(reviews={"nodes": [review("boss", 2, "CHANGES_REQUESTED"), review("boss", 1, "APPROVED")]}, reviewDecision="APPROVED")
        self.assertEqual((r["todo"], r["waiting"]), ([], ["Approved: a maintainer still has to merge it"]))

    def test_new_comment_needs_an_answer_until_you_give_one(self):
        ask = comment("boss", 2, "Could this break older versions?", "MEMBER")
        self.assertIn("Read and answer @boss", judge(comments={"nodes": [ask]})["todo"][0])
        self.assertEqual(judge(comments={"nodes": [ask, comment("me", 1, "No, checked on 1.0.")]})["todo"], [])

    def test_bots_do_not_need_an_answer(self):
        r = judge(comments={"nodes": [comment("codecov", 1, "Coverage 91%", kind="Bot")]}, reviews={"nodes": [review("copilot-pull-request-reviewer", 1, "COMMENTED", kind="Bot")]})
        self.assertEqual(r["todo"], [])

    def test_quiet_for_two_weeks(self):
        old = checks(("tests", "SUCCESS"))
        old["nodes"][0]["commit"]["committedDate"] = at(20)
        self.assertIn("one polite comment is fine", judge(createdAt=at(21), commits=old)["notes"][0])

    def test_open_review_threads(self):
        def thread(days, login="boss", kind="User"):
            return {"isResolved": False, "comments": {"nodes": [{"author": person(login, kind), "createdAt": at(days)}]}}
        self.assertEqual(judge(reviewThreads={"nodes": [thread(1)]})["todo"], ["Answer 1 open review comment"])
        r = judge(reviewThreads={"nodes": [thread(4), thread(1, "copilot", "Bot")]})  # you pushed after the first one
        self.assertEqual(r["todo"], [])
        self.assertEqual(len(r["notes"]), 2)


class TooManyOpen(unittest.TestCase):
    def test_three_is_enough(self):
        self.assertEqual(my_prs.waiting_note(2), "")
        self.assertIn("3 open PRs here", my_prs.waiting_note(3))

    def test_a_lower_limit_of_the_repo_wins(self):
        self.assertIn("(the repo allows 1)", my_prs.waiting_note(1, 1))
        self.assertIn("3 open PRs", my_prs.waiting_note(3, 10))  # a generous limit isn't an invitation


class FakeSearch:
    authed = True

    def __init__(self):
        self.asked = []

    def search_issues(self, q, **k):
        self.asked.append(q)
        return [{"repository_url": "https://api.github.com/repos/Acme/App"}] * 3 + [{"repository_url": "https://api.github.com/repos/other/lib"}]


class NoAnswer(unittest.TestCase):
    def test_a_failed_query_is_not_reported_as_no_open_prs(self):
        gh = mock.Mock()
        gh.graphql.return_value = None
        with self.assertRaises(SystemExit) as stop:
            my_prs.fetch_open(gh, "me")
        self.assertIn("unknown", str(stop.exception))
        gh.graphql.return_value = {"search": {"nodes": []}}
        self.assertEqual([], my_prs.fetch_open(gh, "me"))


class OpenCounts(unittest.TestCase):
    def test_counted_per_repo_without_drafts_or_private_repos(self):
        gh = FakeSearch()
        self.assertEqual(dict(my_prs.open_pr_counts(gh, "me")), {"acme/app": 3, "other/lib": 1})
        for part in ("is:public", "draft:false", "author:me", "-user:me", "is:open"):
            self.assertIn(part, gh.asked[0].split())


if __name__ == "__main__":
    unittest.main()
