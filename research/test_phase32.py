import unittest
from pathlib import Path
import json
from phase32 import audit,verify


class PressureTests(unittest.TestCase):
    def test_pressure(self):
        path=next(Path(__file__).parent.glob("queue32-??????????.json"))
        runs=json.loads(path.read_text())
        self.assertEqual(audit(runs),json.loads(path.with_suffix(".report.json").read_text()))
        row=next(r for r in runs[0]["rows"] if r[-1]=="admitted")
        row[2]=row[1]
        with self.assertRaises(AssertionError):
            verify(runs[0])

    def test_overlap(self):
        with self.assertRaises(AssertionError):
            verify(dict(capacity=1,workers=2,per_worker=1,peak=1,
                        rows=[[1,10,2,7,"admitted"],[3,10,4,9,"admitted"]]))
