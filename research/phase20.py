"""Offline, advisory-only recovery for an ordered, complete deployment stream."""
from statistics import mean

from phase18 import Forecaster, Hold, WINDOWS
from phase19 import Monitor


def metrics(model, rows):
    """Score frozen decisions on the Phase 19 cart grid, excluding unranked value."""
    rates = Monitor(model).rates
    loss = {w: [] for w in WINDOWS}
    ranked = regret = 0
    for row in rows:
        for w in WINDOWS:
            clear = row.seconds <= w
            loss[w].append((rates.get((row.listing, w), .5) - clear)**2)
            for value in (2000, 5000, 8000):
                decision, _ = model.rank(row.listing, supported=True, eligible=1, held=1,
                    eligible_value=value, held_value=10000-value, current=True,
                    preference="flexible", window_s=w)
                if decision.action != "choice":
                    payoff = dict(wait=10000*clear, split=value)
                    ranked += 1
                    regret += max(payoff.values()) - payoff[decision.action]
    return dict(brier={w: mean(values) for w, values in loss.items()},
                cases=len(rows)*9, ranked=ranked, regret=regret)


def evaluate(old, new, rows, *, allow_change=None):
    # Require useful coverage and lower loss without hiding a weak listing
    # or a reversal in the second half of the prospective sample.
    checks = []
    for half, sample in enumerate((rows[:len(rows)//2], rows[len(rows)//2:])):
        for listing in ("A", "B"):
            group = [r for r in sample if r.listing == listing]
            check = dict(half=half+1, listing=listing, holds=len(group), passed=False)
            checks.append(check)
            if len(group) < 12:
                continue
            before, after = metrics(old, group), metrics(new, group)
            a, b = before["brier"], after["brier"]
            check.update(before=before, after=after, passed=(
                all(b[w] <= .25 and (b[w] <= a[w] or
                    (allow_change is not None and allow_change(old, new, listing, w, b[w]-a[w])))
                    for w in WINDOWS)
                and mean(b.values()) + .01 <= min(.25, mean(a.values()))
                and after["ranked"] >= max(before["ranked"], after["cases"]*.5)
                and after["regret"] <= before["regret"]))
    return checks


class Recovery(Monitor):
    """Keep the incumbent latched until a frozen challenger passes fresh checks."""
    validate = staticmethod(evaluate)

    def __init__(self, model, threshold=100):
        super().__init__(model, threshold)
        self.threshold = threshold
        self.starts = {}
        self.batch = []
        self.shadow = None
        self.history = []

    def advance(self, now):
        super().advance(now)
        if self.shadow:
            self.shadow.advance(now)

    def start(self, key, listing, now):
        super().start(key, listing, now)
        if self.alarm and now > self.alarm["time"]:
            self.starts[key] = (now, listing)
            if self.shadow:
                self.shadow.start(key, listing, now)

    def release(self, key, now):
        if key in self.starts and now <= self.starts[key][0]:
            raise ValueError("Nonpositive duration")
        super().release(key, now)
        if key in self.starts:
            start, listing = self.starts.pop(key)
            self.batch.append((start, key, Hold(listing, now-start)))
            if self.shadow:
                self.shadow.release(key, now)
        # Drain all open holds before freezing or promoting. This prevents
        # short releases being selected ahead of unresolved long episodes.
        if not self.pending and len(self.batch) >= 64:
            self._finish()

    def _finish(self):
        batch = sorted(self.batch)
        self.batch = []
        rows = [r for _, _, r in batch]
        record = dict(time=self.time, keys=[key for _, key, _ in batch])
        self.history.append(record)
        if self.shadow is None:
            halves = rows[:len(rows)//2], rows[len(rows)//2:]
            if any(sum(r.listing == k for r in part) < 12
                   for part in halves for k in ("A", "B")):
                record.update(result="insufficient_development")
                return
            candidate = Forecaster(*halves)
            record.update(result="frozen", methods=candidate.method)
            self.shadow = Monitor(candidate, self.threshold)
            return

        shadow, self.shadow = self.shadow, None
        checks = self.validate(self.model, shadow.model, rows)
        record.update(result="rejected", checks=checks, shadow_alarm=shadow.alarm)
        if shadow.alarm or not all(c["passed"] for c in checks):
            return
        record.update(result="promoted", previous_alarm=self.alarm)
        self.model, self.rates = shadow.model, shadow.rates
        self.scores = shadow.scores.copy()
        self.alarm = None
