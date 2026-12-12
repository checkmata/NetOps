import unittest

from app import BOOKS, PLANS, Review, review


class ReviewTests(unittest.TestCase):
    def test_each_plan_requires_matching_cause(self):
        self.assertEqual(set(PLANS), {book["id"] for book in BOOKS})
        for book in BOOKS:
            snapshot = dict(device="lab", state=book["state"], metrics=book["minimum"])
            for cause, decision in [(None, "pending"), ("wrong", "blocked"), (book["id"], "confirmed")]:
                result = review(Review(snapshot=snapshot, approved_cause=cause))
                self.assertEqual(result["decision"], decision)
                self.assertFalse(result["executed"])
                self.assertEqual("proposal" in result, decision != "blocked")

    def test_cannot_confirm_insufficient_or_ambiguous(self):
        for metrics in [{}, {"missing_expected_prefixes": 1, "child_sa_failures": 1}]:
            snapshot = dict(device="lab", state={"route": "absent", "child_sa": "down"}, metrics=metrics)
            result = review(Review(snapshot=snapshot, approved_cause="missing_route"))
            self.assertEqual(result["decision"], "blocked")
            self.assertNotIn("proposal", result)
