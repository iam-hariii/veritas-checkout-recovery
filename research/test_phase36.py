from pathlib import Path
import json
import unittest

from audit36 import audit, load, verify_trace
from phase36 import Policy, JOINED


class Protocol(unittest.TestCase):
    def test_matched_workloads(self):
        for repeat in (False,True):
            policy = Policy(repeat)
            self.assertEqual(len(policy.plans),18)
            self.assertEqual(policy.modes[2::2].count("joined"),4)
            for i in range(2,18,2):
                self.assertEqual(policy.plans[i],policy.plans[i+1])
                self.assertEqual(set(policy.modes[i:i+2]),{"threads","joined"})
                for arm in policy.TIMED:
                    self.assertEqual(policy.options(arm,i),policy.options(arm,i+1))

    def test_static_fields(self):
        self.assertIn("checkoutComplete(id:$child)",JOINED)
        self.assertIn("checkoutLinesDelete(id:$source,linesIds:[$line])",JOINED)
        self.assertLess(JOINED.index("checkoutComplete"),JOINED.index("checkoutLinesDelete"))
        self.assertEqual(JOINED.count("errors { code field }"),2)

    def test_timing_integrity(self):
        t = dict(first=dict(start=1),detail=dict(native={},start=3,remove_errors=[]),finish=8,
                 trace=[dict(stage="create",start=3,end=5,cpu=1,sql=1,calls=1),
                        dict(stage="joined",start=6,end=8,cpu=1,sql=1,calls=1)])
        verify_trace(t,"joined")
        with self.assertRaises(AssertionError):
            verify_trace(t,"threads")
        t["trace"][1]["start"]=4
        with self.assertRaises(AssertionError):
            verify_trace(t,"joined")


class Evidence(unittest.TestCase):
    def test_replay(self):
        for prefix in ("verified","repeat"):
            path = next(Path(__file__).parent.glob(f"saleor36-{prefix}-*.jsonl"))
            result = audit(load(path))
            self.assertEqual(result["repeat"],prefix=="repeat")
            self.assertTrue(result["checks"]["safety"])
            self.assertEqual(json.loads(json.dumps(dict(result,source=path.name))),
                             json.loads(path.with_suffix(".report.json").read_text()))

    def test_broken_rollback(self):
        data = load(next(Path(__file__).parent.glob("saleor36-verified-*.jsonl")))
        data[2]["rollback"]["child"]["orders"] = ["unexpected"]
        with self.assertRaises(AssertionError):
            audit(data)

    def test_corrupt_receipt(self):
        data = load(next(Path(__file__).parent.glob("saleor36-verified-*.jsonl")))
        data[-2]["receipts"][0][-1] += 1
        with self.assertRaises(AssertionError):
            audit(data)

    def test_missing_mutation(self):
        data = load(next(Path(__file__).parent.glob("saleor36-verified-*.jsonl")))
        t = next(t for g in data[3:-3] if g["mode"]=="joined"
                 for t in g["trials"][:-2] if t["result"]=="partial")
        t["trace"].pop()
        with self.assertRaises(AssertionError):
            audit(data)

