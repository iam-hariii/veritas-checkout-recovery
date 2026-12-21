"""Verify matched Saleor executions, including queue-free worker delivery."""
from pathlib import Path
from statistics import median
import json
import sys

from audit27 import audit as check_orders, load, summarize
from audit29 import describe
from phase35 import Policy, ReadPolicy


def duration(row):
    return row["received_ns"] - row["dispatch_ns"]


def successful(row):
    return row["result"] in ("committed","partial")


def measure(rows):
    done = [r for r in rows if successful(r)]
    delivered = [dict(r,finish_ns=r["received_ns"]) for r in rows]
    return dict(checkout=summarize(rows), delivered=summarize(delivered),
                execution=describe([r["finish_ns"]-r["dispatch_ns"] for r in done]),
                through_delivery=describe([duration(r) for r in done]),
                by_result={kind:describe([duration(r) for r in done if r["result"]==kind])
                           for kind in ("committed","partial")})


def pair_results(rows, variant="processes"):
    arms = {}
    for r in rows:
        key = ((r["group"]-2)//2,r["arm"])
        pair = arms.setdefault(key,{})
        assert r["mode"] not in pair
        pair[r["mode"]] = r
    pairs = []
    for pair in arms.values():
        a,b = pair["threads"],pair[variant]
        assert (a["scenario"],a["delay"],a["limit_s"]) == (b["scenario"],b["delay"],b["limit_s"])
        if successful(a) and a["result"] == b["result"]:
            pairs.append((a,b))

    def compare(sample):
        if not sample:
            return None
        delta = [duration(a)-duration(b) for a,b in sample]
        return dict(count=len(delta),faster=sum(d>0 for d in delta),
                    median_saved_ms=median(delta)/1e6,
                    threads=describe([duration(a) for a,b in sample]),
                    **{variant:describe([duration(b) for a,b in sample])})

    return dict(all=compare(pairs), **{k:compare([(a,b) for a,b in pairs if a["result"]==k])
                                      for k in ("committed","partial")})


def checks(base, candidate, paired):
    a,b = base["delivered"],candidate["delivered"]
    assert a["carts"] == b["carts"]
    return dict(faster_execution=candidate["execution"]["median_s"] < base["execution"]["median_s"],
                faster_delivery=candidate["through_delivery"]["median_s"] < base["through_delivery"]["median_s"],
                faster_matched=bool(paired["all"] and paired["all"]["median_saved_ms"]>0),
                orders_preserved=b["orders"]>=a["orders"],
                abandonment_not_higher=b["abandoned"]<=a["abandoned"],
                on_time_preserved=b["on_time"]>=a["on_time"],
                value_preserved=all(b[key][share]>=value for key in ("on_time_value","eventual_value")
                                    for share,value in a[key].items()))


def audit(records):
    if not __debug__:
        raise RuntimeError("Replay requires assertions")
    groups = records[3:-3]
    repeat = groups[0]["repeat"]
    assert type(repeat) is bool
    reads = groups[0].get("reads",False)
    assert type(reads) is bool
    policy = ReadPolicy(repeat) if reads else Policy(repeat)
    variant = "compact" if reads else "processes"
    report = check_orders(records,policy=policy)
    coordinator = groups[0]["coordinator"]
    workers = {}
    assert type(coordinator) is int and coordinator>0
    for g,mode in zip(groups,policy.modes,strict=True):
        assert g["mode"]==mode and g["coordinator"]==coordinator and g["repeat"] is repeat
        for t in g["trials"][:-2]:
            assert g["checked"] <= t["sent"] <= t["first"]["start"]
            assert t["finish"] <= t["received"]
            assert type(t["worker"]) is int and t["worker"]>0
            assert g.get("reads",False) is reads
            if reads:
                assert type(t["calls"]) is int and t["calls"]>0
                expected = 3 + int("child" in t["detail"]) + int("retry" in t["detail"])
                assert t["snapshots"]==(expected if mode=="compact" else 0)
            if mode=="threads" or reads:
                assert t["worker"]==coordinator
            else:
                assert t["worker"]!=coordinator
                assert workers.setdefault(t["arm"],t["worker"])==t["worker"]
    assert len(set(workers.values()))==(0 if reads else len(policy.TIMED))
    rows = report["rows"]
    for r in rows:
        g = groups[r["group"]]
        trial = g["trials"][policy.TIMED.index(r["arm"])]
        if reads:
            r["calls"] = trial["calls"]
        r.update(mode=g["mode"],received_ns=trial["received"]-g["changes"][0]["committed"])
    comparisons = {}
    for mode in ("threads",variant):
        sample = [r for r in rows if r["mode"]==mode]
        assert len(sample)==(12 if reads else 60)
        comparisons[mode] = dict(measure(sample), by_limit={
            str(p):measure([r for r in sample if r["limit_s"]==p]) for p in policy.LIMITS})
        if reads:
            comparisons[mode]["median_request_queries"] = {
                kind:median(values) for kind in ("partial","committed")
                if (values:=[r["calls"] for r in sample if r["result"]==kind])}
    paired = pair_results(rows,variant)
    criteria = checks(comparisons["threads"],comparisons[variant],paired)
    return dict(report,phase=35,repeat=repeat,comparison=comparisons,paired=paired,
                checks=criteria,passed=all(criteria.values()))


if __name__=="__main__":
    path = Path(sys.argv[1])
    result = audit(load(path))
    result["source"] = path.name
    path.with_suffix(".report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    for mode,data in result["comparison"].items():
        print(mode,data["delivered"],data["execution"],data["through_delivery"])
    print(result["paired"])
    print(result["checks"])
