import unittest
from audit20 import replay, simulate
from phase23 import ContinuousRecovery
from test_phase20 import CART


class CautionTests(unittest.TestCase):
    def setUp(self):
        self.m = replay(ContinuousRecovery)
        simulate(self.m, 59, 201, mixed=False)
        simulate(self.m, 64, 202, mixed=False)
        for i in range(8):
            self.finish(str(i), "AB"[i%2], 15)
        self.assertEqual(self.m.progress, {"A":4, "B":4})

    def finish(self, key, k, seconds):
        self.m.start(key, k, self.m.time+1)
        self.m.release(key, self.m.time+seconds)

    def advice(self, window=10, **changes):
        return self.m.advise("B", now=self.m.time, trusted=True,
                             window_s=window, **(CART | changes))

    def test_direction_and_recovery(self):
        self.assertEqual(self.advice()[0].action, "split")
        self.finish("fast", "A", 3)
        self.assertEqual(self.advice()[1], "recent_surprise")
        self.assertEqual(self.advice(30)[0].action, "wait")
        self.assertEqual(self.advice(preference="no_wait")[0].action, "split")
        self.assertEqual(self.advice(current=False)[0].action, "refresh")
        self.assertEqual(self.advice()[0].action, "choice")
        self.finish("normal", "B", 15)
        self.assertEqual(self.advice()[0].action, "split")

    def test_deadline_and_latch(self):
        self.m.start("slow", "A", self.m.time+1)
        self.m.advance(self.m.time+30)
        self.assertEqual(self.advice(30)[0].action, "wait")
        self.m.advance(self.m.time+.01)
        self.assertEqual(self.advice(30)[1], "recent_surprise")
        self.assertEqual(self.advice()[0].action, "split")
        self.m.release("slow", self.m.time)
        self.finish("slow2", "B", 35)
        self.assertEqual(self.advice()[1], "drift")

    def test_old_overlap_cannot_clear(self):
        self.m.start("old", "A", self.m.time+1)
        self.finish("fast", "B", 3)
        self.m.release("old", self.m.time+12)
        self.assertEqual(self.advice()[1], "recent_surprise")
        self.finish("new", "A", 15)
        self.assertEqual(self.advice()[1], "recent_surprise")
        self.finish("newB", "B", 15)
        self.assertFalse(self.m.cautions)
        self.assertFalse(self.m.episodes)

    def test_only_affected_horizon(self):
        self.finish("medium", "A", 8)
        self.assertEqual(self.advice(5)[0].action, "split")
        self.assertEqual(self.advice(10)[1], "recent_surprise")
        self.assertEqual(self.advice(30)[0].action, "wait")

    def test_peer_recovers_independently(self):
        # Isolate warning behavior over a long streak without a global alarm.
        self.m.limit = 100
        self.finish("a1", "A", 3)
        self.assertEqual(self.advice()[1], "recent_surprise")
        self.finish("b1", "B", 15)
        self.finish("a2", "A", 3)
        self.assertEqual(self.advice()[0].action, "split")
        self.assertEqual(self.m.advise("A", now=self.m.time, trusted=True,
                                       **CART)[1], "recent_surprise")
        self.finish("a3", "A", 15)
        self.assertFalse(self.m.cautions)
        self.finish("a4", "A", 3)
        self.assertEqual(self.advice()[1], "recent_surprise")

    def test_paired_outcomes(self):
        import json
        from audit23 import ROOT
        report = json.loads((ROOT/"phase23-report.json").read_text())
        self.assertTrue(report["saved_paused"])
        for name, row in report["synthetic"].items():
            old, new = row["phase22"], row["phase23"]
            self.assertEqual(old["cases"], new["cases"])
            if name in ("stable", "variable"):
                self.assertGreater(new["correct"], .9 * old["correct"])
            else:
                self.assertLess(new["wrong"], .5 * old["wrong"])
                self.assertLess(new["regret"], .5 * old["regret"])
                self.assertGreater(new["correct"], .8 * old["correct"])
