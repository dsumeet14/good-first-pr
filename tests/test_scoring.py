"""Scores must follow the evidence in references/vetting_rubric.md (measured with tools/backtest.py)."""
import unittest

from helpers import PROFILE, at, comment, health, issue, person
import repo_health
import scoring


def score(node=None, h=None, **profile):
    return scoring.score_issue({"number": 7}, node or issue(), h or health(), dict(PROFILE, **profile), {}, {}, set())


class RepoRecord(unittest.TestCase):
    def test_unanswered_prs_count_against_a_good_merge_rate(self):
        fine, stuck, very = (score(h=health(still_open_pct=x))["landability_pct"] for x in (5, 30, 65))
        self.assertEqual((fine - stuck, fine - very), (8, 15))

    def test_slow_merges(self):
        fast, slow, slowest = (score(h=health(merge_median_days=x)) for x in (2, 10, 20))
        self.assertEqual((fast["landability_pct"] - slow["landability_pct"], fast["landability_pct"] - slowest["landability_pct"]), (5, 10))
        self.assertIn("Merged outside PRs took a median of 2d", fast["why"])
        self.assertIn("Merged outside PRs took a median of 20d", slowest["risks"])

    def test_small_samples_change_nothing(self):
        self.assertEqual(score(h=health(still_open_pct=None, merge_median_days=None))["landability_pct"], score(h=health(still_open_pct=0, merge_median_days=1))["landability_pct"])


class Thread(unittest.TestCase):
    def test_confirmation_is_worth_more_than_an_invitation(self):
        base = score(issue(comments={"nodes": [comment("boss", 10, "Hm.", "MEMBER")]}))["landability_pct"]
        confirmed = score(issue(comments={"nodes": [comment("boss", 10, "I can reproduce this, confirmed.", "MEMBER")]}))["landability_pct"]
        invited = score(issue(comments={"nodes": [comment("boss", 10, "PRs welcome!", "MEMBER")]}))["landability_pct"]
        self.assertEqual((confirmed - base, invited - base), (10, 6))

    def test_beginner_label_is_shown_but_earns_nothing(self):
        plain, label = score(), score(issue(labels={"nodes": [{"name": "bug"}, {"name": "good first issue"}]}))
        self.assertEqual(plain["landability_pct"], label["landability_pct"])
        self.assertIn("good first issue", label["why"])

    def test_skips(self):
        self.assertEqual(score(issue(state="CLOSED"))["skip_reason"], "Issue is closed")
        self.assertIn("Claimed by @eager", score(issue(comments={"nodes": [comment("eager", 3, "Can I work on this?")]}))["skip_reason"])
        taken = {"nodes": [{"__typename": "PullRequest", "number": 9, "state": "OPEN", "createdAt": at(2), "updatedAt": at(1), "author": person("eager"),
                            "repository": {"nameWithOwner": "acme/app"}}]}
        self.assertIn("Open PR #9 by @eager", score(issue(closedByPullRequestsReferences=taken))["skip_reason"])
        self.assertIn("banned", score(h=health(ai_policy="Ban"))["skip_reason"])
        self.assertIsNone(score()["skip_reason"])


class SomeoneIsOnIt(unittest.TestCase):
    """Threads from live runs that looked free until somebody read them (names and wording changed)."""

    def skip(self, *thread, **over):
        return score(issue(comments={"nodes": list(thread)}, **over))["skip_reason"] or ""

    def test_a_branch_in_their_own_fork(self):
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 5, "Patch and tests: https://github.com/eager/app/commit/abc123")))
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 5, "See https://github.com/acme/app/compare/main...eager:fix-form")))
        self.assertEqual("", self.skip(comment("eager", 5, "The cause is in https://github.com/acme/app/tree/main/src/form.py")))

    def test_a_pr_only_a_comment_points_to(self):
        for body, ref in (("Opened a PR for this: https://github.com/acme/cli/pull/388", "acme/cli#388"),
                          ("There is already an open PR addressing this issue: #758", "acme/app#758"),
                          ("Related upstream work already exists in https://github.com/widgets/image/pull/379.", "widgets/image#379")):
            r = score(issue(comments={"nodes": [comment("eager", 92, body)]}))
            self.assertIn(ref, r["risks"])
            self.assertIn("Claim first", r["labels"])
        for body in ("Looks like https://github.com/acme/cli/pull/388 caused it", "Broken since #12"):
            self.assertNotIn("pointed to a PR", score(issue(comments={"nodes": [comment("eager", 92, body)]}))["risks"])

    def test_a_quoted_claim_is_somebody_elses(self):
        quote = "> I'd like to work on this\n\nThat was a month ago."
        self.assertEqual("", self.skip(comment("eager", 2, quote)))
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 2, "> It crashes\n\nI'd like to work on this")))

    def test_offers_without_the_word_pr_next_to_them(self):
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 1, "Still planning a PR? If not, I'm happy to open one based on your branch.")))
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 1, "Would you welcome a few small contributions here?")))

    def test_a_plan_the_maintainer_approved(self):
        thread = comment("reporter", 3, "Revised plan: 1. wrap the form, 2. add tests."), comment("boss", 1, "The revised plan sounds good to me. For the first PR, keep it small.", "OWNER")
        self.assertIn("@boss told @reporter to go ahead", self.skip(*thread))

    def test_a_plan_with_a_question(self):
        self.assertIn("Claimed by @eager", self.skip(comment("eager", 4, "I can change the guard and add a test. Is that the approach you'd prefer?")))

    def test_fixed_but_never_closed(self):
        fixed = comment("boss", 2, "The fix is in [v1.4.2](https://example.com): saving an empty form works.", "MEMBER")
        self.assertIn("A maintainer says it's fixed", self.skip(fixed))
        self.assertEqual("", self.skip(fixed, comment("reporter", 1, "Still crashes for me on 1.4.2.")))
        self.assertEqual("", self.skip(comment("boss", 2, "This should be fixed, but we have no time right now.", "MEMBER")))

    def test_waiting_on_the_author(self):
        self.assertIn("waiting on the author", self.skip(comment("boss", 3, "Nothing to do here yet, this is waiting on the author.", "OWNER")))


class YourOwnWork(unittest.TestCase):
    def test_your_claim_does_not_make_it_taken(self):
        ask = comment("Me", 2, "Can I work on this?")
        self.assertIn("Claimed by @Me", score(issue(comments={"nodes": [ask]}))["skip_reason"])
        r = score(issue(comments={"nodes": [ask]}), github="me")
        self.assertIsNone(r["skip_reason"])
        self.assertIn("You asked for it 2d ago: wait for an answer", r["risks"])
        both = score(issue(comments={"nodes": [ask, comment("eager", 1, "Can I work on this?")]}), github="me")
        self.assertIn("Claimed by @eager", both["skip_reason"])

    def test_go_ahead_and_assignment(self):
        thread = {"nodes": [comment("me", 3, "Can I work on this?"), comment("boss", 2, "@me go ahead!", "MEMBER")]}
        self.assertIn("@boss told you to go ahead", score(issue(comments=thread), github="me")["why"])
        self.assertIn("assigned to you", score(issue(assignees={"nodes": [{"login": "me"}]}), github="me")["why"])
        self.assertIn("Assigned to @me", score(issue(assignees={"nodes": [{"login": "me"}]}))["skip_reason"])

    def test_your_open_pr(self):
        mine = {"nodes": [{"__typename": "PullRequest", "number": 9, "state": "OPEN", "createdAt": at(2), "updatedAt": at(1), "author": person("me"), "repository": {"nameWithOwner": "acme/app"}}]}
        self.assertEqual(score(issue(closedByPullRequestsReferences=mine), github="me")["skip_reason"], "You already have PR #9 open for it")


class YourOpenPrs(unittest.TestCase):
    def test_full_repo_drops_in_rank_but_not_in_landability(self):
        free, full = score(h=health(my_open_prs=0)), score(h=health(my_open_prs=3))
        self.assertEqual(free["landability_pct"], full["landability_pct"])
        self.assertAlmostEqual(free["score"] - full["score"], 15)
        self.assertIn("Your PRs waiting", full["labels"])
        self.assertIsNone(full["skip_reason"])  # a warning, not a ban

    def test_one_open_pr_is_only_mentioned(self):
        r = score(h=health(my_open_prs=1))
        self.assertNotIn("Your PRs waiting", r["labels"])
        self.assertIn("You already have 1 open PR here", r["risks"])


def sample_pr(opened, state="OPEN", took=None, role="NONE"):
    return {"createdAt": at(opened), "state": state, "mergedAt": at(opened - took) if state == "MERGED" else None, "closedAt": None, "author": person("dev"), "authorAssociation": role}


class MergeSpeed(unittest.TestCase):
    def test_open_prs_are_counted_and_recent_ones_are_not(self):
        out = {"merged": [sample_pr(40, "MERGED", d) for d in (1, 2, 9)], "closed": [sample_pr(50, "CLOSED")], "open": [sample_pr(60), sample_pr(45), sample_pr(8), sample_pr(9)]}
        r = repo_health.merge_speed(out)
        self.assertEqual((r["merge_median_days"], r["still_open_pct"], r["still_open_n"]), (2.0, 33, 6))

    def test_too_few_to_say(self):
        r = repo_health.merge_speed({"merged": [sample_pr(40, "MERGED", 1)], "closed": [], "open": [sample_pr(40)]})
        self.assertEqual((r["merge_median_days"], r["still_open_pct"]), (None, None))


class Queue(unittest.TestCase):
    class Gh:
        authed = True

        def __init__(self, total, nodes):
            self.total, self.nodes = total, nodes

        def graphql(self, q, v, **k):
            return {"all": {"issueCount": self.total, "nodes": self.nodes}, "old": {"issueCount": 0, "nodes": []}}

    def test_members_and_bots_are_left_out(self):
        nodes = [sample_pr(1), sample_pr(1), sample_pr(1, role="MEMBER"), dict(sample_pr(1), author=person("renovate", "Bot"))]
        self.assertEqual(repo_health.review_queue(self.Gh(4, nodes), "acme/app"), {"queue_outside": 2, "queue_old": 0, "queue_exact": True})

    def test_big_queues_are_estimates(self):
        r = repo_health.review_queue(self.Gh(500, [sample_pr(1)] * 80 + [sample_pr(1, role="MEMBER")] * 20), "acme/app")
        self.assertEqual((r["queue_outside"], r["queue_exact"]), (400, False))


if __name__ == "__main__":
    unittest.main()
