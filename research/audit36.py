"""Replay native requests, matched orders, timing and failed split rollback."""
import json
import sys
from pathlib import Path
from statistics import median

from audit15 import decode
from audit27 import audit as check_orders, load
from audit35 import checks, measure, pair_results
from phase36 import Policy


def rollback(scope):
    r = scope["rollback"]
    before = r["before"]
    assert before == r["after"] and before["exists"] and not before["orders"]
    assert {k:v[1] for k,v in before["items"].items()} == {"A":1,"B":1}
    child = r["child"]
    assert child["cart"] != before["cart"] and not child["exists"]
    assert not child["items"] and not child["orders"] and r["consent"]==["ready",None]
    raw = r["native"]
    assert not raw["errors"] and not raw["confirmationNeeded"] and r["errors"]==[]
    order = raw["order"]
    assert decode(order["id"],"Order") and order["total"]["gross"]["amount"]==0
    assert order["lines"]==[dict(quantity=1,variant=dict(id=scope["variants"]["B"]))]


def verify_trace(t,mode):
    d = t["detail"]
    expected = []
    if "native" in d:
        expected = ["create","joined"] if mode=="joined" else ["create","complete","remove"]
        assert ("remove_errors" in d)==(mode=="joined") and not d.get("remove_errors")
    elif "retry" in d or t["first"]["decision"]=="committed":
        expected = ["complete"]
    records = t["trace"]
    assert [r["stage"] for r in records]==expected
    previous = d.get("start",d.get("dispatch",t["first"]["start"]))
    for record in records:
        start,end = record["start"],record["end"]
        assert previous<=start<end<=t["finish"]
        assert 0<=record["sql"]<=end-start and record["cpu"]>=0
        assert type(record["calls"]) is int and record["calls"]>0
        previous=end
    return records


def breakdown(traces):
    if not traces:
        return None
    def stats(samples):
        return dict(median_wall_ms=median(sum(t["end"]-t["start"] for t in s) for s in samples)/1e6,
                    median_sql_ms=median(sum(t["sql"] for t in s) for s in samples)/1e6,
                    median_cpu_ms=median(sum(t["cpu"] for t in s) for s in samples)/1e6,
                    median_queries=median(sum(t["calls"] for t in s) for s in samples))
    return dict(n=len(traces),requests=len(traces[0]),total=stats(traces),
                creation=stats([s[:1] for s in traces]),terminal=stats([s[1:] for s in traces]))


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    groups = records[3:-3]
    repeat = groups[0]["repeat"]
    assert type(repeat) is bool
    policy = Policy(repeat)
    rollback(records[2])
    report = check_orders(records,policy=policy)
    coordinator = groups[0]["coordinator"]
    assert type(coordinator) is int and coordinator>0
    timings = {"threads":[],"joined":[]}
    for g,mode in zip(groups,policy.modes,strict=True):
        assert g["mode"]==mode and g["repeat"] is repeat and g["coordinator"]==coordinator
        for t in g["trials"][:-2]:
            assert t["worker"]==coordinator
            assert g["checked"]<=t["sent"]<=t["first"]["start"]<=t["finish"]<=t["received"]
            trace = verify_trace(t,mode)
            if t["result"]=="partial":
                timings[mode].append(trace)
    rows = report["rows"]
    for r in rows:
        g = groups[r["group"]]
        t = g["trials"][policy.TIMED.index(r["arm"])]
        r.update(mode=g["mode"],received_ns=t["received"]-g["changes"][0]["committed"])
    comparisons = {}
    for mode in timings:
        sample = [r for r in rows if r["mode"]==mode]
        assert len(sample)==16
        comparisons[mode] = dict(measure(sample), split_stages=breakdown(timings[mode]))
    paired = pair_results(rows,"joined")
    base,variant = comparisons["threads"],comparisons["joined"]
    assert base["execution"] and variant["execution"]
    criteria = checks(base,variant,paired)
    criteria["checkout_on_time_preserved"] = variant["checkout"]["on_time"]>=base["checkout"]["on_time"]
    criteria["safety"] = report["unsafe_restores"]==report["restricted_commits"]==0
    return dict(report,phase=36,repeat=repeat,rollback_verified=True,comparison=comparisons,
                paired=paired,checks=criteria,passed=all(criteria.values()))


if __name__=="__main__":
    path = Path(sys.argv[1])
    result = audit(load(path))
    result["source"] = path.name
    path.with_suffix(".report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    for mode,data in result["comparison"].items():
        print(mode,data["delivered"],data["execution"],data["through_delivery"],data["split_stages"])
    print(result["paired"])
    print(result["checks"])
