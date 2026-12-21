"""Check every checkout, then compare p90 with both concurrent controls."""
import json
from pathlib import Path
from statistics import median
import sys

from audit27 import audit as check_orders, load
from audit29 import describe
from audit35 import measure, successful
from audit36 import rollback, verify_trace
from phase37 import MODES, Policy, threshold


def runtime(group, original):
    assert group["original"]==original
    assert tuple(group["thresholds"])==threshold(original,group["mode"])
    start,stop = group["observing"],group["observed_until"]
    assert group["checked"]<=start<stop
    previous = start
    for begin,end,generation,count in group["events"]:
        assert previous<=begin<=end<=stop
        assert generation in (0,1,2) and count>=0
        previous=end
    if group.get("natural",group.get("repeat")):
        assert group["cleanup"] is None and group["rss_clean"] is None
        assert min(group["rss_before"],group["rss_after"])>0
        return dict(cycle=stop-group["checked"],cleanup=0,collections=len(group["events"]),
                    automatic=sum(y-x for x,y,_,_ in group["events"]),rss=group["rss_after"])
    a,b,collected = group["cleanup"]
    assert stop<=a<b and collected>=0
    assert min(group[k] for k in ("rss_before","rss_after","rss_clean"))>0
    return dict(cycle=b-group["checked"],cleanup=b-a,collections=len(group["events"]),
                automatic=sum(y-x for x,y,_,_ in group["events"]),rss=group["rss_after"])


def compare(ref,variant):
    x,y = ref["delivered"],variant["delivered"]
    assert x["carts"]==y["carts"]
    return dict(p90=variant["execution"]["p90_s"]<ref["execution"]["p90_s"],
                median=variant["execution"]["median_s"]<=ref["execution"]["median_s"],
                delivery_p90=variant["through_delivery"]["p90_s"]<=ref["through_delivery"]["p90_s"],
                delivery_median=variant["through_delivery"]["median_s"]<=ref["through_delivery"]["median_s"],
                abandonment=y["abandoned"]<=x["abandoned"],orders=y["orders"]>=x["orders"],
                on_time=y["on_time"]>=x["on_time"],
                value=all(y[k][weight]>=v for k in ("on_time_value","eventual_value")
                          for weight,v in x[k].items()))


def matched(rows,reference):
    def by_key(mode):
        return {((r["group"]-2)//3,r["arm"]):r for r in rows if r["mode"]==mode}
    x,y=by_key(reference),by_key("tuned")
    assert x.keys()==y.keys() and len(x)==18
    pairs=[(x[k],y[k]) for k in x if successful(x[k]) and x[k]["result"]==y[k]["result"]]
    a,b=([pair[i]["finish_ns"]-pair[i]["dispatch_ns"] for pair in pairs] for i in (0,1))
    return dict(n=len(a),faster=sum(j<i for i,j in zip(a,b)),reference=describe(a),tuned=describe(b))


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    rollback(records[2])
    groups = records[3:-3]
    repeat = groups[0]["repeat"]
    assert type(repeat) is bool
    policy = Policy(repeat)
    report = check_orders(records,policy=policy)
    natural = groups[0].get("natural",repeat)
    assert type(natural) is bool and (not repeat or natural)
    frozen = groups[0].get("frozen_startup",0)
    assert type(frozen) is int and (frozen>0 if natural else frozen==0)
    coordinator = groups[0]["coordinator"]
    original = groups[0]["original"]
    assert coordinator>0
    samples = {m:[] for m in MODES}
    previous = 0
    for g,mode in zip(groups,policy.modes,strict=True):
        assert g["mode"]==mode and g["repeat"] is repeat and g["coordinator"]==coordinator
        assert g.get("natural",repeat) is natural and g.get("frozen_startup",0)==frozen
        assert previous<=g["checked"]
        stats = runtime(g,original)
        previous = g["observed_until"] if natural else g["cleanup"][1]
        if len(g["held"])==1:
            samples[mode].append(stats)
        for t in g["trials"][:-2]:
            assert t["worker"]==coordinator
            assert g["observing"]<=t["sent"]<=t["first"]["start"]<=t["finish"]<=t["received"]<=g["observed_until"]
            verify_trace(t,"threads" if mode=="threads" else "joined")
    rows = report["rows"]
    for r in rows:
        g = groups[r["group"]]
        t = g["trials"][policy.TIMED.index(r["arm"])]
        r.update(mode=g["mode"],received_ns=t["received"]-g["changes"][0]["committed"])
        if r["result"]=="abandoned":
            deadline = t["detail"]["cutoff"]
            r["expired_before_decision"] = t["detail"]["checked"]>=deadline
            r["expired_before_first_return"] = t["first"]["end"]>=deadline
        if successful(r):
            start = r["dispatch_ns"]+g["changes"][0]["committed"]
            r["gc_overlap_ns"] = sum(max(0,min(b,t["finish"])-max(a,start)) for a,b,_,_ in g["events"])
    summary = {}
    for mode,stats in samples.items():
        cohort = [r for r in rows if r["mode"]==mode]
        assert len(cohort)==18 and len(stats)==9
        done = sorted((r for r in cohort if successful(r)),key=lambda r:r["finish_ns"]-r["dispatch_ns"])
        assert done
        tail = done[(90*len(done)-1)//100:]
        summary[mode] = dict(measure(cohort),group_cycle=describe([s["cycle"] for s in stats]),
            expired_before_decision=sum(r.get("expired_before_decision",False) for r in cohort),
            expired_before_first_return=sum(r.get("expired_before_first_return",False) for r in cohort),
            collections=sum(s["collections"] for s in stats),
            automatic_ms=sum(s["automatic"] for s in stats)/1e6,
            cleanup_ms=sum(s["cleanup"] for s in stats)/1e6,
            max_observed_rss_kib=max(s["rss"] for s in stats),
            slowest=[dict(group=r["group"],result=r["result"],scenario=r["scenario"],
                          execution_ms=(r["finish_ns"]-r["dispatch_ns"])/1e6,
                          overlap_ms=r["gc_overlap_ns"]/1e6) for r in tail])
    checks={m:compare(summary[m],summary["tuned"]) for m in MODES[:-1]}
    assert report["unsafe_restores"]==report["restricted_commits"]==0
    return dict(report,phase=37,repeat=repeat,forced_cleanup=not natural,comparison=summary,checks=checks,
                paired={m:matched(rows,m) for m in checks},passed=all(all(c.values()) for c in checks.values()))


if __name__=="__main__":
    path=Path(sys.argv[1])
    result=audit(load(path))
    result["source"]=path.name
    path.with_suffix(".report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    for mode,s in result["comparison"].items():
        print(mode,s["execution"],s["through_delivery"],s["delivered"]["orders"],
              s["delivered"]["abandoned"],s["delivered"]["on_time"],s["collections"],
              round(s["automatic_ms"]),round(s["cleanup_ms"]),s["slowest"])
    print(result["checks"],result["paired"])
