"""Customer patience boundaries, late completions and corrupted checkout evidence."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest

from audit27 import audit, load, summarize
from phase27 import SECOND, advise, target, TIMED


class Policy(unittest.TestCase):
    blocked = {"A":[3,False,False],"B":[2,True,False]}

    def decide(self,age,arm="budget",patience=3,observed=None,preference="flexible"):
        return advise(self.blocked, self.blocked if observed is None else observed, age,
                      arm=arm,patience=patience,current=True,preference=preference)

    def test_cutoffs(self):
        for limit, cutoff in ((3,2),(6,5),(10,8)):
            self.assertEqual(target("budget",limit),cutoff*SECOND)
            self.assertEqual(self.decide(cutoff*SECOND-1,patience=limit),"wait")
            self.assertEqual(self.decide(cutoff*SECOND,patience=limit),"split")
            for arm in TIMED:
                self.assertEqual(self.decide(limit*SECOND,arm,limit),"abandoned")

    def test_late_release(self):
        state = self.blocked | {"A":[4,True,False]}
        self.assertEqual(self.decide(3*SECOND-1, "eight", observed=state),"full")
        self.assertEqual(self.decide(3*SECOND, "eight", observed=state),"abandoned")

    def test_preference_and_stale(self):
        self.assertEqual(self.decide(0,preference="no_wait"),"split")
        self.assertEqual(self.decide(2*SECOND,preference="together"),"wait")
        self.assertEqual(self.decide(2*SECOND,preference="ask"),"choice")
        self.assertEqual(self.decide(2*SECOND,observed=self.blocked | {"B":[3,False,False]}),"refresh")
        with self.assertRaises(ValueError):
            self.decide(0,patience=True)

    def test_late_completed_not_abandoned(self):
        stats = summarize([dict(result=kind,limit_s=3,finish_ns=t)
            for kind,t in (("committed",3*SECOND),("partial",3*SECOND+1),("abandoned",3*SECOND))])
        self.assertEqual((stats["orders"],stats["on_time"],stats["abandoned"]),(2,1,1))
        self.assertEqual(stats["eventual_value"]["2000"],12000)
        self.assertEqual(stats["on_time_value"]["2000"],10000)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.records = load(next(Path(__file__).parent.glob("saleor27-*.jsonl")))
        self.trials = [t for g in self.records[3:-3] if len(g["held"])==1
                       for t in g["trials"] if t["arm"] in TIMED]
        self.left = next(t for t in self.trials if t["result"]=="abandoned")
        self.partial = next(t for t in self.trials if t["result"]=="partial")

    def replay(self):
        with redirect_stdout(StringIO()):
            return audit(self.records)

    def reject(self):
        with self.assertRaises(AssertionError):
            self.replay()

    def test_verified(self):
        report = self.replay()
        self.assertEqual(report["unsafe_restores"],0)
        self.assertEqual(report["restricted_commits"],0)
        self.assertEqual(len(report["rows"]),105)
        self.assertEqual(report["existing_carts"],161)

    def test_missing_approval(self):
        self.records[-2]["consents"].pop()
        self.reject()

    def test_changed_limit(self):
        self.left["detail"]["cutoff"] += SECOND
        self.reject()

    def test_checkout_after_departure(self):
        self.left["detail"]["checkout"]="unexpected"
        self.reject()

    def test_changed_remainder(self):
        self.partial["after"]["items"].clear()
        self.reject()

    def test_late_dispatch(self):
        d = self.partial["detail"]
        d["start"] = d["cutoff"]
        self.reject()

    def test_false_abandonment(self):
        self.partial["result"]="abandoned"
        self.reject()

    def test_invented_opening(self):
        self.records[-2]["authority"]["A"]["events"][1][3]="block"
        self.reject()

    def test_restricted_commit(self):
        next(e for e in self.records[-2]["events"] if e[3]=="receipt")[2]=1
        self.reject()

    def test_usable_approval_after_departure(self):
        self.records[-2]["consents"].append(["fake",self.left["initial"]["cart"],"ready",None])
        self.reject()

    def test_abandoned_cart_preserved(self):
        self.left["reapproved"]["items"].clear()
        self.reject()
