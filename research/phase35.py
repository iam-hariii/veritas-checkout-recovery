"""Matched checkout placement. Do not change advice or limit traffic."""
from random import Random
from phase27 import SECOND, LIMITS, advise, target


class Policy:
    LIMITS = LIMITS
    TIMED = CARTS = tuple(f"cart{i}" for i in range(5))
    ARMS = TIMED + ("retry", "split")

    def __init__(self, repeat=False):
        self.repeat = repeat
        self.plans = [("AB","open","",0,10), ("BA","both","AB",0,10)]
        self.modes = ["threads","processes"]
        cases = [("BA","hold","A",0), ("AB","release","B",.75),
                 ("BA","race","A",0), ("AB","release","A",3.25)]
        if repeat:
            cases = [(profile[::-1],kind,held,{.75:1,3.25:4}.get(delay,delay))
                     for profile,kind,held,delay in cases]
        pairs = [(*case,p) for p in LIMITS for case in cases]
        Random(35002 if repeat else 35001).shuffle(pairs)
        for i,plan in enumerate(pairs):
            self.plans.extend([plan,plan])
            self.modes.extend(("processes","threads") if (i+repeat)%2 else ("threads","processes"))

    def schedule(self):
        return self.plans

    def cases(self):
        return [row[:4] for row in self.plans]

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


class ReadPolicy(Policy):
    # Both modes use threads. Cross over after each pair.
    TIMED = CARTS = ("cart0","cart1")
    ARMS = TIMED + ("retry","split")

    def __init__(self, repeat=False):
        self.repeat = repeat
        self.plans = [("AB","open","",0,10), ("BA","both","AB",0,10)]
        self.modes = ["threads","compact"]
        pairs = [("AB","hold","A",0,3), ("BA","release","B",.75,3),
                 ("BA","race","A",0,6), ("AB","release","A",.75,6),
                 ("BA","hold","B",0,10), ("AB","release","A",3.25,10)]
        Random(35102 if repeat else 35101).shuffle(pairs)
        for i,(profile,s,k,d,p) in enumerate(pairs):
            self.plans.extend([(profile[::-1] if repeat else profile,s,k,d,p)]*2)
            self.modes.extend(("compact","threads") if (i+repeat)%2 else ("threads","compact"))
