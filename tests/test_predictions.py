"""Predictions are kept as first made, and only PRs opened afterwards can prove them right or wrong."""
import json
import os
import tempfile
import unittest

from helpers import at, core, person, TODAY
import predictions


def fix(state, opened, login="dev", role="CONTRIBUTOR", kind="User", took=2):
    return {"__typename": "PullRequest", "number": 50 + opened, "state": state, "url": "https://github.com/acme/app/pull/%d" % (50 + opened), "createdAt": at(opened),
            "mergedAt": at(opened - took) if state == "MERGED" else None, "author": person(login, kind), "authorAssociation": role, "repository": {"nameWithOwner": "acme/app"}}


def judged(*prs, me=None, state="OPEN"):
    made = {"key": "acme/app#7", "date": at(10)[:10], "landability": 70}
    return predictions.judge(made, {"state": state, "closedByPullRequestsReferences": {"nodes": list(prs)}, "timelineItems": {"nodes": []}}, me)


class Outcomes(unittest.TestCase):
    def test_results(self):
        self.assertEqual(judged()["result"], "no PR yet")
        self.assertEqual(judged(state="CLOSED")["result"], "closed without a PR")
        self.assertEqual(judged(fix("MERGED", 5))["result"], "merged")
        self.assertEqual(judged(fix("MERGED", 5))["days_to_merge"], 2.0)
        self.assertEqual(judged(fix("CLOSED", 5))["result"], "closed")
        self.assertEqual(judged(fix("OPEN", 5), fix("CLOSED", 6))["result"], "waiting")

    def test_earlier_prs_prove_nothing(self):
        self.assertEqual(judged(fix("MERGED", 20))["result"], "no PR yet")

    def test_the_team_fixing_it_is_not_an_outside_merge(self):
        self.assertEqual(judged(fix("MERGED", 5, role="MEMBER"))["result"], "fixed by the team")
        self.assertEqual(judged(fix("CLOSED", 5, "agent", kind="Bot"))["result"], "no PR yet")

    def test_your_own_pr_comes_first(self):
        r = judged(fix("MERGED", 4), fix("CLOSED", 6, "me"), me="Me")
        self.assertEqual((r["result"], r["yours"]), ("closed", True))

    def test_small_bands_stay_silent(self):
        rows = [{"landability": 80, "result": "merged"}] * 4
        self.assertIsNone(predictions.by_band(rows)[0]["merged_pct"])
        self.assertEqual(predictions.by_band(rows + [{"landability": 80, "result": "closed"}])[0]["merged_pct"], 80)


class Record(unittest.TestCase):
    def test_first_score_is_kept_but_same_day_corrections_count(self):
        def row(land):
            return {"key": "acme/app#7", "repo": "acme/app", "score": 1, "fit_pct": 1, "landability_pct": land}
        with tempfile.TemporaryDirectory() as run:
            try:
                for day, land in ((TODAY, 70), (TODAY, 64), ("2026-12-30", 5)):
                    core.set_today(day)
                    predictions.record(run, [row(land)], {})
            finally:
                core.set_today(TODAY)
            with open(os.path.join(run, "predictions.json"), encoding="utf-8") as f:
                saved = json.load(f)
        self.assertEqual([(p["date"], p["landability"]) for p in saved], [(TODAY, 64)])


if __name__ == "__main__":
    unittest.main()
