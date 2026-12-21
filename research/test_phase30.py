import unittest
from time import monotonic_ns
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from phase30 import Admission, SECOND, Policy


class QueueTests(unittest.TestCase):
    def test_limits(self):
        for args in [(True,0),(0,2),(1,-1),(2,0.5)]:
            with self.assertRaises(ValueError):
                Admission(*args)

    def test_busy_expired_and_exception_release(self):
        gate=Admission(1,0)
        deadline=monotonic_ns()+10*SECOND
        with self.assertRaises(RuntimeError):
            with gate.slot(deadline,{}) as state:
                self.assertEqual(state,"admitted")
                with gate.slot(deadline,{}) as busy:
                    self.assertEqual(busy,"busy")
                raise RuntimeError()
        self.assertEqual(gate.active,0)
        with gate.slot(monotonic_ns(),{}) as expired:
            self.assertEqual(expired,"expired")

    def test_drain_wakes_waiter(self):
        gate=Admission(1,1)
        deadline=monotonic_ns()+30*SECOND
        waiting=Event()
        wait=gate.changed.wait
        def signal(timeout):
            waiting.set()
            return wait(timeout)
        gate.changed.wait=signal
        def request():
            with gate.slot(deadline,{}) as state:
                return state
        with ThreadPoolExecutor(1) as pool:
            with gate.slot(deadline,{}):
                job=pool.submit(request)
                self.assertTrue(waiting.wait(10))
                self.assertEqual(request(),"busy")
                gate.drain()
                self.assertEqual(job.result(10),"draining")
                self.assertEqual(gate.active,1)
        self.assertEqual(request(),"draining")
        self.assertFalse(gate.queue or gate.active)

    def test_matching(self):
        for scaled,count in [(False,26),(True,20)]:
            p=Policy(scaled)
            self.assertEqual(len(p.plans),count)
            for i in range(2,count,2):
                self.assertEqual(p.plans[i],p.plans[i+1])
                self.assertEqual(set(p.modes[i:i+2]),{"control","limited"})
