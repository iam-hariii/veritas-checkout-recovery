"""Temporary, directional abstention after a surprising clearance outcome."""
from phase17 import recommend
from phase22 import GraduatedRecovery


class ContinuousRecovery(GraduatedRecovery):
    def __init__(self, model, threshold=100):
        super().__init__(model, threshold)
        self.cautions = {}
        self.episodes = {}
        self.sequence = 0

    def _finish(self):
        old = self.model
        super()._finish()
        if self.model is not old:
            self.cautions.clear()

    def start(self, key, listing, now):
        super().start(key, listing, now)
        self.sequence += 1
        self.episodes[key] = (listing, self.sequence)

    def release(self, key, now):
        super().release(key, now)
        del self.episodes[key]

    def _score(self, now, key, w, cleared):
        p = self.pending[key][w][1]
        super()._score(now, key, w, cleared)
        if self.alarm or self.previous is None:
            return
        listing, opened = self.episodes[key]
        scope = (listing, w)
        if (p if cleared else 1-p) <= .15:
            # Only a hold opened after this observation can clear the warning.
            action = "split" if cleared else "wait"
            # Warn a pooled peer once per local streak. After that peer sees
            # normal evidence, repeated surprises here cannot silence it again.
            previous = self.cautions.get(scope)
            if self.model.method[w] == "pooled" and (not previous or not previous[2]):
                peer = ("B" if listing == "A" else "A", w)
                self.cautions.setdefault(peer, (action, self.sequence, False))
            self.cautions[scope] = (action, self.sequence, True)
        elif scope in self.cautions and opened > self.cautions[scope][1]:
            del self.cautions[scope]

    def advise(self, listing, *, now, trusted=False, **cart):
        advice, reason = super().advise(listing, now=now, trusted=trusted, **cart)
        if advice.wait_score is not None:
            scope = (listing, cart.get("window_s", 10))
            warning = self.cautions.get(scope)
            if warning and warning[0] == advice.action:
                fallback = {k:v for k,v in cart.items() if k != "age_s"}
                return recommend(**fallback), "recent_surprise"
        return advice, reason
