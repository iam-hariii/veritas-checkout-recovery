"""Replay admission intervals independently of checkout and receipt validation."""
import json
import sys
from pathlib import Path
from statistics import median
from collections import Counter

from phase30 import Policy, SECOND
from audit27 import audit as check_orders, load, summarize


def verify_slots(group, capacity):
    events, requests, waits = [], [], []
    for trial in group["trials"][:-2]:
        d = trial["detail"]
        slot = d["slot"]
        begin = slot["requested"]
        assert trial["first"]["end"] <= begin <= d["checked"] <= trial["finish"] <= slot["left"]
        assert 0 <= slot["depth"] < len(group["trials"])-2
        if slot["state"]=="expired":
            assert "entered" not in slot and d["checked"] >= d["cutoff"]
            assert trial["result"]=="abandoned" and d["state"] is None
            waits.append(max(0,d["cutoff"]-begin))
        else:
            entered = slot["entered"]
            assert slot["state"]=="admitted" and begin <= entered <= d["checked"]
            assert entered < d["cutoff"]
            requests.append((begin,entered))
            events.extend([(entered,1),(slot["left"],-1)])
            waits.append(entered-begin)
    assert [e for _,e in sorted(requests)]==sorted(e for _,e in requests)
    active = peak = 0
    for _,change in sorted(events):
        active += change
        assert 0 <= active <= capacity
        peak = max(active,peak)
    assert not active and peak == group["peak"]
    return waits


def audit(records, scale=False):
    policy = Policy(scale)
    report = check_orders(records,policy=policy)
    groups = records[3:-3]
    results = {}
    for mode in ("control","limited"):
        waits, peaks = [], []
        for g, expected in zip(groups,policy.modes,strict=True):
            assert g["mode"]==expected
            capacity = policy.admission(g["index"]).capacity
            assert g["capacity"]==capacity
            if expected!=mode or len(g["held"])!=1:
                continue
            peaks.append(g["peak"])
            waits.extend(verify_slots(g,capacity))
        rows = [r for r in report["rows"] if policy.modes[r["group"]]==mode]
        execution = [r["finish_ns"]-r["dispatch_ns"] for r in rows
                     if r["result"] in ("partial","committed")]
        results[mode] = dict(summarize(rows),peak=max(peaks),median_queue_ms=median(waits)/1e6,
            queue_timeouts=sum(t["detail"]["slot"]["state"]=="expired" and
               t["detail"]["slot"]["requested"]<t["detail"]["cutoff"]
               for g in groups if g["mode"]==mode and len(g["held"])==1 for t in g["trials"][:-2]),
            median_execution_s=median(execution)/SECOND if execution else None,
            by_limit={str(p):summarize([r for r in rows if r["limit_s"]==p]) for p in policy.LIMITS})
    report["comparison"]=results
    report["phase"]=32 if scale else 30
    return report


if __name__=="__main__":
    path=Path(sys.argv[1])
    report=audit(load(path),path.name.startswith("saleor32-"))
    report["source"]=path.name
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print({k:{n:v for n,v in t.items() if n!="by_limit"} for k,t in report["comparison"].items()})
