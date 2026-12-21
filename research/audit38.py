"""Replay Phase 38 from raw cart, consent, session and receipt evidence."""
from pathlib import Path
import json
import sys
from statistics import median
from phase38 import Policy, SECOND
from audit27 import audit as check_orders, load
from audit29 import describe
from audit35 import measure, successful


def check_session(t,mode,previous,idle):
    c = t["initial_check"]
    f = t["first"]
    assert type(c["kept"]) is bool and type(c["reused"]) is bool
    assert t["sent"]<=c["start"]<=c["configured"]<=c["observed"]<=c["ready"]<=f["start"]
    assert f["start"]<f["end"]<=c["returned"]<=t["received"] and t["finish"]<=t["received"]
    assert type(t["pid"]) is int and t["pid"]>0
    if c["reused"]:
        assert previous and previous["initial_check"]["kept"] and previous["pid"]==t["pid"]
        assert c["opened"]==previous["initial_check"]["opened"]
        assert previous["received"]<=c["start"]
        assert 0<c["start"]-c["opened"]<(3600 if idle else 600)*SECOND
        if idle:
            assert 0<c["start"]-previous["initial_check"]["last"]<600*SECOND
    else:
        assert c["start"]<=c["opened"]<=c["configured"]
    if idle:
        assert c["returned"]<=c["last"]<=t["received"]
    if mode=="cold":
        assert not c["reused"] and not c["kept"]
    assert c["snapshot_calls"]==(1 if mode=="reuse" else 3)
    assert c["snapshots"]==(2 if mode=="reuse" else 0)
    assert c["calls"]>c["snapshot_calls"]


def metrics(rows):
    def times(key):
        return describe([r[key] for r in rows])
    return dict(measure(rows),initial=times("initial_ns"),since_block=times("since_block_ns"),
                connection=times("connection_ns"),observation=times("observation_ns"),
                synchronization=times("sync_ns"),locked=times("locked_ns"),
                median_queries=median(r["queries"] for r in rows),
                late_initial=sum(r["late_initial"] for r in rows),
                reused=sum(r["reused"] for r in rows))


def compare(before,after):
    a,b=before["delivered"],after["delivered"]
    assert a["carts"]==b["carts"]
    return dict(initial_median=after["initial"]["median_s"]<before["initial"]["median_s"],
                initial_p90=after["initial"]["p90_s"]<before["initial"]["p90_s"],
                since_block=after["since_block"]["median_s"]<before["since_block"]["median_s"],
                abandonment_lower=b["abandoned"]<a["abandoned"],
                orders_preserved=b["orders"]>=a["orders"],
                on_time_preserved=b["on_time"]>=a["on_time"],
                value_preserved=all(b[k][w]>=v for k in ("eventual_value","on_time_value")
                                    for w,v in a[k].items()))


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    groups=records[3:-3]
    repeat=groups[0]["repeat"]
    assert type(repeat) is bool
    policy=Policy(repeat)
    result=check_orders(records,policy=policy)
    idle=groups[0].get("idle",False)
    assert type(idle) is bool
    previous={}
    for g,mode in zip(groups,policy.modes,strict=True):
        assert g.get("idle",False) is idle and g["mode"]==mode and g["repeat"] is repeat
        for t in g["trials"]:
            assert g["checked"]<=t["sent"]
            key=(mode,t["arm"])
            check_session(t,mode,previous.get(key),idle)
            previous[key]=t
        assert max(t["initial_check"]["observed"] for t in g["trials"])<=min(
            t["first"]["start"] for t in g["trials"])
    rows=result["rows"]
    for r in rows:
        g=groups[r["group"]]
        t=g["trials"][policy.TIMED.index(r["arm"])]
        c=t["initial_check"]
        f=t["first"]
        origin=g["changes"][0]["committed"]
        assert origin<=t["sent"] and f["decision"]=="closed"
        assert c["returned"]<=t["detail"]["checked"]
        r.update(mode=g["mode"],received_ns=t["received"]-origin,
                 initial_ns=c["returned"]-t["sent"],since_block_ns=c["returned"]-origin,
                 connection_ns=c["configured"]-c["start"],observation_ns=c["observed"]-c["configured"],
                 sync_ns=f["start"]-c["observed"],locked_ns=f["end"]-f["start"],
                 late_initial=c["returned"]>=t["detail"]["cutoff"],reused=c["reused"],queries=c["calls"])
        if r["late_initial"]:
            assert r["result"]=="abandoned"
    summary={}
    for mode in ("cold","reuse"):
        sample=[r for r in rows if r["mode"]==mode]
        assert len(sample)==24
        summary[mode]=dict(metrics(sample),
            standard=metrics([r for r in sample if r["limit_s"]!=1]),
            by_limit={str(p):metrics([r for r in sample if r["limit_s"]==p]) for p in policy.LIMITS})
    assert summary["reuse"]["reused"]>0
    def pair(r):
        return ((r["group"]-2)//2,r["arm"])
    cold,warm=({pair(r):r for r in rows if r["mode"]==m} for m in ("cold","reuse"))
    assert cold.keys()==warm.keys() and len(cold)==24
    delta=[cold[k]["initial_ns"]-warm[k]["initial_ns"] for k in cold]
    changed=[]
    for key in sorted(cold):
        x,y=cold[key],warm[key]
        assert (x["scenario"],x["limit_s"],x["delay"])==(y["scenario"],y["limit_s"],y["delay"])
        if x["result"]!=y["result"]:
            changed.append(dict(pair=key[0],arm=x["arm"],scenario=x["scenario"],limit=x["limit_s"],
                                cold=x["result"],reuse=y["result"],
                                orders=int(successful(y))-int(successful(x))))
    assert sum(x["orders"] for x in changed)==summary["reuse"]["delivered"]["orders"]-summary["cold"]["delivered"]["orders"]
    max_age=max((t["initial_check"]["start"]-t["initial_check"]["opened"]
                 for g in groups for t in g["trials"] if t["initial_check"]["reused"]),default=0)
    checks=compare(summary["cold"],summary["reuse"])
    checks.update(safe=result["unsafe_restores"]==result["restricted_commits"]==0,
                  matched=median(delta)>0)
    a,b=[summary[m]["standard"]["delivered"] for m in ("cold","reuse")]
    checks.update(standard_orders=b["orders"]>=a["orders"],
                  standard_abandonment=b["abandoned"]<=a["abandoned"])
    return dict(result,phase=38,idle=idle,repeat=repeat,comparison=summary,checks=checks,
                changed=changed,max_reuse_age_s=max_age/SECOND,
                faster_pairs=sum(d>0 for d in delta),median_saved_ms=median(delta)/1e6,
                passed=all(checks.values()))


if __name__=="__main__":
    path=Path(sys.argv[1])
    result=audit(load(path))
    result["source"]=path.name
    path.with_suffix(".report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    for name,s in result["comparison"].items():
        print(name,s["initial"],s["since_block"],s["delivered"],s["standard"]["delivered"])
    print(result["checks"])
