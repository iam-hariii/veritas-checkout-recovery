from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import unittest

from audit37 import audit, load, runtime, compare
from phase37 import MODES, Policy, threshold


class Protocol(unittest.TestCase):
    def test_balanced(self):
        for repeat in (False,True):
            policy = Policy(repeat)
            for i in range(2,len(policy.plans),3):
                self.assertEqual(set(policy.modes[i:i+3]),set(MODES))
                self.assertEqual(len(set(policy.plans[i:i+3])),1)
                for arm in policy.TIMED:
                    for j in (1,2):
                        self.assertEqual(policy.options(arm,i),policy.options(arm,i+j))
            for i in range(3):
                self.assertEqual(Counter(policy.modes[i+2::3]),{m:3 for m in MODES})

    def test_active(self):
        self.assertEqual(threshold((700,10,10),"tuned"),(2800,10,10))
        with self.assertRaises(ValueError):
            threshold((0,10,10),"joined")

    def test_collection_evidence(self):
        g = dict(original=[700,10,10],thresholds=[2800,10,10],mode="tuned",
                 checked=1,observing=2,observed_until=10,events=[[3,5,0,1],[6,8,1,4]],
                 cleanup=[11,13,7],rss_before=1,rss_after=1,rss_clean=1)
        self.assertEqual(runtime(g,g["original"])["automatic"],4)
        for k,v in (("events",[[3,5,0,2],[4,6,1,3]]),("thresholds",[700,10,10]),
                    ("cleanup",[8,9,1])):
            with self.assertRaises(AssertionError):
                runtime(dict(g,**{k:v}),g["original"])

    def test_natural_cannot_hide_forced_cleanup(self):
        g = dict(original=[700,10,10],thresholds=[2800,10,10],mode="tuned",repeat=True,
                 checked=1,observing=2,observed_until=10,events=[],cleanup=None,
                 rss_before=1,rss_after=1,rss_clean=None)
        self.assertEqual(runtime(g,g["original"])["cleanup"],0)
        with self.assertRaises(AssertionError):
            runtime(dict(g,cleanup=[11,13,7]),g["original"])

    def test_reject_tradeoffs(self):
        a = dict(execution=dict(median_s=2,p90_s=4),through_delivery=dict(median_s=3,p90_s=5),
                 delivered=dict(carts=18,orders=14,on_time=7,abandoned=1,
                                on_time_value={"5000":50000},eventual_value={"5000":90000}))
        b = deepcopy(a)
        self.assertFalse(compare(a,b)["p90"])
        b["execution"]["p90_s"]=3
        self.assertTrue(all(compare(a,b).values()))
        for section,key,value in (("execution","median_s",2.1),("delivered","orders",13),
                                  ("delivered","abandoned",2),("delivered","on_time",6),
                                  ("through_delivery","p90_s",6)):
            worse = deepcopy(b)
            worse[section][key]=value
            self.assertFalse(all(compare(a,worse).values()))


class Evidence(unittest.TestCase):
    def test_replays(self):
        for prefix in ("verified","repeat","confirm"):
            path=next(Path(__file__).parent.glob(f"saleor37-{prefix}-*.jsonl"))
            result=audit(load(path))
            self.assertEqual(result["repeat"],prefix=="repeat")
            self.assertEqual(result["forced_cleanup"],prefix=="verified")
            self.assertEqual(result["unsafe_restores"],0)
            self.assertEqual(result["restricted_commits"],0)
            self.assertEqual(json.loads(json.dumps(dict(result,source=path.name))),
                             json.loads(path.with_suffix(".report.json").read_text()))

    def test_invalid_receipt(self):
        data=load(next(Path(__file__).parent.glob("saleor37-verified-*.jsonl")))
        data[-2]["receipts"][0][-1]+=1
        with self.assertRaises(AssertionError):
            audit(data)

    def test_mislabeled_group(self):
        data=load(next(Path(__file__).parent.glob("saleor37-verified-*.jsonl")))
        next(g for g in data[3:-3] if g["mode"]=="tuned")["mode"]="joined"
        with self.assertRaises(AssertionError):
            audit(data)
