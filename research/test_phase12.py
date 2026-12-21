"""Regression checks against the saved Phase 12 Saleor run."""
import json
import tempfile
import unittest
from pathlib import Path
from audit12 import audit, load

EVIDENCE = Path(__file__).with_name("saleor12-ad3331e0a6.jsonl")


class EvidenceTests(unittest.TestCase):
    def test_original(self):
        audit(EVIDENCE)

    def rejected(self, alter):
        rows = load(EVIDENCE)
        alter(rows)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"altered.jsonl"
            path.write_text("".join(json.dumps(r)+"\n" for r in rows))
            with self.assertRaises(AssertionError):
                audit(path)

    def test_missing_receipt(self):
        self.rejected(lambda rows: rows[-2]["receipts"].pop())

    def test_unsafe_restore(self):
        def alter(rows):
            next(r for r in rows if r.get("sync")=="stale")["after"][1] = True
        self.rejected(alter)

    def test_unproven_contention(self):
        def alter(rows):
            next(r for r in rows if r.get("overlap"))["overlap"]["blockers"].clear()
        self.rejected(alter)

    def test_persisted_denied_order(self):
        def alter(rows):
            next(r for r in rows if r.get("decision")=="rolled_back")["after"]["orders"] += 1
        self.rejected(alter)

    def test_online_instead_of_outage(self):
        def alter(rows):
            next(r for r in rows if r.get("stage")=="offline")["online"] = True
        self.rejected(alter)


if __name__ == "__main__":
    unittest.main()
