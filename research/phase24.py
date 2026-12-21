"""Live shadow advice. No cart writes or gate changes."""
from phase17 import recommend
from phase18 import Forecaster, Hold
from phase22 import GraduatedRecovery
from phase23 import ContinuousRecovery


class Advisor:
    def __init__(self, samples, mode="fresh"):
        model = Forecaster(*[[Hold(*h) for h in group] for group in samples])
        if mode not in ("fresh", "warm22", "warm23"):
            raise ValueError(mode)
        self.monitor = GraduatedRecovery(model) if mode == "warm22" else ContinuousRecovery(model)
        if mode != "fresh":
            # Alternate initial condition only. No Saleor events or writes.
            m = self.monitor
            for i in range(138):
                t = m.time+1
                key = "synthetic-"+str(i)
                m.start(key, "A" if i < 2 else "AB"[i%2], t)
                m.release(key, t+15)
            assert m.history[-1]["result"] == "promoted" and not m.alarm
            assert m.progress == {"A":4, "B":4}
        self.offset = self.monitor.time+1
        self.origin = None

    def predict(self, index, held, changes):
        if len(held) != 1:
            rec = recommend(eligible=2-len(held), held=len(held), eligible_value=0,
                            held_value=0, current=True, preference="flexible")
            return [{"action":rec.action}]
        start = changes[0]["committed"]
        if self.origin is None:
            self.origin = start
        t = self.offset+(start-self.origin)/1e9
        self.monitor.start(str(index), held, t)
        results = []
        for value in (2000,5000,8000):
            rec, reason = self.monitor.advise(held, now=t, trusted=True,
                preference="flexible", current=True, eligible=1, held=1,
                eligible_value=value, held_value=10000-value, window_s=10)
            results.append(dict(value=value, action=rec.action, reason=reason))
        return results

    def finish(self, index, held, changes):
        if len(held) == 1:
            opening = next(x for x in changes if x["key"] == held and x["seq"]%2 == 0)
            self.monitor.release(str(index), self.offset+(opening["end"]-self.origin)/1e9)
