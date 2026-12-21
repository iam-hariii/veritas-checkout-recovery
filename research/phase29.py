"""Phase 29 workloads. Keep the advisory rule fixed across implementation arms."""
from random import Random
from phase27 import SECOND, advise, target


class Policy:
    LIMITS = (3,6,10)
    TIMED = CARTS = ("immediate","budget")
    ARMS = TIMED + ("retry","split")
    target = staticmethod(target)
    advise = staticmethod(advise)

    def __init__(self, pilot=False, confirm=False):
        self.confirm = confirm
        self.pilot = pilot
        self.plans = [("AB","open","",0,10),("BA","both","AB",0,10)]
        self.modes = ["baseline","baseline"]
        if pilot:
            self.plans += [("AB","hold","A",0,6),("BA","release","B",.5,10),
                           ("AB","race","A",0,3)]
            self.modes += ["baseline"]*3
        else:
            pairs = [(p,kind,k,delay,limit) for limit in self.LIMITS
                     for p,kind,k,delay in (("AB","hold","A",0),
                       ("BA","release","B",.5),("AB","release","A",3.5),
                       ("BA","race","A",0))]
            if confirm:
                pairs = [(p[::-1],s,k,{.5:1,3.5:4}.get(d,d),limit) for p,s,k,d,limit in pairs]
            Random(29002 if confirm else 29001).shuffle(pairs)
            from itertools import permutations
            orders = list(permutations(("baseline","slim","scheduled")))
            if confirm:
                orders = [("slim","baseline"),("baseline","slim")]
            for i, row in enumerate(pairs):
                self.plans.extend([row]*len(orders[0]))
                self.modes.extend(orders[i%len(orders)])

    def schedule(self):
        return self.plans

    def cases(self):
        return [row[:4] for row in self.plans]

    def options(self, arm, index):
        patience = self.plans[index][-1]
        return dict(arm=arm,checkpoint=target(arm,patience),decide=advise,
                    patience_ns=patience*SECOND,policy_args=dict(arm=arm,patience=patience))

def project(document, fields, stage):
    """Skip duplicate line resolution. Purchase still verifies persisted lines."""
    if stage not in ("create","remove") or document.count(fields)!=1:
        raise ValueError("Unexpected split mutation")
    errors = "errors{code field}"
    return document.replace(fields, "checkout{id} "+errors if stage=="create" else errors)

