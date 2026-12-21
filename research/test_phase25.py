"""Policy boundaries and tamper checks for the matched Saleor run."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from audit25 import load, audit
from phase25 import advise, CHECKPOINT, WINDOW


class Decisions(unittest.TestCase):
    def setUp(self):
        self.initial = {"A":[3,False,False],"B":[2,True,False]}

    def offer(self, age=CHECKPOINT, state=None, preference="flexible"):
        return advise(self.initial, self.initial if state is None else state,
                      age, current=True, preference=preference)

    def test_time_boundaries(self):
        self.assertEqual(self.offer(CHECKPOINT-1),"wait")
        self.assertEqual(self.offer(),"split")
        self.assertEqual(self.offer(WINDOW),"refresh")
        self.assertEqual(self.offer(-1),"refresh")

    def test_current_release_only(self):
        for seq, action in ((4,"full"),(3,"refresh"),(6,"refresh")):
            self.assertEqual(self.offer(1,self.initial | {"A":[seq,True,False]}), action)
        self.assertEqual(self.offer(state=self.initial | {"A":[4,False,False]}),"refresh")

    def test_customer_preference(self):
        self.assertEqual(self.offer(preference="ask"),"choice")
        self.assertEqual(self.offer(preference="together"),"wait")
        self.assertEqual(self.offer(1,preference="no_wait"),"split")
        self.assertEqual(advise(self.initial,self.initial,CHECKPOINT),"refresh")

    def test_second_restriction(self):
        for state in ([3,False,False],[4,True,False],[2,True,True],None):
            self.assertEqual(self.offer(state=self.initial | {"B":state}),"refresh")
        self.assertEqual(self.offer(state={}),"refresh")


class Evidence(unittest.TestCase):
    def setUp(self):
        self.records = load(next(Path(__file__).parent.glob("saleor25-verified-*.jsonl")))
        self.groups = self.records[3:-3]
        self.split = next(g["trials"][0] for g in self.groups
                          if g["trials"][0]["result"]=="partial")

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
        self.assertEqual(report["existing_carts"],54)
        self.assertEqual(sum(report["actions"].values()),14)

    def test_changed_advice(self):
        self.split["detail"]["action"]="full"
        self.reject()

    def test_stale_cart(self):
        self.split["detail"]["same"]=False
        self.reject()

    def test_missing_consent(self):
        self.split["detail"]["consent"]=["ready",None]
        self.reject()

    def test_lost_remainder(self):
        self.split["reapproved"]["items"].clear()
        self.reject()

    def test_invented_opening(self):
        self.records[-2]["authority"]["A"]["events"][1][3]="block"
        self.reject()

    def test_restricted_receipt(self):
        next(e for e in self.records[-2]["events"] if e[3]=="receipt")[2]=1
        self.reject()

    def test_reused_cart(self):
        self.groups[0]["existing"].reverse()
        self.reject()

    def test_late_decision(self):
        self.split["detail"]["decision_time"] = self.split["finish"]+1
        self.reject()

    def test_changed_recheck(self):
        self.split["detail"]["state"]["A"][0]+=1
        self.reject()

    def test_hidden_discount(self):
        self.records[-2]["prices"][0][3] = "-30.000"
        self.reject()
