from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest
from audit28 import audit, load, timely_value
from calibrate28 import calibrate, best
from phase28 import Policy, SECOND


class Calibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Policy(calibrate())

    def test_frozen(self):
        self.assertEqual(self.policy.calibration["targets_ns"],
                         {"3":0,"6":SECOND,"10":5*SECOND})
        self.assertEqual(self.policy.target("reserve",3),210281437)

    def test_missing_evidence(self):
        with self.assertRaises(ValueError):
            best(3*SECOND,[SECOND],[],[SECOND])

    def test_earliest_tie(self):
        self.assertEqual(best(3*SECOND,[9*SECOND],[SECOND],[SECOND]),0)

    def test_customer_and_gate(self):
        initial = dict(A=[3,False,False],B=[2,True,False])
        def advise(now, state=initial, preference="flexible"):
            return self.policy.advise(initial,state,now,arm="value",patience=6,
                                      current=True,preference=preference)
        self.assertEqual(advise(SECOND-1),"wait")
        self.assertEqual(advise(SECOND),"split")
        self.assertEqual(advise(1,initial | {"A":[4,True,False]}),"full")
        self.assertEqual(advise(SECOND,initial | {"B":[3,False,False]}),"refresh")
        self.assertEqual(advise(SECOND,preference="together"),"wait")
        self.assertEqual(advise(1,preference="no_wait"),"split")
        self.assertEqual(advise(SECOND,preference="ask"),"choice")
        self.assertEqual(advise(6*SECOND),"abandoned")

    def test_value_boundary(self):
        row = dict(finish_ns=3*SECOND,limit_s=3,result="partial")
        self.assertEqual(timely_value(row),5000)
        self.assertEqual(timely_value(row | {"finish_ns":3*SECOND+1}),0)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.records = load(next(Path(__file__).parent.glob("saleor28-verified-*.jsonl")))
        self.timed = [t for g in self.records[3:-3] if len(g["held"])==1
                      for t in g["trials"] if t["arm"]=="value"]

    def replay(self):
        with redirect_stdout(StringIO()):
            return audit(self.records)

    def reject(self):
        with self.assertRaises(AssertionError):
            self.replay()

    def test_run(self):
        r = self.replay()
        self.assertEqual(len(r["rows"]),105)
        self.assertEqual(r["unsafe_restores"],0)
        self.assertEqual(r["restricted_commits"],0)
        self.assertEqual(r["zero_price_lines"],r["receipts"])

    def test_future_tuning(self):
        self.records[2]["calibration"]["targets_ns"]["6"] += 1
        self.reject()

    def test_shifted_dispatch_rule(self):
        self.timed[0]["detail"]["checkpoint"] += 1
        self.reject()

    def test_changed_deadline(self):
        self.timed[0]["detail"]["cutoff"] += 1
        self.reject()

    def test_removed_line(self):
        next(t for t in self.timed if t["result"]=="partial")["reapproved"]["items"].clear()
        self.reject()

    def test_missing_consent(self):
        self.records[-2]["consents"].pop()
        self.reject()

    def test_unsafe_restore(self):
        self.records[-2]["authority"]["A"]["events"][1][3]="block"
        self.reject()

    def test_restricted_commit(self):
        next(e for e in self.records[-2]["events"] if e[3]=="receipt")[2]=1
        self.reject()

    def test_paired_run(self):
        records = load(next(Path(__file__).parent.glob("saleor28-paired-*.jsonl")))
        with redirect_stdout(StringIO()):
            report = audit(records)
        self.assertEqual(report["timed_arms"], ["budget","value"])
        self.assertEqual(len(report["rows"]),42)
        self.assertEqual(report["existing_carts"],92)
        self.assertEqual(report["unsafe_restores"],0)
        self.assertEqual(report["restricted_commits"],0)
        self.assertEqual(report["zero_price_lines"],report["receipts"])
