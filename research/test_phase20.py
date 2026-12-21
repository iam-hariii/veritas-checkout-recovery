import unittest

from audit20 import build, replay, simulate

CART = dict(eligible=1, held=1, eligible_value=5000, held_value=5000,
            current=True, preference="flexible")


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.m = replay()

    def action(self, trusted=True, **changes):
        return self.m.advise("A", now=self.m.time, trusted=trusted,
                             **(CART | changes))[0].action

    def test_saved_pause_and_preferences(self):
        self.assertEqual(len(self.m.batch), 5)
        self.assertEqual(self.action(), "choice")
        self.assertEqual(self.action(preference="together"), "wait")
        self.assertEqual(self.action(current=False), "refresh")

    def test_independent_freeze_and_scope(self):
        m = self.m
        simulate(m, 59, 201, mixed=False)
        frozen = m.shadow.model
        simulate(m, 63, 202, mixed=False)
        self.assertEqual(self.action(), "choice")
        simulate(m, 1, 203, mixed=False)
        self.assertIs(m.model, frozen)
        self.assertEqual(len(frozen.rows), 64)
        self.assertTrue(set(m.history[0]["keys"]).isdisjoint(m.history[1]["keys"]))
        self.assertEqual(self.action(), "split")
        self.assertEqual(self.action(False), "choice")
        self.assertEqual(self.action(held=2), "choice")
        self.assertEqual(self.action(current=False), "refresh")
        with self.assertRaises(ValueError):
            m.start("shift-4", "A", m.time)
        with self.assertRaises(ValueError):
            m.advance(m.time-1)

    def test_unresolved_and_sparse(self):
        m = self.m
        m.start("long", "A", m.time)
        for i in range(64):
            m.start(str(i), "A", m.time)
            m.release(str(i), m.time+15)
        self.assertFalse(m.history)
        m.release("long", m.time)
        self.assertEqual(m.history[-1]["result"], "insufficient_development")
        self.assertIsNone(m.shadow)
        self.assertEqual(self.action(), "choice")

    def test_rejection_requires_fresh_development(self):
        m = self.m
        old = m.model
        simulate(m, 59, 201, mixed=False)
        simulate(m, 64, 202, fast=True)
        self.assertIsNotNone(m.history[-1]["shadow_alarm"])
        self.assertIsNone(m.shadow)
        self.assertIs(m.model, old)
        simulate(m, 64, 203, mixed=False)
        self.assertEqual(m.history[-1]["result"], "frozen")
        self.assertEqual(self.action(), "choice")
        self.assertTrue(set(m.history[-2]["keys"]).isdisjoint(m.history[-1]["keys"]))

    def test_audit(self):
        report = build()["synthetic"]
        self.assertEqual(report["stable"][-1]["result"], "promoted")
        self.assertEqual(report["mixed_rejection"]["result"], "rejected")
        self.assertEqual(report["reversal"]["result"], "rejected")
        self.assertEqual(report["subsequent_alarm"]["direction"], "faster")
        self.assertEqual(report["followup"]["after"]["regret"], 75000)
