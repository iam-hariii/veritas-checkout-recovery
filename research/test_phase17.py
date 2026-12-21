import unittest
from phase17 import recommend
from audit17 import ROOT, load, simulate, replay


class AdviceTests(unittest.TestCase):
    def decide(self, **changes):
        options=dict(eligible=1,held=1,eligible_value=7000,held_value=3000,
                     current=True,preference="flexible",clearance_bp=5000)
        return recommend(**(options | changes)).action

    def test_stale(self):
        self.assertEqual(self.decide(current=False,preference="no_wait"),"refresh")

    def test_missing_forecast_or_preference(self):
        self.assertEqual(self.decide(clearance_bp=None),"choice")
        self.assertEqual(self.decide(preference="ask"),"choice")

    def test_boundaries(self):
        self.assertEqual(self.decide(eligible=0,eligible_value=0),"hold")
        self.assertEqual(self.decide(held=0,held_value=0),"full")
        self.assertEqual(self.decide(window_s=0,preference="together"),"hold")
        self.assertEqual(self.decide(window_s=0),"split")

    def test_constraints_override_score(self):
        self.assertEqual(self.decide(preference="together",clearance_bp=0),"wait")
        self.assertEqual(self.decide(preference="no_wait",clearance_bp=10000),"split")

    def test_threshold_and_cost(self):
        self.assertEqual(self.decide(clearance_bp=6999),"split")
        self.assertEqual(self.decide(clearance_bp=7000),"wait")
        self.assertEqual(self.decide(split_cost=2000),"wait")

    def test_invalid(self):
        for args in (dict(clearance_bp=-1),dict(clearance_bp=10001),dict(held=-1),
                     dict(split_cost=0.2),dict(eligible=0),dict(preference="default")):
            self.assertRaises(ValueError,self.decide,**args)

    def test_replay(self):
        rows=replay(load(ROOT/"saleor16-f3f92dba64.jsonl"))
        self.assertEqual(rows,load(ROOT/"phase17-replay.jsonl"))
        self.assertTrue(all(r["without_forecast"]=="choice" for r in rows))
        self.assertEqual([sum(r[p] for r in rows) for p in ("wait","split","recommend")],
                         [120000,120000,144000])

    def test_sensitivity(self):
        rows=simulate()
        self.assertEqual(rows,load(ROOT/"phase17-synthetic.jsonl"))
        for r in rows:
            t=r["totals"]
            if r["pref"]!="flexible":
                self.assertEqual(t["wait"],t["split"])
                self.assertEqual(t["recommend"],t["wait"])
            for result in t.values():
                self.assertLessEqual(result["purchases"],40)
            if r["mode"]=="calibrated":
                self.assertEqual(t["recommend"]["net"],max(t["wait"]["net"],t["split"]["net"]))


if __name__=="__main__":
    unittest.main()
