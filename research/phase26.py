"""Value-aware rechecks. Values are nonnegative integers in the same minor units."""
from random import Random
from phase25 import advise as fixed, SECOND, CHECKPOINT

# The balanced-value cohort shares the identical fixed-rule cart.
ARMS = ("fixed", "held_majority", "eligible_majority", "retry", "split")
CARTS = {"fixed": (5000,5000), "held_majority": (2000,8000),
         "eligible_majority": (8000,2000)}


def checkpoint(eligible, held):
    if type(eligible) is not int or type(held) is not int or min(eligible,held) < 0:
        raise ValueError("Expected nonnegative integer values")
    total = eligible + held
    if not total:
        return None
    if eligible*3 <= total:
        return 8*SECOND
    if held*3 <= total:
        return 2*SECOND
    return CHECKPOINT


def advise(initial, observed, age_ns, *, eligible, held, current=False, preference="ask"):
    action = fixed(initial, observed, age_ns, current=current, preference=preference)
    if preference != "flexible" or action not in ("split","wait"):
        return action
    target = checkpoint(eligible, held)
    if target is None:
        return "choice"
    return "wait" if age_ns < target else "split"


def cases():
    # Each profile includes releases around both sides of the fixed cutoff.
    plans = [(p, scenario, k, delay)
             for p in ("AB","BA")
             for scenario,k,delay in (
                ("open","",0),("both","AB",0),("race","A",0),
                ("hold","A",0),("hold","B",0),
                ("release","B",.25),("release","A",2.5),
                ("release","B",4.75),("release","A",6.25),
                ("release","B",8.5))]
    Random(26001).shuffle(plans)
    return plans
