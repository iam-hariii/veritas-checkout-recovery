"""Audit Phase 29 timing alongside Saleor orders, abandonments, gates and consent."""
from collections import Counter
from statistics import median
from pathlib import Path
import json
import sys

from phase29 import Policy
from phase27 import SECOND
from audit27 import audit as check_orders, summarize, load


def percentile(values, p):
    return sorted(values)[(len(values)*p-1)//100]


def describe(values):
    if not values:
        return None
    return dict(n=len(values), median_s=median(values)/SECOND,
                p90_s=percentile(values,90)/SECOND)


def validate_timing(trial, cutoff, pilot):
    d = trial["detail"]
    t = d["timing"]
    submitted = d.get("start",d.get("dispatch"))
    if submitted is None or submitted >= cutoff:
        assert not any(t.values()) and trial["result"] in ("abandoned","refresh")
        return
    assert submitted <= t["start"] < t["end"] <= trial["finish"]
    # Refused purchases leave the context by exception before stats extraction.
    if trial["result"] in ("partial","committed"):
        assert ("hot" in t) == (pilot and trial["arm"]=="immediate")
    elapsed = t["end"]-t["start"]
    for k in ("wall","sql","queries","cpu","samples"):
        assert all(type(v) is int and v>=0 for v in t[k].values())
    assert sum(t["wall"].values()) <= elapsed and sum(t["sql"].values()) <= elapsed
    assert set(t["sql"]) == set(t["queries"])
    assert all(n <= t["wall"].get(k,elapsed if k=="other" else 0) for k,n in t["sql"].items())
    if trial["result"] in ("committed","partial"):
        assert t["wall"]["complete"]>0 and t["wall"]["admission"]>0
        if trial["result"]=="partial":
            assert all(t["wall"][s]>0 for s in ("claim","create","remove","consume"))
    return t


def breakdown(timings):
    if not timings:
        return None
    def stage(key):
        return {name:round(median(t[key].get(name,0) for t in timings)/1e6,3)
                for name in sorted(set().union(*(t[key] for t in timings)))}
    return dict(execution=describe([t["end"]-t["start"] for t in timings]),
        median_stage_ms=stage("wall"), median_sql_ms=stage("sql"),
        median_stage_queries={name:median(t["queries"].get(name,0) for t in timings)
            for name in sorted(set().union(*(t["queries"] for t in timings)))},
        median_thread_cpu_ms=round(median(t["cpu_total"] for t in timings)/1e6,3),
        median_query_count=median(sum(t["queries"].values()) for t in timings),
        median_total_sql_ms=round(median(sum(t["sql"].values()) for t in timings)/1e6,3),
        postgres_samples=sum((Counter(t["samples"]) for t in timings),Counter()))


def matched(rows, mode, width):
    # Compare the same customer strategy in the same triplet of workload groups.
    def entries(variant):
        return {((r["group"]-2)//width,r["arm"]):r for r in rows if r["mode"]==variant}
    before, after = entries("baseline"), entries(mode)
    assert before.keys()==after.keys() and len(before)==24
    result = {}
    for outcome in ("committed","partial"):
        pairs = [(a["finish_ns"]-a["dispatch_ns"],b["finish_ns"]-b["dispatch_ns"])
                 for k,a in before.items() for b in [after[k]]
                 if a["result"]==b["result"]==outcome]
        if pairs:
            result[outcome] = dict(n=len(pairs),faster=sum(b<a for a,b in pairs),
                median_saved_ms=round(median(a-b for a,b in pairs)/1e6,3),
                baseline=describe([a for a,b in pairs]), variant=describe([b for a,b in pairs]))
    # Keep order failures, abstentions and late orders in the outcome comparison.
    def value(row):
        if row["finish_ns"] > row["limit_s"]*SECOND:
            return 0
        return {"committed":10000,"partial":5000}.get(row["result"],0)
    differences = [value(after[k])-value(v) for k,v in before.items()]
    result["on_time_value"] = dict(gained=sum(v>0 for v in differences),
        lost=sum(v<0 for v in differences),equal=differences.count(0),delta=sum(differences))
    return result


def audit(records):
    pilot = records[2]["pilot"]
    assert type(pilot) is bool
    confirm = records[2].get("confirm",False)
    assert type(confirm) is bool and not (pilot and confirm)
    policy = Policy(pilot,confirm)
    result = check_orders(records, policy=policy)
    groups = records[3:-3]
    measured = {}
    for g,mode in zip(groups,policy.modes,strict=True):
        assert g["mode"] == mode
        if not pilot:
            assert g["original"] > 0
            assert g["interval"] == (.001 if mode=="scheduled" else g["original"])
        if len(g["held"])!=1:
            continue
        for t in g["trials"][:-2]:
            timing = validate_timing(t,t["detail"]["cutoff"],pilot)
            if timing and not pilot:
                assert timing["mode"]==mode and timing["interval"]==g["interval"]
                expected = [s for s in ("create","remove") if s in timing["wall"] and mode=="slim"]
                assert timing["projected"]==expected
            measured[g["index"],t["arm"]] = timing
    if not pilot:
        assert len({g["original"] for g in groups})==1
    result["pilot"] = pilot
    result["confirm"] = confirm
    result["modes"] = {}
    for r in result["rows"]:
        r["mode"] = policy.modes[r["group"]]
    for mode in sorted(set(policy.modes)):
        rows = [r for r in result["rows"] if r["mode"]==mode]
        section = dict(total=summarize(rows), arms={arm:summarize(
                       [r for r in rows if r["arm"]==arm]) for arm in policy.TIMED})
        for outcome in ("partial","committed"):
            timings = [measured[r["group"],r["arm"]] for r in rows if r["result"]==outcome]
            section[outcome] = breakdown(timings)
        section["all_successful"] = describe([r["finish_ns"]-r["dispatch_ns"]
            for r in rows if r["result"] in ("committed","partial")])
        if mode!="baseline":
            section["paired"] = matched(result["rows"],mode,2 if confirm else 3)
        result["modes"][mode] = section
    for mode, section in result["modes"].items():
        if mode!="baseline":
            base = result["modes"]["baseline"]["total"]["on_time_value"]["5000"]
            assert section["paired"]["on_time_value"]["delta"] == section["total"]["on_time_value"]["5000"]-base
    return result


if __name__=="__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps({k:{j:v for j,v in section.items() if j!="arms"}
                      for k,section in report["modes"].items()},indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")

