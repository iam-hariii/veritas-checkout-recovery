import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from threading import Event, Thread
from phase14 import RetryQueue
from audit14 import audit, load


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.q = RetryQueue(10,lambda:self.now)
        self.item = dict(cart="1",profile="AB",decision="closed",end=0)

    def test_consent_and_deduplication(self):
        offer = self.q.offer
        self.assertFalse(offer(self.item,"x",authorized=False))
        for status in ("committed","unknown","error"):
            self.assertFalse(offer(dict(self.item,decision=status),"x",authorized=True))
        self.assertTrue(offer(self.item,"x",authorized=True))
        self.assertFalse(offer(self.item,"x",authorized=True))

    def test_no_dispatch_at_deadline(self):
        self.q.offer(self.item,"x",authorized=True)
        def check(profile):
            self.now = 10
            self.q.close()
            return {"A":2,"B":4}
        self.q.worker(check,self.fail)
        self.assertEqual(self.q.outcomes[0]["outcome"],"expired")

    def test_wakeup_and_no_second_retry(self):
        self.q.offer(self.item,"x",authorized=True)
        self.q.window = 10**10
        self.q.pending[0]["expires"]=10**10
        first = Event()
        checks=[]
        def check(profile):
            checks.append(profile)
            first.set()
            return None if len(checks)==1 else {"A":2,"B":4}
        def attempt(cid,profile):
            self.q.published()
            self.q.close()
            return dict(decision="stale")
        worker=Thread(target=self.q.worker,args=(check,attempt),daemon=True)
        worker.start()
        self.assertTrue(first.wait(2))
        self.q.published()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(checks,["AB","AB"])
        self.assertEqual([t["outcome"] for t in self.q.outcomes],["stale"])

    def test_shutdown(self):
        self.q.offer(self.item,"x",authorized=True)
        self.q.close()
        self.q.worker(self.fail,self.fail)
        self.assertEqual(self.q.outcomes[0]["outcome"],"window_closed")


class SavedTests(unittest.TestCase):
    def test_saved(self):
        paths=list(Path(__file__).parent.glob("saleor14-*.jsonl"))
        if not paths:
            self.skipTest("Awaiting Saleor evidence")
        for path in paths:
            records=load(path)
            with redirect_stdout(StringIO()):
                audit(records)
            ticket=next(t for t in records[4]["tickets"] if t["result"])
            ticket["dispatch"]=ticket["expires"]
            with self.assertRaises(AssertionError):
                audit(records)


if __name__=="__main__":
    unittest.main()
