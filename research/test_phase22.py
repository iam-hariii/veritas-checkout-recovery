import json
import unittest

from audit20 import replay, simulate, ROOT
from phase22 import GraduatedRecovery
from test_phase20 import CART


class GraduationTests(unittest.TestCase):
    def setUp(self):
        self.m = replay(GraduatedRecovery)
        simulate(self.m, 59, 201, mixed=False)
        simulate(self.m, 64, 202, mixed=False)
        self.assertFalse(self.m.alarm)

    def action(self, value, listing="A", trusted=True, **extra):
        cart = dict(CART, eligible_value=value, held_value=10000-value)
        return self.m.advise(listing, now=self.m.time, trusted=trusted,
                             **(cart | extra))[0].action

    def finish(self, key, duration=15):
        self.m.start(key, "A", self.m.time+1)
        self.m.release(key, self.m.time+duration)

    def test_stages_and_cost(self):
        self.assertEqual(self.action(8000), "split")
        self.assertEqual(self.action(8000, split_cost=1), "choice")
        self.assertEqual(self.action(2000, window_s=30), "wait")
        self.assertEqual(self.action(2001, window_s=30), "choice")
        self.assertEqual(self.action(5000), "choice")
        for i in range(2):
            self.finish(str(i))
        self.assertEqual(self.action(5000), "split")
        self.assertEqual(self.action(5000, "B"), "choice")
        self.assertEqual(self.action(2000), "choice")
        self.finish("three")
        self.finish("four")
        self.assertEqual(self.action(2000), "split")
        self.assertEqual(self.action(2000, "B"), "choice")

    def test_open_hold_prevents_expansion(self):
        self.m.start("open", "A", self.m.time)
        for i in range(2):
            self.finish(str(i), 12)
        self.assertEqual(self.action(5000), "choice")
        self.m.release("open", self.m.time)
        self.assertEqual(self.action(5000), "split")

    def test_surprise_and_alarm(self):
        self.finish("first")
        self.finish("second")
        self.finish("unexpected", 2)
        self.assertEqual(self.m.progress["A"], 0)
        self.assertEqual(self.action(5000), "choice")
        self.finish("again", 2)
        self.assertTrue(self.m.alarm)
        self.assertEqual(self.action(8000), "choice")

    def test_preferences_and_scope(self):
        self.assertEqual(self.action(2000, preference="no_wait"), "split")
        self.assertEqual(self.action(8000, preference="together"), "wait")
        self.assertEqual(self.action(8000, current=False), "refresh")
        self.assertEqual(self.action(8000, trusted=False), "choice")
        self.assertEqual(self.action(8000, held=2), "choice")
        self.assertEqual(self.action(8000, age_s=1), "choice")
        self.assertEqual(self.m.progress["A"], 0)

    def test_report(self):
        report = json.loads((ROOT/"phase22-report.json").read_text())
        self.assertTrue(report["saved_paused"])
        for name, row in report["synthetic"].items():
            old, new = row["phase21"], row["phase22"]
            self.assertEqual(old["paused_seconds"], new["paused_seconds"])
            self.assertLess(new["regret"], old["regret"])
            if name in ("after", "late_clearance"):
                self.assertLess(new["wrong"], old["wrong"]/2)
            if name in ("stable", "variable"):
                self.assertLess(new["unranked_seconds"], row["phase20"]["unranked_seconds"])
