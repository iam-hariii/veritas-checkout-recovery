import json
import unittest
import phase34


class ReplayTests(unittest.TestCase):
    def test_saved_results(self):
        actual = phase34.run()
        self.assertEqual(actual,json.loads((phase34.ROOT/"phase34-report.json").read_text()))
        for experiment in actual.values():
            rules = experiment["deadline_rules"]
            self.assertEqual(len({tuple(r["limited_at_seconds"]) for r in rules}),8)
            self.assertFalse(any(r["qualifies"] for r in rules))
            self.assertEqual(experiment["unsafe_restores"],0)
            self.assertEqual(experiment["restricted_commits"],0)

    def test_incomplete_pairs(self):
        with self.assertRaises(AssertionError):
            phase34.compare([],phase34.Policy())

    def test_costs_are_independent(self):
        base = dict(carts=5, orders=4, on_time=1, abandoned=0,
                    eventual_value={"2000":100}, on_time_value={"2000":50})
        better = dict(base,on_time=2)
        self.assertTrue(phase34.improves(better,base))
        for key,value in (("orders",3),("abandoned",1),("carts",4),
                          ("eventual_value",{"2000":99}),("on_time_value",{"2000":49})):
            self.assertFalse(phase34.improves(dict(better,**{key:value}),base))
