"""Simulated patience. The advisor never grants consent or opens a listing."""
from random import Random
from phase25 import SECOND, WINDOW, advise as fixed

LIMITS = (3, 6, 10)
TIMED = ("immediate", "two", "four", "eight", "budget")
ARMS = TIMED + ("retry", "split")
CARTS = TIMED  # Names of the experimental carts for the shared order audit.


def schedule():
    rows = []
    for i, limit in enumerate(LIMITS):
        for j, (scenario, held, delay) in enumerate((
            ("release","A",.3), ("release","B",2.5), ("release","A",4.5),
            ("release","B",7), ("hold","A",0), ("hold","B",0), ("race","A",0))):
            rows.append(("AB" if (i+j)%2==0 else "BA", scenario, held, delay, limit))
    rows.extend([("AB","open","",0,10),("BA","both","AB",0,10)])
    Random(27001).shuffle(rows)
    return rows


def cases():
    return [row[:4] for row in schedule()]


def target(arm, patience):
    if type(patience) is not int or patience not in LIMITS or arm not in TIMED:
        raise ValueError("Unknown trial or patience limit")
    seconds = dict(immediate=0, two=2, four=4, eight=8, budget=min(8,patience-1))
    return seconds[arm]*SECOND


def advise(initial, observed, age_ns, *, arm, patience, current=False, preference="ask"):
    return decision(initial, observed, age_ns, target(arm, patience), patience, current, preference)


def decision(initial, observed, age_ns, cutoff, patience, current, preference):
    if type(age_ns) is not int or age_ns < 0:
        return "refresh"
    if age_ns >= patience*SECOND:
        return "abandoned"
    decision = fixed(initial, observed, age_ns, current=current, preference=preference)
    if preference != "flexible" or decision not in ("wait","split"):
        return decision
    return "wait" if age_ns < cutoff else "split"


def options(arm, index):
    patience = schedule()[index][-1]
    return dict(arm=arm,checkpoint=target(arm,patience),decide=advise,
                patience_ns=patience*SECOND, policy_args=dict(arm=arm,patience=patience))
