"""Retrospective drift stress test, no writes outside the local report."""
import json
from random import Random
from statistics import median
from phase18 import Forecaster
from phase19 import Monitor
from audit18 import ROOT, FILES, extract, audit13


def timeline(role):
    records=audit13.load(ROOT/FILES[role])
    checked=extract(role)
    if role=="test":
        groups=[w["updates"][:-2] for w in records[4]["writers"]]
    elif role=="shift":
        groups=[[u for u in g["changes"] if u["key"]==g["held"]]
                for g in records[3:-3] if len(g["held"])==1]
    else:
        raise ValueError(role)
    pairs=[(a,b) for group in groups for a,b in zip(group[::2],group[1::2],strict=True)]
    origin=min(a["committed"] for a,b in pairs)
    out=[]
    for item,(a,b) in zip(checked,pairs,strict=True):
        assert item.seconds==(b["end"]-a["committed"])/1e9
        out.append(((a["committed"]-origin)/1e9,(b["end"]-origin)/1e9,a["key"]))
    return sorted(out)


def replay(model,normal,changed,threshold=100):
    monitor=Monitor(model,threshold)
    # The clocks of different runs are unrelated. Drain the first run before joining.
    boundary=max(b for a,b,k in normal)+1
    events=[]
    for i,(a,b,k) in enumerate(normal+[(a+boundary,b+boundary,k) for a,b,k in changed]):
        events.extend([(a,1,str(i),k),(b,0,str(i),k)])
        events.extend((a+w+1e-6,2,str(i),k) for w in (5,10,30))
    decisions=[]
    for now,start,key,k in sorted(events):
        if start==2:
            monitor.advance(now)
            continue
        if not start:
            monitor.release(key,now)
            continue
        monitor.start(key,k,now)
        for w in (5,10,30):
            for value in (2000,5000,8000):
                cart=dict(eligible=1,held=1,eligible_value=value,held_value=10000-value,
                          current=True,preference="flexible",window_s=w)
                advice,reason=monitor.advise(k,now=now,trusted=True,**cart)
                original=model.rank(k,supported=True,**cart)[0]
                decisions.append(dict(time=now,hold=key,listing=k,window=w,value=value,
                                      action=advice.action,reason=reason,baseline=original.action))
    assert not monitor.pending
    # Use eventual duration only for scoring after every decision has been frozen.
    for row in decisions:
        a,b,k=(normal+changed)[int(row["hold"])]
        wait=10000 if b-a<=row["window"] else 0
        values=dict(wait=wait,split=row["value"])
        row["loss"]=None if row["baseline"]=="choice" else max(values.values())-values[row["baseline"]]
    summary={}
    for name,shift in (("stable",False),("shift",True)):
        eligible=[r for r in decisions if (r["time"]>=boundary)==shift and r["loss"] is not None]
        withheld=[r for r in eligible if r["action"]=="choice"]
        summary[name]=dict(ranked_before=len(eligible),withheld=len(withheld),
                           withheld_suboptimal=sum(r["loss"]>0 for r in withheld),
                           retained_suboptimal=sum(r["loss"]>0 for r in eligible if r["action"]!="choice"))
    return dict(boundary=boundary,alarm=monitor.alarm,summary=summary,
                decisions=decisions,observations=monitor.log)


def stress(model,threshold):
    # Synthetic sensitivity only. Bootstrap the development runs by listing.
    rng=Random(1901)
    sample={k:[r.seconds for r in model.rows if r.listing==k] for k in ("A","B")}
    results={}
    for factor in (1,1.5,3):
        alarms=[]
        for _ in range(500):
            monitor=Monitor(model,threshold)
            now=0
            for i in range(24):
                k=rng.choice(("A","B"))
                seconds=rng.choice(sample[k])*factor
                monitor.start(str(i),k,now)
                now+=seconds
                monitor.release(str(i),now)
                if monitor.alarm:
                    alarms.append(i+1)
                    break
        results[str(factor)]=dict(streams=500,alarms=len(alarms),
                                  median_holds_if_detected=median(alarms) if alarms else None)
    return results


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    model=Forecaster(extract("train"),extract("validation"))
    normal,changed=timeline("test"),timeline("shift")
    report=replay(model,normal,changed)
    report["stress"]={str(t):stress(model,t) for t in (20,100,500)}
    return report


if __name__=="__main__":
    report=build()
    print({k:v for k,v in report.items() if k not in ("decisions","observations")})
    (ROOT/"phase19-report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
