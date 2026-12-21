import json
from pathlib import Path
import unittest

from phase39 import replacement, matches
from audit39 import audit, load


class Rules(unittest.TestCase):
    def test_no_downgrade_or_substitution(self):
        terms=dict(versions={"A":4})
        for v in (None,{},{"B":6},{"A":4},{"A":2},{"A":6,"B":4},{"A":True},{"A":"6"}):
            self.assertIsNone(replacement(terms,v))

    def test_no_mutation(self):
        terms=dict(versions={"A":2},lines={"A":["pk",1]},amount=0)
        offer=replacement(terms,{"A":4})
        self.assertEqual(offer,dict(terms,versions={"A":4}))
        offer["lines"]["A"][1]=2
        self.assertEqual(terms["lines"]["A"][1],1)

    def test_strict_consent(self):
        original={"amount":0,"quantity":1}
        self.assertTrue(matches({"quantity":1,"amount":0},original))
        for v in ({"amount":False,"quantity":1},{"amount":0,"quantity":True},None,
                  {"amount":0},{"amount":0,"quantity":float("nan")}):
            self.assertFalse(matches(v,original))


class Evidence(unittest.TestCase):
    def setUp(self):
        self.data=load(next(Path(__file__).parent.glob("saleor39-verified-*.jsonl")))
        self.trials={g["case"]:g["candidate"] for g in self.data[3:-2]}

    def test_replay(self):
        for prefix in ("verified","repeat"):
            path=next(Path(__file__).parent.glob(f"saleor39-{prefix}-*.jsonl"))
            result=audit(load(path))
            self.assertEqual(result["repeat"],prefix=="repeat")
            self.assertEqual(result["unsafe_restores"],0)
            self.assertEqual(result["restricted_commits"],0)
            self.assertEqual(dict(result,source=path.name),json.loads(path.with_suffix(".report.json").read_text()))

    def reject(self):
        with self.assertRaises(AssertionError):
            audit(self.data)

    def test_no_silent_renewal(self):
        self.trials["renew"]["confirmed"]=False
        self.reject()

    def test_no_second_winner(self):
        for answer in self.trials["double"]["answers"]:
            answer["state"]="renewed"
        self.reject()

    def test_rolled_back_child(self):
        self.trials["during_release"]["tries"][0]["child"]["orders"]=["duplicate"]
        self.reject()

    def test_no_expiry_extension(self):
        next(t for t in self.data[-2]["tickets"] if t[-2])[-1]=False
        self.reject()

    def test_no_duplicate_orders(self):
        self.data[-2]["orders"].append(self.data[-2]["orders"][0])
        self.reject()

    def test_no_stale_receipt(self):
        self.data[-2]["receipts"][0][-1]-=2
        self.reject()

    def test_no_loss_of_retained_item(self):
        self.trials["renew"]["reapproved"]["items"]={}
        self.reject()

class BusinessOutcomes(unittest.TestCase):
    def test_matched_carts(self):
        from summary39 import summary
        report = summary()
        self.assertEqual(report["lost_orders"],0)
        self.assertEqual(report["additional_orders"],6)
        self.assertEqual(report["prior_timed_race_outcomes"]["stale"],6)
        self.assertEqual(json.loads(json.dumps(report)),
                         json.loads(Path(__file__).with_name("phase39-report.json").read_text()))
