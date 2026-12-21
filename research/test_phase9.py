import unittest
from itertools import product

from audit9 import simulate, SCHEDULES, CLEAR, CHURN, DOWN
from phase9 import RetryController


class FeedbackTest(unittest.TestCase):
    def test_safety_and_budget(self):
        for names in product((CLEAR, CHURN, DOWN, "churn_block"), repeat=4):
            fixed = simulate(names, "fixed", 50)
            for policy in ("skip1", "skip2", "guarded"):
                trial = simulate(names, policy, 50)
                self.assertEqual(trial["unsafe"], 0)
                self.assertLessEqual(trial["reads"], fixed["reads"])
                self.assertGreaterEqual(trial["hidden"], fixed["hidden"])

    def test_feedback_and_rebound(self):
        names = [CHURN, CHURN, CLEAR, CLEAR]
        result = simulate(names, "guarded", 50)
        self.assertEqual([t["reads"] for t in result["trace"] if not t["tick"]], [2,2,1,2])
        self.assertEqual(result["hidden"], 3)
        self.assertEqual(simulate(names, "fixed", 50)["hidden"], 2)

    def test_zero_wait(self):
        self.assertEqual(simulate(list(SCHEDULES), "guarded", 0),
                         simulate(list(SCHEDULES), "scheduled", 0))

    def test_invalid_delay(self):
        for value in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                RetryController().run(None, value)


if __name__ == "__main__":
    unittest.main()
