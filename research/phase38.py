"""Same deadlines and consent across cold and reusable checkout workers."""
from random import Random
from phase27 import decision, SECOND
from phase35 import ReadPolicy


class Policy(ReadPolicy):
    LIMITS = (1,3,6,10)

    def __init__(self,repeat=False):
        self.repeat = repeat
        self.plans = [("AB","open","",0,10),("BA","both","AB",0,10)]
        self.modes = ["cold","cold"]
        pairs = [(profile,kind,key,delay,p) for p in self.LIMITS
                 for profile,kind,key,delay in (
                     ("AB","hold","A",0),("BA","release","B",1 if repeat else .75),
                     ("AB","race","A",0) if p in (3,6) else ("BA","release","A",3.5))]
        Random(38002 if repeat else 38001).shuffle(pairs)
        for i,(profile,kind,key,delay,p) in enumerate(pairs):
            self.plans.extend([(profile[::-1] if repeat else profile,kind,key,delay,p)]*2)
            self.modes.extend(("reuse","cold") if (i+repeat)%2 else ("cold","reuse"))

    def target(self,arm,patience):
        if patience==1:
            if arm not in self.TIMED:
                raise ValueError("Unknown arm")
            return 0
        return super().target(arm,patience)

    def advise(self,initial,observed,age_ns,*,arm,patience,current=False,preference="ask"):
        return decision(initial,observed,age_ns,self.target(arm,patience),patience,current,preference)


def reusable(*,autocommit,atomic,rollback,errors,pending,age_ns,idle_ns=None):
    return (autocommit is True and atomic is False and rollback is False
            and errors is False and pending is False and type(age_ns) is int
            and 0<=age_ns<(600 if idle_ns is None else 3600)*SECOND
            and (idle_ns is None or (type(idle_ns) is int and 0<=idle_ns<=age_ns
                                     and idle_ns<600*SECOND)))
