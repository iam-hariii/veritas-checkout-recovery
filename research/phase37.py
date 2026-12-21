"""Three-way crossover of existing-cart workloads. No changes to patience or advice."""
from random import Random
from phase35 import ReadPolicy

MODES = ("threads","joined","tuned")


def threshold(original, mode):
    if mode not in MODES or len(original)!=3 or any(type(v)!=int or v<=0 for v in original):
        raise ValueError("Expected active three-generation collection")
    young, middle, old = original
    return (young*4 if mode=="tuned" else young, middle, old)


class Policy(ReadPolicy):
    def __init__(self,repeat=False):
        self.repeat = repeat
        self.plans = [("AB","open","",0,10),("BA","both","AB",0,10)]
        self.modes = ["threads","joined"]
        cases = [(p,s,k,d,limit) for limit in self.LIMITS
                 for p,s,k,d in (("AB","hold","A",0),("BA","release","B",1 if repeat else .75),
                                  ("AB","race","A",0) if limit==6 else ("AB","release","A",3.5))]
        Random(37002 if repeat else 37001).shuffle(cases)
        for i,(profile,kind,held,delay,limit) in enumerate(cases):
            self.plans.extend([(profile[::-1] if repeat else profile,kind,held,delay,limit)]*3)
            offset = i%3
            sequence = MODES[offset:]+MODES[:offset]
            self.modes.extend(sequence[::-1] if repeat else sequence)
