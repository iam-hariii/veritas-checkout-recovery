"""Pair whole workload groups, retaining the Phase 35 advice and deadlines."""
from random import Random
from phase35 import ReadPolicy


class Policy(ReadPolicy):
    def __init__(self, repeat=False):
        self.repeat = repeat
        self.plans = [("AB","open","",0,10),("BA","both","AB",0,10)]
        self.modes = ["threads","joined"]
        pairs = [("AB","hold","A",0,p) for p in self.LIMITS]
        pairs += [("BA","release","B",.75 if not repeat else 1,p) for p in self.LIMITS]
        pairs += [("BA","race","A",0,6),("AB","release","A",3.5,10)]
        Random(36002 if repeat else 36001).shuffle(pairs)
        for i,(profile,kind,held,delay,p) in enumerate(pairs):
            self.plans.extend([(profile[::-1] if repeat else profile,kind,held,delay,p)]*2)
            self.modes.extend(("joined","threads") if (i+repeat)%2 else ("threads","joined"))


# The document is static. Only IDs from the locked source and checked child are bound.
JOINED = """mutation FinishSplit($child:ID!, $source:ID!, $line:ID!) {
    checkoutComplete(id:$child) {
        order { id total { gross { amount currency } } lines { quantity variant { id } } }
        confirmationNeeded errors { code field }
    }
    checkoutLinesDelete(id:$source,linesIds:[$line]) { errors { code field } }
}"""
