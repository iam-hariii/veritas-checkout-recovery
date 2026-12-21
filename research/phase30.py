"""Process-local, bounded admission. A slot is never authorization."""
from collections import deque
from contextlib import contextmanager
from random import Random
from threading import Condition
from time import monotonic_ns

from phase27 import SECOND, LIMITS, advise, target


class Admission:
    def __init__(self, capacity, backlog):
        if type(capacity) is not int or capacity < 1 or type(backlog) is not int or backlog < 0:
            raise ValueError("Invalid admission limits")
        self.capacity, self.backlog = capacity, backlog
        self.changed = Condition()
        self.queue = deque()
        self.active = 0
        self.peak = 0
        self.closed = False

    def drain(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()

    def _enter(self, deadline, record):
        key = object()
        with self.changed:
            record.update(requested=monotonic_ns(), depth=len(self.queue))
            if self.closed:
                return "draining"
            if record["requested"] >= deadline:
                return "expired"
            if (self.queue or self.active >= self.capacity) and len(self.queue) >= self.backlog:
                return "busy"
            self.queue.append(key)
            try:
                while True:
                    now = monotonic_ns()
                    if self.closed:
                        return "draining"
                    if now >= deadline:
                        return "expired"
                    if self.queue[0] is key and self.active < self.capacity:
                        record["entered"] = now
                        self.active += 1
                        self.peak = max(self.peak,self.active)
                        return "admitted"
                    self.changed.wait((deadline-now)/SECOND)
            finally:
                self.queue.remove(key)
                self.changed.notify_all()

    @contextmanager
    def slot(self, deadline, record):
        if type(deadline) is not int or record:
            raise ValueError("Fresh evidence and integer deadline required")
        state = self._enter(deadline,record)
        record["state"] = state
        try:
            yield state
        finally:
            with self.changed:
                record["left"] = monotonic_ns()
                if state=="admitted":
                    self.active -= 1
                    self.changed.notify_all()


class Policy:
    LIMITS = LIMITS

    def __init__(self, scale=False):
        self.scale = scale
        self.TIMED = self.CARTS = tuple(f"cart{i}" for i in range(12 if scale else 5))
        self.ARMS = self.TIMED + ("retry","split")
        self.plans = [("AB","open","",0,10), ("BA","both","AB",0,10)]
        self.modes = ["control","control"]
        scenarios = [("hold","A",0), ("release","B",.75), ("race","A",0)]
        if not scale:
            scenarios.append(("release","A",3.25))
        pairs = [("AB" if i%2 else "BA",s,k,d,p) for p in LIMITS
                 for i,(s,k,d) in enumerate(scenarios)]
        Random(32001 if scale else 30001).shuffle(pairs)
        for i, plan in enumerate(pairs):
            self.plans.extend([plan,plan])
            self.modes.extend(("limited","control") if i%2 else ("control","limited"))

    def schedule(self):
        return self.plans

    def cases(self):
        return [row[:4] for row in self.plans]

    def admission(self,index):
        width = len(self.TIMED)
        return Admission(2 if self.modes[index]=="limited" else width,width)

    def strategy(self,arm):
        return "immediate" if self.TIMED.index(arm)%2==0 else "budget"

    def target(self,arm,patience):
        return target(self.strategy(arm),patience)

    def advise(self,*args,arm,**kwargs):
        return advise(*args,arm=self.strategy(arm),**kwargs)

    def options(self,arm,index):
        p = self.plans[index][-1]
        return dict(arm=arm,checkpoint=self.target(arm,p),decide=self.advise,
                    patience_ns=p*SECOND,policy_args=dict(arm=arm,patience=p))
