import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit10 import CASES, audit
from phase10 import Service, checkout, recover
from phase5 import A, B, C, D
from policy import ledger


class SplitTests(unittest.TestCase):
    def test_saved_evidence(self):
        path = Path(__file__).with_name("phase10-local.jsonl")
        rows = list(map(json.loads, path.read_text().splitlines()))
        self.assertEqual(len(rows), 2*len(CASES))
        for left, right in zip(rows[::2], rows[1::2]):
            self.assertEqual((left["budget"],right["budget"]), (0,1))
            self.assertEqual(left["case"],right["case"])
            self.assertEqual([t["state"]["events"] for t in left["trace"]],
                             [t["state"]["events"] for t in right["trace"]])
        for row in rows:
            prior = []
            total = 0
            quarantine = False
            for tick, sample in enumerate(row["trace"]):
                state = sample["state"]
                versions = state["versions"]
                self.assertEqual(versions[:len(prior)], prior)
                self.assertLessEqual(len(versions)-len(prior), 1)
                self.assertEqual(len(versions), state["opens"])
                history = list(map(tuple, state["events"]))
                self.assertEqual(bool(state["quarantine"]),
                                 row["case"] in ("sequence_gap","conflict"))
                self.assertEqual(sample["eligible"], not state["quarantine"]
                                 and ledger(history,False) == "restore")
                for v in versions[len(prior):]:
                    self.assertFalse(quarantine)
                    self.assertLessEqual(v, len(history))
                    self.assertEqual(ledger(history[:v],False), "restore")
                if state["active"]:
                    self.assertTrue(sample["eligible"])
                    self.assertEqual(state["active"],len(history))
                    self.assertEqual(versions[-1],state["active"])
                if sample["admitted"]:
                    self.assertTrue(state["active"])
                    total += 1
                self.assertEqual(state["admissions"],total)
                prior = versions
                quarantine = state["quarantine"]
        summaries = audit(rows)
        self.assertEqual([(s["denied_eligible"],s["calls"]) for s in summaries],
                         [(8,96),(7,109)])

    def test_block_between_shop_read_and_admission(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            source = Service(Path(tmp),"authority")
            stack.callback(source.stop)
            shop = Service(Path(tmp),"commerce")
            stack.callback(shop.stop)
            self.assertEqual(source.call("append",A,B),"recorded")
            self.assertEqual(recover(source,shop,1),["restored"])
            version = shop.call("read")
            self.assertEqual(source.call("append",C),"recorded")
            self.assertIs(source.call("checkout",version),False)
            self.assertEqual(source.call("activate",version),"stale")
            self.assertEqual(source.call("append",D),"recorded")
            self.assertFalse(checkout(source,shop))
            self.assertEqual(recover(source,shop,1),["restored"])
            self.assertTrue(checkout(source,shop))
            # Restart both database owners, then deliver an older block again.
            for svc in (shop,source):
                svc.stop()
                svc.start()
            self.assertEqual(source.call("append",C),"recorded")
            self.assertEqual(source.call("inspect")["versions"],[2,4])
            self.assertTrue(checkout(source,shop))
            self.assertEqual(source.call("append",(4,"docs",2,"block")),"review")
            source.stop()
            source.start()
            self.assertFalse(checkout(source,shop))
            self.assertEqual(recover(source,shop,1),["review"])


if __name__ == "__main__":
    unittest.main()
