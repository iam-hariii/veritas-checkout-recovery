import json
from pathlib import Path
from unittest import TestCase
from copy import deepcopy

from audit35 import audit, checks, load, measure, pair_results
from phase35 import Policy, SECOND


class ExecutionTests(TestCase):
    def test_randomization_and_balance(self):
        for repeat in (False,True):
            p = Policy(repeat)
            self.assertEqual(len(p.schedule()),26)
            self.assertEqual(p.modes[2::2].count("threads"),6)
            for i in range(2,26,2):
                self.assertEqual(p.plans[i],p.plans[i+1])
                self.assertEqual(set(p.modes[i:i+2]),{"threads","processes"})
                for arm in p.TIMED:
                    self.assertEqual(p.options(arm,i),p.options(arm,i+1))

    def test_delivery_cost_counts(self):
        row = dict(result="partial",limit_s=3,dispatch_ns=SECOND,finish_ns=2*SECOND,
                   received_ns=4*SECOND)
        data = measure([row])
        self.assertEqual(data["delivered"]["orders"],1)
        self.assertEqual(data["checkout"]["on_time"],1)
        self.assertEqual(data["delivered"]["on_time"],0)
        self.assertEqual(data["through_delivery"]["median_s"],3)

    def test_same_outcomes_only(self):
        row = dict(result="partial",arm="cart1",scenario="release",delay=1,limit_s=6,
                   dispatch_ns=1,finish_ns=2,received_ns=3)
        rows = [dict(row,group=2,mode="threads"),
                dict(row,group=3,mode="processes",result="committed")]
        self.assertIsNone(pair_results(rows)["all"])

    def test_no_tradeoffs(self):
        row = dict(result="partial",limit_s=6,dispatch_ns=SECOND,finish_ns=4*SECOND,
                   received_ns=5*SECOND)
        base = measure([row])
        faster = measure([dict(row,finish_ns=2*SECOND,received_ns=3*SECOND)])
        paired = dict(all=dict(median_saved_ms=1))
        self.assertTrue(all(checks(base,faster,paired).values()))
        for k,v in (("orders",0),("abandoned",1),("on_time",0)):
            bad = deepcopy(faster)
            bad["delivered"][k] = v
            self.assertFalse(all(checks(base,bad,paired).values()))
        faster["delivered"]["eventual_value"]["2000"] = 0
        self.assertFalse(all(checks(base,faster,paired).values()))


class EvidenceTests(TestCase):
    def test_replay(self):
        root = Path(__file__).parent
        for prefix in ("verified","reads-verified","reads-repeat"):
            path = next(root.glob(f"saleor35-{prefix}-*.jsonl"))
            records = load(path)
            result = audit(records)
            self.assertEqual(result["repeat"],prefix.endswith("repeat"))
            self.assertEqual(result["unsafe_restores"],0)
            self.assertEqual(result["restricted_commits"],0)
            self.assertEqual(json.loads(json.dumps(dict(result,source=path.name))),
                             json.loads(path.with_suffix(".report.json").read_text()))

    def test_corrupt_evidence(self):
        records = load(next(Path(__file__).parent.glob("saleor35-verified-*.jsonl")))
        group = next(g for g in records[5:-3] if g["mode"]=="processes")
        trial = group["trials"][0]
        for k,v in (("worker",group["coordinator"]),("received",trial["finish"]-1),
                    ("sent",trial["first"]["end"]+1)):
            original = trial[k]
            trial[k] = v
            with self.assertRaises(AssertionError):
                audit(records)
            trial[k] = original

    def test_snapshot_replay(self):
        from bench35 import sample, verify
        raw = json.loads(Path(__file__).with_name("bench35.json").read_text())
        carts = sample()[1]
        self.assertEqual(verify(raw,carts)["carts"],56)
        raw[0][1][3]["orders"] = []
        with self.assertRaises(AssertionError):
            verify(raw,carts)

    def test_missing_read(self):
        records = load(next(Path(__file__).parent.glob("saleor35-reads-verified-*.jsonl")))
        group = next(g for g in records[5:-3] if g["mode"]=="compact")
        group["trials"][0]["snapshots"] -= 1
        with self.assertRaises(AssertionError):
            audit(records)
