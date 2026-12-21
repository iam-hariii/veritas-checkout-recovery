from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import unittest

from audit29 import audit, load, validate_timing
from phase29 import Policy, project


class Design(unittest.TestCase):
    def test_balanced_schedule(self):
        p = Policy()
        for i in range(2,len(p.plans),3):
            self.assertEqual(len(set(p.plans[i:i+3])),1)
            self.assertEqual(set(p.modes[i:i+3]),{"baseline","scheduled","slim"})
        for offset in range(3):
            self.assertEqual(set(Counter(p.modes[2+offset::3]).values()),{4})

    def test_only_trim_return_fields(self):
        fields = "checkout{id lines{quantity}} errors{code field}"
        q = "mutation{checkoutCreate(input:$x){" + fields + "}}"
        self.assertEqual(project(q,fields,"create"),
                         "mutation{checkoutCreate(input:$x){checkout{id} errors{code field}}}")
        with self.assertRaises(ValueError):
            project(q,fields,"complete")
        with self.assertRaises(ValueError):
            project(q,"different","remove")

    def test_pilot(self):
        records = load(next(Path(__file__).parent.glob("saleor29-pilot-*.jsonl")))
        with redirect_stdout(StringIO()):
            self.assertTrue(audit(records)["pilot"])


class Evidence(unittest.TestCase):
    def setUp(self):
        self.r = load(next(Path(__file__).parent.glob("saleor29-verified-*.jsonl")))
        self.split = next(t for g in self.r[3:-3] if g["mode"]=="slim"
                          for t in g["trials"][:2] if t["result"]=="partial")

    def replay(self):
        with redirect_stdout(StringIO()):
            return audit(self.r)

    def reject(self):
        with self.assertRaises(AssertionError):
            self.replay()

    def test_audited(self):
        report = self.replay()
        self.assertFalse(report["pilot"])
        self.assertEqual(report["unsafe_restores"],0)
        self.assertEqual(report["restricted_commits"],0)
        self.assertEqual(report["receipts"], report["zero_price_lines"])
        self.assertEqual(report["existing_carts"],152)
        for section in report["modes"].values():
            self.assertEqual(section["total"]["carts"],24)

    def test_missing_approval_stage(self):
        self.split["detail"]["timing"]["wall"].pop("admission")
        self.reject()

    def test_unmeasured_optimization(self):
        self.split["detail"]["timing"]["projected"]=[]
        self.reject()

    def test_changed_interval(self):
        next(g for g in self.r[3:-3] if g["mode"]=="scheduled")["interval"]=.005
        self.reject()

    def test_corrupt_timer(self):
        self.split["detail"]["timing"]["sql"]["complete"]=10**20
        self.reject()

    def test_retention(self):
        self.split["reapproved"]["items"].clear()
        self.reject()

    def test_restricted_commit(self):
        next(e for e in self.r[-2]["events"] if e[3]=="receipt")[2]=1
        self.reject()

    def test_authority(self):
        self.r[-2]["authority"]["A"]["events"][1][3]="block"
        self.reject()

    def test_missing_consent(self):
        self.r[-2]["consents"].pop()
        self.reject()

    def test_confirmation(self):
        records = load(next(Path(__file__).parent.glob("saleor29-confirm-*.jsonl")))
        with redirect_stdout(StringIO()):
            report = audit(records)
        self.assertTrue(report["confirm"])
        self.assertEqual(report["existing_carts"],104)
        self.assertEqual(report["unsafe_restores"],0)
        self.assertEqual(report["restricted_commits"],0)
        modes = report["modes"]
        self.assertLess(modes["slim"]["partial"]["median_query_count"],
                        modes["baseline"]["partial"]["median_query_count"])
        self.assertEqual(modes["slim"]["paired"]["partial"]["n"],16)
