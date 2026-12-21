import json
import unittest
from audit18 import ROOT, build, extract
from phase18 import Forecaster, REGIME, estimate


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=Forecaster(extract("train"),extract("validation"))
        cls.report=build()

    def advice(self, listing="A",regime=REGIME,**changes):
        cart=dict(current=True,eligible=1,held=1,eligible_value=5000,held_value=5000,
                  preference="flexible",window_s=5)
        return self.model.advise(listing,regime,**(cart|changes))[0].action

    def test_replay(self):
        self.assertEqual(json.loads(json.dumps(self.report)),json.loads(
            (ROOT/"phase18-report.json").read_text()))

    def test_run_isolation(self):
        self.assertEqual(len(set(self.report["files"].values())),4)
        self.assertEqual(len(self.model.rows),24)
        self.assertEqual(self.report["test"]["n"],14)
        self.assertEqual(self.report["shift"]["n"],10)
        self.assertEqual(self.model.method,{5:"listing",10:"pooled",30:"pooled"})

    def test_abstain(self):
        for updates in (dict(listing="C"),dict(regime="unknown"),dict(held=2),
                        dict(window_s=7),dict(age_s=1),dict(preference="ask")):
            self.assertEqual(self.advice(**updates),"choice")
        self.assertEqual(self.advice(current=False),"refresh")
        self.assertEqual(self.advice(held=0,held_value=0),"full")
        self.assertEqual(self.advice(eligible=0,eligible_value=0),"hold")

    def test_customer_constraints(self):
        self.assertEqual(self.advice(preference="together"),"wait")
        self.assertEqual(self.advice(preference="no_wait"),"split")
        self.assertRaises(ValueError,self.advice,clearance_bp=10000)

    def test_bounds(self):
        self.assertIsNone(estimate(self.model.rows,5,age=1000))
        for w in (5,10,30):
            f=estimate(self.model.rows,w)
            self.assertTrue(0<=f["low"]<=f["probability"]<=f["high"]<=1)

    def test_uncertainty_and_shift(self):
        m=self.report["test"]["metrics"][5]
        self.assertEqual(m["ranked"],22)
        self.assertEqual(m["value"],dict(payoff=168000,wait=130000,split=104000))
        self.assertLess(m["selected_brier"],0.25)
        self.assertGreater(self.report["shift"]["metrics"][5]["selected_brier"],0.25)
        for r in self.report["shift"]["details"]:
            self.assertEqual(r["action"],"choice")
            self.assertIsNone(r["payoff"])


if __name__=="__main__":
    unittest.main()
