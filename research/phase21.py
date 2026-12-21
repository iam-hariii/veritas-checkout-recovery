"""Limit unnecessary advisory pauses when a small forecast change has no action cost."""
from phase17 import recommend

from phase18 import WINDOWS
from phase20 import Recovery, evaluate


def actions(model, listing, window):
    return tuple(model.rank(listing, supported=True, eligible=1, held=1,
                            eligible_value=v, held_value=10000-v, current=True,
                            preference="flexible", window_s=window)[0].action
                 for v in (2000, 5000, 8000))


def allow_change(old, new, listing, window, increase):
    return increase <= .01 and actions(old, listing, window) == actions(new, listing, window)


class ActionRecovery(Recovery):
    def __init__(self, model, threshold=100):
        super().__init__(model, threshold)
        self.guarded = set()
        self.previous = None

    @staticmethod
    def validate(old, new, rows):
        checks = evaluate(old, new, rows, allow_change=allow_change)
        for check in checks:
            if "before" in check:
                a, b = check["before"]["brier"], check["after"]["brier"]
                check["worse_windows"] = [w for w in WINDOWS if b[w] > a[w]]
        return checks

    def _finish(self):
        old = self.model
        super()._finish()
        if self.model is not old:
            self.previous = old
            self.guarded = {(c["listing"], w) for c in self.history[-1]["checks"]
                            for w in c["worse_windows"]}

    def advise(self, listing, *, now, trusted=False, **cart):
        advice, reason = super().advise(listing, now=now, trusted=trusted, **cart)
        # The validation grid cannot cover every value ratio or split cost.
        # Abstain if a tolerated regression would change this actual decision.
        if (advice.wait_score is not None and
                (listing, cart.get("window_s", 10)) in self.guarded):
            original, _ = self.previous.rank(listing, supported=True, **cart)
            if original.action != advice.action:
                fallback = {k:v for k,v in cart.items() if k != "age_s"}
                return recommend(**fallback), "forecast_disagreement"
        return advice, reason
