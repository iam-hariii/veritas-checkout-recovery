"""Verify saved evidence and replay every trial against the current implementation."""
import json
import unittest
from pathlib import Path
from phase5 import MODES, SCENARIOS, run, strategies


class RecoveryTest(unittest.TestCase):
    def test_matrix(self):
        rows = list(map(json.loads, Path(__file__).with_name("phase5.jsonl").read_text().splitlines()))
        index = {(r["case"], r["method"], r["mode"]): r for r in rows}
        self.assertEqual(len(index), len(rows))
        self.assertEqual(len(rows), len(SCENARIOS)*len(strategies)*len(MODES))
        for method in strategies:
            for mode, expected in zip(MODES, [(6,4,12), (3,3,6), (0,4,0)]):
                totals = [0,0,0]
                for name, schedule in SCENARIOS.items():
                    row = index[name, method, mode]
                    self.assertEqual(row["schedule"], json.loads(json.dumps(schedule)))
                    trace = run(schedule, method, mode)
                    self.assertEqual(trace, row["trace"])
                    self.assertEqual(trace, index[name, "revision_ledger", mode]["trace"])
                    self.assertEqual(len(trace), len(schedule))
                    for i, key in enumerate(("unsafe", "downtime", "exposed")):
                        self.assertEqual(row[key], sum(t[key] for t in trace))
                        totals[i] += row[key]
                    if mode == "checked":
                        for event, result in zip(schedule, trace):
                            self.assertLessEqual(result["visible"], int(event["eligible"]))
                        self.assertEqual(trace[-1]["visible"], int(schedule[-1]["eligible"]))
                    if name == "crash_after_commit":
                        self.assertEqual([t["writes"] for t in trace], [1,1])
                    if name == "crash_before_commit":
                        self.assertEqual([t["writes"] for t in trace], [0,1])
                    if name == "new_block_during_write" and mode == "checked":
                        self.assertEqual(trace[0]["action"], "stale")
                self.assertEqual(tuple(totals), expected)


if __name__ == "__main__":
    unittest.main()
