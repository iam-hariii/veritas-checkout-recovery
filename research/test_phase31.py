from pathlib import Path
import unittest
from audit31 import load,audit


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.records=load(next(Path(__file__).parent.glob("saleor31-verified-*.jsonl")))

    def test_open_during_outage(self):
        self.records[3]["denied"]["decision"]="committed"
        with self.assertRaises(AssertionError):
            audit(self.records)

    def test_stale_release(self):
        self.records[5]["superseded"]="opened"
        with self.assertRaises(AssertionError):
            audit(self.records)

    def test_wrong_buyer(self):
        self.records[8]["wrong_buyer"]="used"
        with self.assertRaises(AssertionError):
            audit(self.records)

    def test_duplicate(self):
        self.records[9]["orders"]*=2
        with self.assertRaises(AssertionError):
            audit(self.records)

    def test_mismatched_receipt(self):
        self.records[9]["orders"][0][-1]=2
        with self.assertRaises(AssertionError):
            audit(self.records)
