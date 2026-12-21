import unittest
from pathlib import Path
from audit15 import audit, load


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = load(next(Path(__file__).parent.glob("saleor15-*.jsonl")))
        self.partial = next(r for r in self.rows if r.get("case")=="partial")

    def test_saved(self):
        audit(self.rows)

    def test_lost_deferred_quantity(self):
        self.partial["post"]["items"]["A"][1] -= 1
        self.assertRaises(AssertionError, audit, self.rows)

    def test_wrong_customer(self):
        self.partial["actor"] = "other"
        self.assertRaises(AssertionError, audit, self.rows)

    def test_missing_receipt(self):
        self.rows[-2]["receipts"].pop()
        self.assertRaises(AssertionError, audit, self.rows)

    def test_replayed_permission(self):
        later = next(r for r in self.rows if r.get("case")=="later")
        later["ticket"] = self.partial["ticket"]
        self.assertRaises(AssertionError, audit, self.rows)

    def test_commit_after_block(self):
        race = next(r for r in self.rows if r.get("case")=="block_during_split")
        race["post"]["orders"] += 1
        self.assertRaises(AssertionError, audit, self.rows)

    def test_unsupported_open(self):
        next(e for e in self.rows[-2]["events"] if e[3]=="open")[2] = 1
        self.assertRaises(AssertionError, audit, self.rows)


if __name__=="__main__":
    unittest.main()
