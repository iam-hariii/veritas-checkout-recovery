"""Advisory forecasts for a single freshly blocked listing. No write path."""
from dataclasses import dataclass
from math import sqrt
from statistics import mean, median

from phase17 import recommend

WINDOWS = (5, 10, 30)
REGIME = "two-writers-3s"


@dataclass(frozen=True)
class Hold:
    listing: str
    seconds: float


def estimate(rows, window, age=0):
    """Estimate Pr(duration <= age+window | duration > age), with add-one smoothing."""
    sample = [r.seconds-age for r in rows if r.seconds > age]
    n = len(sample)
    if not n:
        return None
    k = sum(x <= window for x in sample)
    p = k/n
    z = 1.96
    center = (p+z*z/(2*n))/(1+z*z/n)
    radius = z*sqrt((p*(1-p)+z*z/(4*n))/n)/(1+z*z/n)
    return dict(n=n, clear=k, median_s=median(sample), probability=(k+1)/(n+2),
                low=max(0,center-radius), high=min(1,center+radius))


def subset(rows, listing, method):
    if method=="listing":
        return [r for r in rows if r.listing==listing]
    if method=="pooled":
        return rows
    raise ValueError(method)


def scores(train, observed, window):
    actual = [int(r.seconds<=window) for r in observed]
    result={"fixed":0.25}
    for method in ("pooled","listing"):
        predicted = [estimate(subset(train,r.listing,method),window) for r in observed]
        result[method]=mean((f["probability"]-y)**2 for f,y in zip(predicted,actual))
    return result


class Forecaster:
    def __init__(self,train,validation):
        self.rows=tuple(train)+tuple(validation)
        if not train or not validation or any(r.listing not in ("A","B") or
                not 0<r.seconds<float("inf") for r in self.rows):
            raise ValueError("Expected positive finite durations for known listings")
        if any({r.listing for r in sample}!={"A","B"} for sample in (train,validation)):
            raise ValueError("Both listings must occur in both development runs")
        self.validation={w:scores(train,validation,w) for w in WINDOWS}
        self.method={w:min(loss,key=loss.get) for w,loss in self.validation.items()}

    def advise(self, listing, regime, *, age_s=0, **cart):
        return self.rank(listing, supported=regime==REGIME, age_s=age_s, **cart)

    def rank(self, listing, *, supported, age_s=0, **cart):
        # Honor explicit preferences and freshness before considering any ranking.
        if "clearance_bp" in cart:
            raise ValueError("Only the forecaster supplies clearance estimates")
        fallback=recommend(**cart)
        if fallback.action!="choice" or cart.get("preference")!="flexible":
            return fallback,"customer_or_gate"
        window=cart.get("window_s",10)
        if supported is not True or listing not in ("A","B") or cart["held"]!=1:
            return fallback,"outside_scope"
        if age_s!=0 or window not in WINDOWS:
            return fallback,"unvalidated_time"
        method=self.method[window]
        if method=="fixed":
            return fallback,"no_validation_gain"
        f=estimate(subset(self.rows,listing,method),window)
        if f["n"]<5:
            return fallback,"sparse"
        # The whole uncertainty band must favor one action. Round outwards.
        low=recommend(**cart,clearance_bp=int(f["low"]*10000))
        high=recommend(**cart,clearance_bp=10000-int((1-f["high"])*10000))
        if low.action!=high.action or low.action=="choice":
            return fallback,"uncertain_value"
        return recommend(**cart,clearance_bp=round(f["probability"]*10000)),method
