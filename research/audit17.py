"""Replay measured outcomes first. Run a separate synthetic sensitivity study."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
import json

from audit16 import audit, load
from phase17 import recommend

ROOT = Path(__file__).resolve().parent
TOTAL = 10000
POLICIES = ("wait","split","recommend")


def replay(records):
    with redirect_stdout(StringIO()):
        audit(records)
    rows = []
    for group in records[3:-3]:
        # No scenario labels, release times or outcomes are provided to the ranker.
        held = [k for k,x in group["initial"].items() if not x[1]]
        if len(held) != 1:
            continue
        selected = next(k for k in group["initial"] if k not in held)
        for value in (2000,5000,8000):
            inputs = dict(eligible=1,held=1,eligible_value=value,held_value=TOTAL-value,
                          current=True,preference="flexible",window_s=10)
            unranked = recommend(**inputs)
            assert unranked.action=="choice"
            decision = recommend(**inputs,clearance_bp=5000)
            results = {r["arm"]:r["result"] for r in group["trials"]}
            outcomes = {"wait":TOTAL if results["retry"]=="committed" else 0,
                        "split":value if results["split"]=="partial" else 0}
            rows.append(dict(group=group["index"],selected=selected,value=value,
                             without_forecast=unranked.action,neutral_action=decision.action,
                             **outcomes,recommend=outcomes[decision.action]))
    assert len(rows)==30
    return rows


# Ten equally weighted synthetic remaining durations per independent forecast class.
# Probability comes from the distribution, never the individual outcome.
DURATIONS = {"short":[2]*6+[8]*2+[25]*2,
             "medium":[2]*2+[8]*3+[25]*5,
             "long":[2]+[8]+[25]*8}


def chance(mode, category, window):
    if mode=="value_only":
        return 5000
    if mode=="reversed":
        category={"short":"long","long":"short","medium":"medium"}[category]
    if mode=="pooled":
        sample=sum(DURATIONS.values(),[])
    else:
        sample=DURATIONS[category]
    return 10000*sum(d<=window for d in sample)//len(sample)


def simulate():
    rows=[]
    for mode,category,window,value,cost,pref in product(
            ("calibrated","pooled","reversed","value_only"),DURATIONS,(5,10,30),
            (2000,5000,8000),(0,1000),("flexible","together","no_wait")):
        bp=chance(mode,category,window)
        decision = recommend(eligible=1,held=1,eligible_value=value,held_value=TOTAL-value,
                             current=True,window_s=window,clearance_bp=bp,split_cost=cost,
                             preference=pref)
        actions = dict(wait="split" if pref=="no_wait" else "wait",
                       split="wait" if pref=="together" else "split",
                       recommend=decision.action)
        totals={p:Counter(attempts=0,purchases=0,gross=0,net=0,units=0) for p in POLICIES}
        for duration,revoked in product(DURATIONS[category],(False,False,False,False,True)):
            for p,action in actions.items():
                t=totals[p]
                t["attempts"]+=1
                # The gate vetoes all orders if the initially eligible item is revoked.
                if revoked or (action=="wait" and duration>window):
                    continue
                t["purchases"]+=1
                t["units"]+=2 if action=="wait" else 1
                t["gross"]+=TOTAL if action=="wait" else value
                t["net"]+=TOTAL if action=="wait" else value-cost
        rows.append(dict(mode=mode,category=category,window=window,value=value,
                         cost=cost,pref=pref,bp=bp,actions=actions,totals=totals))
    return rows


def report():
    if not __debug__:
        raise RuntimeError("Assertions required")
    measured = replay(load(ROOT/"saleor16-f3f92dba64.jsonl"))
    synthetic = simulate()
    print("Phase 16 outcomes with hypothetical values, totals in minor units",POLICIES)
    for value in (2000,5000,8000):
        print(value,[sum(r[p] for r in measured if r["value"]==value) for p in POLICIES])
    print("Synthetic flexible preference only: mode, policy, cases, purchases, units, mean gross, mean net")
    for mode in ("calibrated","pooled","reversed","value_only"):
        for p in POLICIES:
            t=sum((r["totals"][p] for r in synthetic if r["mode"]==mode and r["pref"]=="flexible"),Counter())
            print(mode,p,t["attempts"],t["purchases"],t["units"],
                  round(t["gross"]/t["attempts"],2),round(t["net"]/t["attempts"],2))
    for name,data in (("replay",measured),("synthetic",synthetic)):
        (ROOT/f"phase17-{name}.jsonl").write_text("".join(json.dumps(x)+"\n" for x in data),encoding="utf8")


if __name__=="__main__":
    report()
