import json
import unittest
from audit19 import ROOT, build, extract, Forecaster, Monitor


class DriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=Forecaster(extract("train"),extract("validation"))

    def setUp(self):
        self.m=Monitor(self.model)
        self.cart=dict(eligible=1,held=1,eligible_value=5000,held_value=5000,
                       current=True,preference="flexible",window_s=10)

    def test_inclusive_deadline(self):
        self.m.start("a","A",0)
        self.m.advance(5)
        self.assertFalse(self.m.log)
        self.m.release("a",5)
        self.assertTrue(all(x["cleared"] for x in self.m.log))

    def test_overlapping(self):
        self.m.start("a","A",0)
        self.m.start("b","B",2)
        self.m.release("b",4)
        self.m.advance(10.1)
        self.assertEqual(len(self.m.log),5)
        self.m.release("a",12)
        self.assertEqual([x["cleared"] for x in self.m.log if x["hold"]=="a"],[False,False,True])
        self.assertRaises(ValueError,self.m.release,"a",13)
        self.assertRaises(ValueError,self.m.start,"a","A",14)
        self.assertRaises(ValueError,self.m.advance,11)

    def test_slow_and_latched(self):
        for i in range(4):
            self.m.start(str(i),"A",i)
        self.m.advance(15)
        self.assertEqual(self.m.alarm["direction"],"slower")
        for i in range(4):
            self.m.release(str(i),16)
        advice,reason=self.m.advise("A",now=17,trusted=True,**self.cart)
        self.assertEqual((advice.action,reason),("choice","drift"))
        self.cart["preference"]="together"
        self.assertEqual(self.m.advise("A",now=17,trusted=True,**self.cart)[0].action,"wait")
        self.cart["current"]=False
        self.assertEqual(self.m.advise("A",now=17,trusted=True,**self.cart)[0].action,"refresh")

    def test_fast(self):
        for i in range(8):
            self.m.start(str(i),"B",i*3)
            self.m.release(str(i),i*3+1)
        self.assertEqual(self.m.alarm["direction"],"faster")

    def test_scope(self):
        self.assertEqual(self.m.advise("A",now=0,**self.cart)[0].action,"choice")
        self.assertEqual(self.m.advise("A",now=0,trusted=True,**self.cart)[0].action,"wait")
        self.assertRaises(ValueError,self.m.start,"a","unknown",1)

    def test_replay(self):
        r=build()
        self.assertEqual(r,json.loads((ROOT/"phase19-report.json").read_text()))
        self.assertEqual(r["summary"]["stable"]["withheld"],0)
        self.assertEqual(r["summary"]["shift"]["withheld"],38)
        self.assertEqual(len(r["observations"]),72)
        self.assertEqual(len({(x["hold"],x["window"]) for x in r["observations"]}),72)
        self.assertTrue(all(x["action"]=="choice" for x in r["decisions"]
                            if x["time"]>r["alarm"]["time"]))


if __name__=="__main__":
    unittest.main()
