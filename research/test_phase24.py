"""Replay saved shadow decisions and reject altered checkout evidence."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest

from audit24 import audit, load


class Evidence(unittest.TestCase):
    def setUp(self):
        self.rows = load(next(Path(__file__).parent.glob("saleor24-*.jsonl")))
        self.prediction = self.rows[5]
        self.group = self.rows[6]

    def replay(self):
        with redirect_stdout(StringIO()):
            return audit(self.rows)

    def reject(self):
        with self.assertRaises(AssertionError):
            self.replay()

    def test_verified(self):
        result = self.replay()
        self.assertEqual(result["retained"], 8)
        self.assertEqual(len(result["single_holds"]), 10)
        self.assertEqual(result["unsafe_restores"], 0)
        self.assertEqual(result["restricted_commits"], 0)

    def test_late_advice(self):
        self.prediction["frozen"] = self.group["trials"][0]["first"]["end"]
        self.reject()

    def test_changed_recommendation(self):
        self.prediction["advice"]["warm23"][0]["action"] = "full"
        self.reject()

    def test_shifted_window(self):
        self.prediction["deadline"] += 1
        self.reject()

    def test_unverified_training(self):
        self.rows[2]["samples"][0][0][1] += 1
        self.reject()

    def test_wrong_cart(self):
        self.prediction["existing"].reverse()
        self.reject()

    def test_missing_deferred_item(self):
        self.group["trials"][2]["reapproved"]["items"].clear()
        self.reject()

    def test_missing_consent(self):
        self.group["trials"][2]["detail"]["consent"] = ["ready", None]
        self.reject()

    def test_no_approval(self):
        self.rows[-2]["authority"]["A"]["events"][1][3] = "block"
        self.reject()

    def test_invalid_receipt(self):
        self.rows[-2]["receipts"][0][2] += 1
        self.reject()

    def test_unsafe_commit(self):
        next(e for e in self.rows[-2]["events"] if e[3]=="receipt")[2] = 1
        self.reject()
