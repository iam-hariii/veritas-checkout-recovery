"""Saved-evidence replay and rejection tests. No containers needed."""
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from audit13 import audit, load

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT/"saleor13-64020f22c0.jsonl"


class Evidence(unittest.TestCase):
    def test_verified_runs(self):
        for path in ROOT.glob("saleor13-*.jsonl"):
            with self.subTest(path=path.name), redirect_stdout(StringIO()):
                audit(load(path))

    def setUp(self):
        self.rows = load(SAMPLE)
        self.db = self.rows[-2]

    def reject(self):
        with redirect_stdout(StringIO()), self.assertRaises(AssertionError):
            audit(self.rows)

    def test_partial_cart(self):
        self.db["receipts"].pop()
        self.reject()

    def test_split_commit(self):
        cart = self.rows[3]["clients"][0]["results"][0]["cart"]
        pair = [r for r in self.db["events"] if r[4]==cart]
        self.assertEqual(len(pair),2)
        pair[1][-1] += 1
        self.reject()

    def test_reopened_block(self):
        next(r for r in self.db["events"] if r[3]=="open")[2] = 1
        self.reject()

    def test_stale_receipt(self):
        next(r for r in self.db["events"] if r[3]=="receipt")[2] -= 1
        self.reject()

    def test_dropped_cart_line(self):
        next(r for c in self.rows[4]["clients"] for r in c["results"]
             if r["remaining"])["remaining"].pop()
        self.reject()

    def test_wrong_order(self):
        self.rows[3]["clients"][0]["results"][0]["orders"] = ["different"]
        self.reject()

    def test_missing_recovery(self):
        self.rows[5]["clients"][0]["results"].pop()
        self.reject()


if __name__ == "__main__":
    unittest.main()
