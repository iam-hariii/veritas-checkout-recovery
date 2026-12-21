from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest

from audit26 import audit, load
from phase26 import advise, checkpoint, SECOND
from phase25 import WINDOW


class Policy(unittest.TestCase):
    initial = {"A":[3,False,False],"B":[2,True,False]}

    def decide(self, a, b, t, observed=None, preference="flexible", current=True):
        return advise(self.initial, self.initial if observed is None else observed, t,
                      eligible=a,held=b,current=current,preference=preference)

    def test_boundaries(self):
        for a,b,seconds in [(0,1,8),(1,2,8),(2,3,4),(1,1,4),(2,1,2),(1,0,2)]:
            self.assertEqual(checkpoint(a,b),seconds*SECOND)
            self.assertEqual(self.decide(a,b,seconds*SECOND-1),"wait")
            self.assertEqual(self.decide(a,b,seconds*SECOND),"split")
            self.assertEqual(self.decide(a,b,WINDOW),"refresh")

    def test_preferences(self):
        self.assertEqual(self.decide(1,9,0,preference="no_wait"),"split")
        self.assertEqual(self.decide(9,1,9*SECOND,preference="together"),"wait")
        self.assertEqual(self.decide(9,1,9*SECOND,preference="ask"),"choice")

    def test_invalid_amount(self):
        self.assertEqual(self.decide(0,0,0),"choice")
        for n in (-1,True,1.2,None):
            with self.assertRaises(ValueError):
                self.decide(1,n,0)

    def test_release_and_refresh(self):
        self.assertEqual(self.decide(1,9,SECOND, self.initial | {"A":[4,True,False]}),"full")
        for v in ([3,False,False],[4,True,False],[2,True,True]):
            self.assertEqual(self.decide(9,1,3*SECOND,self.initial | {"B":v}),"refresh")
        self.assertEqual(self.decide(9,1,3*SECOND,current=False),"refresh")


class Evidence(unittest.TestCase):
    def setUp(self):
        self.records = load(next(Path(__file__).parent.glob("saleor26-*.jsonl")))
        self.groups = self.records[3:-3]
        self.single = next(g for g in self.groups if len(g["held"])==1)
        self.arm = self.single["trials"][1]

    def replay(self):
        with redirect_stdout(StringIO()):
            return audit(self.records)

    def reject(self):
        with self.assertRaises(AssertionError):
            self.replay()

    def test_run(self):
        report = self.replay()
        self.assertEqual(report["unsafe_restores"],0)
        self.assertEqual(report["restricted_commits"],0)
        self.assertEqual(report["existing_carts"],100)
        self.assertEqual(len(report["groups"]),16)
        self.assertEqual(report["zero_price_lines"],report["receipts"])
        for label, pair in report["paired"].items():
            share = str(pair["eligible"])
            self.assertEqual(pair["value_aware"]["value"],
                             report["strategies"][label]["modeled_value"][share])
            self.assertEqual(pair["value_aware"]["within_window_value"],
                             report["sensitivity"]["value_aware"]["by_share"][share]["within_10s"])

    def test_relabel(self):
        self.arm["detail"]["amounts"]["eligible"] = 8000
        self.reject()

    def test_changed_cutoff(self):
        self.arm["detail"]["checkpoint"] = SECOND
        self.reject()

    def test_early_recheck(self):
        self.arm["detail"]["checked"] = self.single["changes"][0]["committed"]
        self.reject()

    def test_changed_decision(self):
        self.arm["detail"]["action"] = "hold"
        self.reject()

    def test_lost_remainder(self):
        split = next(t for g in self.groups for t in g["trials"][:3] if t["result"]=="partial")
        split["reapproved"]["items"].clear()
        self.reject()

    def test_bad_consent(self):
        split = next(t for g in self.groups for t in g["trials"][:3] if t["result"]=="partial")
        split["detail"]["consent"] = ["ready",None]
        self.reject()

    def test_restricted_receipt(self):
        next(e for e in self.records[-2]["events"] if e[3]=="receipt")[2] = 1
        self.reject()

    def test_spurious_release(self):
        self.records[-2]["authority"]["A"]["events"][1][3]="block"
        self.reject()
