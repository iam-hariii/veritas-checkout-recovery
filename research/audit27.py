"""Reconcile customer deadlines, submitted purchases and preserved carts."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

import phase27 as policy
from audit25 import audit as check_carts, load, validate_decision, SHARES
from phase25 import SECOND


def summarize(rows):
    outcomes = Counter(x["result"] for x in rows)
    orders = [x for x in rows if x["result"] in ("committed","partial")]
    timely = [x for x in orders if x["finish_ns"] <= x["limit_s"]*SECOND]
    def values(completed):
        full = sum(x["result"]=="committed" for x in completed)
        return {str(v):full*10000 + (len(completed)-full)*v for v in SHARES}
    return dict(carts=len(rows), outcomes=dict(outcomes), abandoned=outcomes["abandoned"],
                orders=len(orders), on_time=len(timely), in_flight_at_limit=len(orders)-len(timely),
                units=len(orders)+outcomes["committed"],
                median_result_s=median(x["finish_ns"] for x in rows)/SECOND,
                eventual_value=values(orders), on_time_value=values(timely))


def audit(records, *, policy=policy):
    report, groups, tickets = check_carts(records, experiment=policy)
    # Every issued ticket must be represented in the final consent table.
    expected = []
    for g in records[3:-3]:
        for trial in g["trials"]:
            d = trial["detail"]
            if "ticket" in d:
                expected.append([d["ticket"],trial["initial"]["cart"],*d["consent"]])
    assert sorted(expected)==sorted(records[-2]["consents"])
    assert len({r[0] for r in expected})==len(expected)
    rows = []
    plans = policy.schedule()
    for g in groups:
        *timed, retry, split = g["trials"]
        limit = plans[g["index"]][-1]
        origin = g["changes"][0]["committed"]
        cutoff = origin + limit*SECOND
        if g["scenario"] == "release":
            opening, = [x for x in g["changes"] if x["key"]==g["held"] and x["seq"]%2==0]
            assert opening["start"] >= max(t["first"]["end"] for t in g["trials"])+int(g["delay"]*SECOND)
        if g["scenario"] == "race":
            writer = split["detail"]["writer"]
            assert split["detail"]["start"] <= writer["start"] <= writer["end"] <= split["finish"]
        for t in timed:
            arm, d = t["arm"], t["detail"]
            target = policy.target(arm,limit)
            assert d["patience_ns"]==limit*SECOND and d["cutoff"]==cutoff
            assert d["checkpoint"]==target
            action = validate_decision(dict(g,trials=[t,retry,split]),tickets,
                        target=target,decide=policy.advise,amounts=dict(arm=arm,patience=limit),
                        patience_ns=limit*SECOND)
            submitted = d.get("start", d.get("dispatch"))
            if t["result"]=="abandoned":
                assert t["finish"] >= cutoff and t["after"]==t["initial"]==t["reapproved"]
                assert submitted is None or submitted>=cutoff
                assert "retry" not in d and "checkout" not in d
                assert "ticket" not in d or d["consent"]==["withdrawn",None]
                submitted = None
            elif submitted is not None:
                assert d["decision_time"] <= submitted < cutoff and submitted <= t["finish"]
            if t["result"] in ("committed","partial"):
                assert submitted is not None
            rows.append(dict(group=g["index"],scenario=g["scenario"],delay=g["delay"],
                      limit_s=limit,arm=arm,action=action,result=t["result"],
                      dispatch_ns=None if submitted is None else submitted-origin,
                      finish_ns=t["finish"]-origin))
    assert len(rows)==len(groups)*len(policy.TIMED)
    def summaries(sample):
        return {arm:summarize([x for x in sample if x["arm"]==arm]) for arm in policy.TIMED}
    by_limit = {str(limit):summaries([x for x in rows if x["limit_s"]==limit])
                for limit in policy.LIMITS}
    for limit,cohort in by_limit.items():
        planned = sum(len(held)==1 and p==int(limit) for _,_,held,_,p in plans)
        assert planned and all(s["carts"]==planned for s in cohort.values())
    assert sum(x["result"]=="abandoned" for x in rows)==sum(
        s["abandoned"] for cohort in by_limit.values() for s in cohort.values())
    return dict(report,consents=Counter(r[2] for r in expected),
                timed=summaries(rows),by_limit=by_limit,rows=rows)


if __name__=="__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps(report["timed"],indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n", encoding="utf8")
