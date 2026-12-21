"""Diagnose previously interrupted checkouts and report outcomes per source cart."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import json
from audit38 import audit as audit38
from audit39 import audit, load

ROOT = Path(__file__).parent
HISTORY = ("saleor38-verified-e92f20e95d.jsonl","saleor38-repeat-0e6abd2241.jsonl",
           "saleor38-idle-verified-c823b88d54.jsonl","saleor38-idle-repeat-e9a7ddbded.jsonl")
RUNS = ("saleor39-verified-e452b8880c.jsonl","saleor39-repeat-d1813054bc.jsonl")


def summary():
    if not __debug__:
        raise RuntimeError("Assertions required")
    races = Counter()
    for path in HISTORY:
        raw = load(ROOT/path)
        with redirect_stdout(StringIO()):
            audit38(raw)
        for g in raw[3:-3]:
            if g["scenario"]!="race":
                continue
            assert all(v[1] is False for v in g["final"].values())
            for t in g["trials"][:-2]:
                races[t["result"]]+=1
                if t["result"]=="stale":
                    assert t["initial"]==t["after"]==t["reapproved"]
                    assert t["detail"]["consent"]==["ready",None]
                    assert not t["detail"]["child"]["orders"]

    counts={m:Counter() for m in ("control","candidate")}
    retained=lost=gained=0
    diagnostics=Counter()
    for path in RUNS:
        raw=load(ROOT/path)
        report=audit(raw)
        for k in ("orders","openings","retained","unsafe_restores","restricted_commits","duplicate_orders"):
            diagnostics[k]+=report[k]
        for g in raw[3:-2]:
            done={}
            for mode,c in counts.items():
                t=g[mode]
                c["carts"]+=1
                for outcome in ("approval_changed","stale"):
                    c[outcome]+=sum(a["result"]==outcome for a in t["tries"])
                done[mode]=any(a["result"]=="committed" for a in t["tries"])
                c["ordered"]+=done[mode]
                c["unchanged"]+=t["after"]==t["expected"]
            retained+=done["control"] and done["candidate"]
            gained+=not done["control"] and done["candidate"]
            lost+=done["control"] and not done["candidate"]
    assert lost==0 and gained>0
    assert counts["candidate"]["approval_changed"]<counts["control"]["approval_changed"]
    assert all(c["carts"]==c["ordered"]+c["unchanged"] for c in counts.values())
    return dict(phase=39,prior_timed_race_outcomes=races,prior_sources=HISTORY,
                sources=RUNS,observed=counts,baseline_orders_preserved=retained,
                additional_orders=gained,lost_orders=lost,verification=diagnostics,
                scope="Scripted paired cases, explicit consent, zero-total local Saleor")


if __name__=="__main__":
    result=summary()
    (ROOT/"phase39-report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(result)
