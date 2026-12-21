"""Time-ordered advisory monitor. Use one instance per trusted deployment."""
from math import log, isfinite
from phase18 import WINDOWS, estimate, subset


class Monitor:
    def __init__(self, model, threshold=100):
        if not isfinite(threshold) or threshold <= 1:
            raise ValueError("Invalid alarm threshold")
        self.model = model
        self.limit = log(threshold)
        self.time = 0
        self.seen = set()
        self.pending = {}
        self.scores = {(w,d):0.0 for w in WINDOWS for d in ("slower","faster")}
        self.alarm = None
        self.log = []
        self.rates = {}
        for listing in ("A","B"):
            for w,method in model.method.items():
                if method!="fixed":
                    rows = subset(model.rows,listing,method)
                    self.rates[listing,w] = estimate(rows,w)["probability"]

    def _score(self, now, key, w, cleared):
        p = self.pending[key][w][1]
        for direction,ratio in (("slower",1/20),("faster",20)):
            q = p*ratio/(1-p+p*ratio)
            step = log(q/p if cleared else (1-q)/(1-p))
            score = max(0.0,self.scores[w,direction]+step)
            self.scores[w,direction] = score
            if self.alarm is None and score >= self.limit:
                self.alarm = dict(time=now,hold=key,window=w,direction=direction,score=score)
        self.log.append(dict(time=now,hold=key,window=w,forecast=p,cleared=cleared))
        del self.pending[key][w]

    def advance(self, now):
        """Call with a watermark after ingesting all releases through that time."""
        if not isfinite(now) or now < self.time:
            raise ValueError("Out-of-order observation")
        due = [(t,key,w) for key,entries in self.pending.items()
               for w,(t,p) in entries.items() if t < now]
        for t,key,w in sorted(due):
            self._score(t,key,w,False)
        self.time = now

    def start(self, key, listing, now):
        if not isinstance(key,str) or not key or key in self.seen or listing not in ("A","B"):
            raise ValueError("Unknown listing or duplicate hold")
        self.advance(now)
        self.seen.add(key)
        self.pending[key] = {w:(now+w,self.rates[listing,w]) for w in WINDOWS
                             if (listing,w) in self.rates}

    def release(self, key, now):
        if key not in self.pending:
            raise ValueError("Unknown or already released hold")
        self.advance(now)
        for w in list(self.pending[key]):
            self._score(now,key,w,True)
        del self.pending[key]

    def advise(self, listing, *, now, trusted=False, **cart):
        self.advance(now)
        result,reason = self.model.rank(listing,supported=trusted is True and self.alarm is None,**cart)
        if self.alarm and reason=="outside_scope":
            return result,"drift"
        return result,reason
