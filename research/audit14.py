"""Replay ticket decisions separately from the Phase 13 order and authority audit."""
import sys
from collections import Counter
from copy import deepcopy
from random import Random
from statistics import median
from audit13 import audit as audit_orders, load


def audit(records):
    if not __debug__:
        raise RuntimeError("Use assertions")
    _,_,scope,_,traffic,recovery,_,_ = records
    rng = Random(1401)
    cutoff = traffic["cutoff"]
    assert traffic["window"] == 10_000_000_000
    assert len(set(traffic["retry_pids"] + [c["pid"] for c in
                   traffic["clients"]+traffic["writers"]]))==8
    first = {}
    for client in traffic["clients"]:
        for i,r in enumerate(client["results"]):
            assignment = bool(rng.randrange(2)) if i%2==0 else not assignment
            assert r["authorized"] is assignment and r["end"]<=cutoff
            assert r["cart"] not in first
            first[r["cart"]] = r
    expected = {k for k,r in first.items() if r["authorized"] and r["decision"]!="committed"}
    tickets = traffic["tickets"]
    assert len(tickets)==len(expected) and {t["cart"] for t in tickets}==expected
    recovered = {}
    for t in tickets:
        r = first[t["cart"]]
        assert t["profile"]==r["profile"] and t["expires"]==r["end"]+traffic["window"]
        if t["result"] is None:
            assert "dispatch" not in t
            assert t["outcome"]==("expired" if t["expires"]<=cutoff else "window_closed")
            continue
        a = t["result"]
        assert a["profile"]==r["profile"] and a["cart"]==r["cart"]
        assert r["end"]<=t["dispatch"]<min(t["expires"],cutoff)
        assert t["dispatch"]<=a["start"]<a["end"] and t["probes"]>0
        assert set(t["ready"])=={scope["scope"]+":"+k for k in r["profile"]}
        assert all(v>0 and v%2==0 for v in t["ready"].values())
        assert a["decision"]==t["outcome"]
        if a["decision"]=="committed":
            recovered[t["cart"]]=a
        else:
            assert a["decision"] in ("closed","stale") and not a["orders"]
            assert a["remaining"]==r["remaining"]
            if a["decision"]=="closed":
                assert a["raw"] is None and a["snapshot"] is None
            else:
                assert a["raw"]["order"] and not a["raw"]["errors"]
    # Verify each eventually committed order once, including early recoveries.
    all_orders = deepcopy(records)
    for client in all_orders[5]["clients"]:
        client["results"].extend(a for a in recovered.values() if a["profile"]==client["worker"])
    audit_orders(all_orders,parallel_recovery=True)
    print("Post-first successful attempts above combine early and drain orders.")
    print("Ticket outcomes",dict(Counter(t["outcome"] for t in tickets)),
          "readiness probes",sum(t["probes"] for t in tickets))
    for authorized in (False,True):
        for n in (1,2):
            group=[r for r in first.values() if r["authorized"]==authorized and len(r["profile"])==n]
            assert len(group)==24
            immediate = sum(r["decision"]=="committed" for r in group)
            extra=[recovered[r["cart"]] for r in group if r["cart"] in recovered]
            during = sum(a["end"]<=cutoff for a in extra)
            print("Retry",authorized,"lines",n,"first",immediate,"before cutoff",immediate+during,
                  "late",len(extra)-during,"of",len(group))
    times=[(a["end"]-first[k]["start"])/1e9 for k,a in recovered.items() if a["end"]<=cutoff]
    if times:
        print("Recovered before cutoff",len(times),"median seconds from first start",round(median(times),3))
    print("Drain orders",sum(len(c["results"]) for c in recovery["clients"]))


if __name__=="__main__":
    audit(load(sys.argv[1]))
