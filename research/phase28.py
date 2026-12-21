"""Frozen Phase 28 policies. The live advisor receives no future events."""
from random import Random
from phase25 import SECOND
from phase27 import LIMITS, decision


class Policy:
    LIMITS = LIMITS
    TIMED = ("immediate","four","budget","reserve","value")
    ARMS = TIMED + ("retry","split")
    CARTS = TIMED

    def __init__(self, calibration):
        self.calibration = calibration

    @staticmethod
    def schedule():
        plans = []
        for i, limit in enumerate(LIMITS):
            for j, (scenario, held, delay) in enumerate((
                ("release","B",.6), ("release","A",1.75),
                ("release","B",3.75), ("release","A",6.5),
                ("hold","B",0), ("hold","A",0), ("race","A",0))):
                plans.append(("BA" if (i+j)%2 else "AB",scenario,held,delay,limit))
        plans.extend([("AB","open","",0,10),("BA","both","AB",0,10)])
        Random(28001).shuffle(plans)
        return plans

    def cases(self):
        return [p[:4] for p in self.schedule()]

    def target(self, arm, patience):
        if type(patience) is not int or patience not in LIMITS or arm not in self.TIMED:
            raise ValueError("Unknown arm or deadline")
        if arm == "reserve":
            return max(0,patience*SECOND-self.calibration["p80_split_ns"])
        if arm == "value":
            return self.calibration["targets_ns"][str(patience)]
        return dict(immediate=0,four=4,budget=min(8,patience-1))[arm]*SECOND

    def advise(self, initial, observed, age_ns, *, arm, patience, current=False, preference="ask"):
        return decision(initial, observed, age_ns, self.target(arm,patience),
                        patience, current, preference)

    def options(self, arm, index):
        patience = self.schedule()[index][-1]
        return dict(arm=arm, checkpoint=self.target(arm,patience), decide=self.advise,
                    patience_ns=patience*SECOND, policy_args=dict(arm=arm,patience=patience))

class PairedPolicy(Policy):
    """Two timed workers plus the original controls and background workers."""
    TIMED = ("budget","value")
    ARMS = TIMED + ("retry","split")
    CARTS = TIMED
