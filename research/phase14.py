"""One-use retry queue for the isolated, preauthorized zero-total experiment."""
from collections import deque
from threading import Condition
from time import monotonic_ns


class RetryQueue:
    def __init__(self, window_ns=10_000_000_000, clock=monotonic_ns):
        self.clock = clock
        self.window = window_ns
        self.changed = Condition()
        self.pending = deque()
        self.seen = set()
        self.generation = 0
        self.closed = None
        self.outcomes = []

    def offer(self, result, cid, *, authorized):
        if not authorized or result["decision"] not in ("closed","stale"):
            return False
        with self.changed:
            cart = result["cart"]
            if self.closed is not None or cart in self.seen:
                return False
            self.seen.add(cart)
            self.pending.append(dict(cart=cart, cid=cid, profile=result["profile"],
                                     expires=result["end"]+self.window, checked=-1, probes=0))
            self.changed.notify_all()
            return True

    def published(self):
        with self.changed:
            self.generation += 1
            self.changed.notify_all()

    def close(self):
        with self.changed:
            self.closed = self.clock()
            self.changed.notify_all()

    def _take(self):
        with self.changed:
            while True:
                for _ in range(len(self.pending)):
                    item = self.pending.popleft()
                    if self.closed is not None or self.clock() >= item["expires"]:
                        self._finish(item, None)
                    elif item["checked"] < self.generation:
                        item["checked"] = self.generation
                        return item
                    else:
                        self.pending.append(item)
                if self.closed is not None:
                    return None
                remaining = min((i["expires"] for i in self.pending), default=None)
                self.changed.wait(None if remaining is None else max(0,remaining-self.clock())/1e9)

    def _finish(self, item, result):
        cutoff = self.closed if self.closed is not None else self.clock()
        item["outcome"] = result["decision"] if result else (
            "expired" if item["expires"] <= cutoff else "window_closed")
        item["result"] = result
        self.outcomes.append(item)

    def worker(self, check, attempt):
        while (item := self._take()) is not None:
            # Never wait or call the checkout service while holding the queue mutex.
            versions = check(item["profile"])
            item["probes"] += 1
            with self.changed:
                now = self.clock()
                if self.closed is not None or now >= item["expires"]:
                    self._finish(item, None)
                    continue
                if not versions:
                    self.pending.append(item)
                    continue
                item.update(dispatch=now, ready=versions)
            result = attempt(item["cid"],item["profile"])
            with self.changed:
                self._finish(item,result)

