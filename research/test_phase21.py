import json
import unittest

from audit20 import replay, simulate, ROOT
from phase20 import Recovery
from phase21 import ActionRecovery, allow_change
from test_phase20 import CART


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.m = replay(ActionRecovery)

    def advise(self, trusted=True, **cart):
        return self.m.advise("A", now=self.m.time, trusted=trusted, **(CART | cart))

    def test_bounded_exception(self):
        m = self.m
        self.assertEqual(self.advise()[0].action, "choice")
        simulate(m, 59, 201, mixed=False)
        old, new = m.model, m.shadow.model
        self.assertTrue(allow_change(old, new, "A", 30, .01))
        self.assertFalse(allow_change(old, new, "A", 30, .01001))
        self.assertFalse(allow_change(old, new, "A", 10, .00001))
        simulate(m, 64, 202)
        self.assertIs(m.model, new)
        self.assertIn(("A", 30), m.guarded)
        self.assertEqual(self.advise()[0].action, "split")
        self.assertEqual(self.advise(window_s=30)[0].action, "wait")
        advice, reason = self.advise(window_s=30, eligible_value=8800,
                                     held_value=1200, age_s=0)
        self.assertEqual((advice.action, reason), ("choice", "forecast_disagreement"))
        self.assertEqual(self.advise(False)[0].action, "choice")
        self.assertEqual(self.advise(held=2)[0].action, "choice")
        self.assertEqual(self.advise(current=False)[0].action, "refresh")
        self.assertEqual(self.advise(preference="together")[0].action, "wait")
        simulate(m, 10, 203, fast=True)
        self.assertEqual(self.advise()[1], "drift")

    def test_original_unchanged(self):
        m = replay(Recovery)
        simulate(m, 59, 201, mixed=False)
        simulate(m, 64, 202)
        self.assertEqual(m.history[-1]["result"], "rejected")

    def test_reversal_veto(self):
        simulate(self.m, 59, 201, mixed=False)
        simulate(self.m, 52, 202, mixed=False)
        simulate(self.m, 12, 203, fast=True)
        self.assertIsNotNone(self.m.history[-1]["shadow_alarm"])
        self.assertEqual(self.advise()[1], "drift")

    def test_evidence(self):
        rows = json.loads((ROOT/"phase21-report.json").read_text())["synthetic"]
        for name in ("stable", "variable"):
            a, b = rows[name]["phase20"], rows[name]["phase21"]
            self.assertLess(b["paused_seconds"], a["paused_seconds"])
            self.assertLess(b["regret_per_rank"], a["regret_per_rank"])
            self.assertGreater(b["sustained"], a["sustained"])
        for name in ("fast_A", "slow"):
            self.assertEqual(rows[name]["phase21"]["promoted"], 0)
        self.assertEqual(rows["after"]["phase21"]["sustained"], 0)
