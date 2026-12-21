"""One controller per listing and channel, called serially by its recovery worker."""
from dataclasses import dataclass
from math import isfinite

from phase6 import recover


@dataclass
class RetryController:
    """Skip a bounded number of stale opportunities after a failed fresh attempt."""

    cooldown: int = 2
    threshold: int = 1
    remaining: int = 0
    failures: int = 0

    def __post_init__(self):
        if type(self.threshold) is not int or self.threshold < 1:
            raise ValueError("Invalid failure threshold")
        if type(self.cooldown) is not int or not 0 <= self.remaining <= self.cooldown:
            raise ValueError("Invalid cooldown")

    def run(self, adapter, delay_ms):
        if not isfinite(delay_ms) or delay_ms < 0:
            raise ValueError("Expected a finite nonnegative scheduler delay")
        # A zero-delay scheduler can perform the next read itself.
        budget = int(delay_ms > 0 and self.remaining == 0)
        result = recover(adapter, "veritas", budget)
        actions = result["actions"]
        if actions[0] == "stale":
            if self.remaining:
                self.remaining -= 1
            elif len(actions) == 2 and actions[1] in ("stale", "unavailable"):
                self.failures += 1
                if self.failures >= self.threshold:
                    self.remaining = self.cooldown
                    self.failures = 0
            elif len(actions) == 2:
                self.failures = 0
        return result

