"""Limit modeled downside while a newly promoted forecast gathers evidence."""
from phase17 import recommend
from phase21 import ActionRecovery


class GraduatedRecovery(ActionRecovery):
    def __init__(self, model, threshold=100):
        super().__init__(model, threshold)
        self.progress = {}
        self.observing = {}

    def _finish(self):
        old = self.model
        super()._finish()
        if self.model is not old:
            self.progress = {"A": 0, "B": 0}
            self.observing.clear()

    def start(self, key, listing, now):
        super().start(key, listing, now)
        if not self.alarm and (self.progress.get(listing, 4) < 4 or
                any(k == listing for k, _, _ in self.observing.values())):
            self.observing[key] = (listing, now, self.progress[listing])

    def release(self, key, now):
        if key in self.observing and now <= self.observing[key][1]:
            raise ValueError("Nonpositive duration")
        super().release(key, now)
        if key not in self.observing:
            return
        listing, start, _ = self.observing.pop(key)
        if self.alarm:
            return
        # A low-probability outcome restarts this listing's probation.
        probabilities = [p if now-start <= w else 1-p
                         for (k,w), p in self.rates.items() if k == listing]
        if not probabilities or min(probabilities) < .10:
            self.progress[listing] = 0
        else:
            self.progress[listing] = min(4, self.progress[listing]+1)

    def advise(self, listing, *, now, trusted=False, **cart):
        advice, reason = super().advise(listing, now=now, trusted=trusted, **cart)
        if advice.wait_score is None or listing not in self.progress:
            return advice, reason
        # Do not expand while another probationary hold is still unresolved.
        count = self.progress[listing]
        for k, _, opening in self.observing.values():
            if k == listing:
                count = min(count, opening)
        if count >= 4:
            return advice, reason
        total = cart["eligible_value"] + cart["held_value"]
        split = cart["eligible_value"] - cart.get("split_cost", 0)
        downside = max(0, split) if advice.action == "wait" else total-split
        if downside*10 <= (2 if count < 2 else 5)*total:
            return advice, reason
        return recommend(**{k:v for k,v in cart.items() if k != "age_s"}), "graduated_limit"
