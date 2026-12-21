import unittest
from pathlib import Path
from copy import deepcopy
import json

from phase38 import reusable, Policy, SECOND
from phase35 import ReadPolicy
from audit38 import audit, load, compare


class Protocol(unittest.TestCase):
    def test_session_isolation(self):
        ok=dict(autocommit=True,atomic=False,rollback=False,errors=False,pending=False,age_ns=SECOND)
        self.assertTrue(reusable(**ok))
        for k,v in (("atomic",True),("autocommit",False),("errors",True),("rollback",True),
                    ("pending",True),("age_ns",-1),("age_ns",600*SECOND),("age_ns",True)):
            self.assertFalse(reusable(**dict(ok,**{k:v})))

    def test_idle_and_absolute_limits(self):
        state=dict(autocommit=True,atomic=False,rollback=False,errors=False,pending=False)
        self.assertTrue(reusable(**state,age_ns=700*SECOND,idle_ns=75*SECOND))
        for age,idle in ((700,600),(3600,1),(1,2),(10,-1)):
            self.assertFalse(reusable(**state,age_ns=age*SECOND,idle_ns=idle*SECOND))

    def test_pairs(self):
        for repeat in (False,True):
            p=Policy(repeat)
            self.assertEqual(len(p.plans),26)
            self.assertEqual(p.modes[2::2].count("reuse"),6)
            for i in range(2,26,2):
                self.assertEqual(p.plans[i],p.plans[i+1])
                self.assertEqual(set(p.modes[i:i+2]),{"cold","reuse"})
                for arm in p.TIMED:
                    self.assertEqual(p.options(arm,i),p.options(arm,i+1))

    def test_deadlines(self):
        policy=Policy()
        for arm in policy.TIMED:
            for p in (3,6,10):
                self.assertEqual(policy.target(arm,p),ReadPolicy().target(arm,p))
            self.assertEqual(policy.advise({},None,SECOND,arm=arm,patience=1),"abandoned")

    def test_gate(self):
        a=dict(initial=dict(median_s=1,p90_s=3),since_block=dict(median_s=1.2),
               delivered=dict(carts=24,orders=17,on_time=9,abandoned=2,
                   eventual_value={"5000":9},on_time_value={"5000":6}))
        b=deepcopy(a)
        b["initial"]=dict(median_s=.5,p90_s=2)
        b["since_block"]["median_s"]=.7
        b["delivered"]["abandoned"]=1
        self.assertTrue(all(compare(a,b).values()))
        for k,v in (("abandoned",2),("orders",16),("on_time",8)):
            changed=deepcopy(b)
            changed["delivered"][k]=v
            self.assertFalse(all(compare(a,changed).values()))


class Evidence(unittest.TestCase):
    def test_replay(self):
        for prefix in ("verified","repeat","idle-repeat","idle-verified"):
            path=next(Path(__file__).parent.glob(f"saleor38-{prefix}-*.jsonl"))
            r=audit(load(path))
            self.assertEqual(r["repeat"],prefix.endswith("repeat"))
            self.assertEqual(r["idle"],prefix.startswith("idle"))
            self.assertEqual(r["unsafe_restores"],0)
            self.assertEqual(r["restricted_commits"],0)
            self.assertEqual(json.loads(json.dumps(dict(r,source=path.name))),
                             json.loads(path.with_suffix(".report.json").read_text()))

    def test_bad_evidence(self):
        data=load(next(Path(__file__).parent.glob("saleor38-verified-*.jsonl")))
        c=next(t["initial_check"] for g in data[5:-3] for t in g["trials"] if t["initial_check"]["reused"])
        for k,v in (("opened",0),("returned",1),("snapshots",0)):
            old=c[k]
            c[k]=v
            with self.assertRaises(AssertionError):
                audit(data)
            c[k]=old
        data[-2]["receipts"][0][-1]+=1
        with self.assertRaises(AssertionError):
            audit(data)
