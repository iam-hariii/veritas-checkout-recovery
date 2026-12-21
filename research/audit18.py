"""Separate complete runs by role. Do not tune on the evaluation runs."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from statistics import mean

import audit13
import audit14
import audit16
from phase18 import Forecaster, Hold, REGIME, WINDOWS, estimate, scores, subset

ROOT=Path(__file__).resolve().parent
FILES={"train":"saleor13-64020f22c0.jsonl","validation":"saleor13-dae3e35d9a.jsonl",
       "test":"saleor14-ab149bf68f.jsonl","shift":"saleor16-f3f92dba64.jsonl"}


def extract(role):
    records=audit13.load(ROOT/FILES[role])
    with redirect_stdout(StringIO()):
        {"train":audit13,"validation":audit13,"test":audit14,"shift":audit16}[role].audit(records)
    pairs=[]
    if role=="shift":
        # Only initially held single listings, never a later competing hold.
        for g in records[3:-3]:
            if len(g["held"])==1:
                block,release=[u for u in g["changes"] if u["key"]==g["held"]]
                pairs.append((block,release))
    else:
        traffic=records[4]
        assert traffic["pace"]==3
        for writer in traffic["writers"]:
            updates=writer["updates"]
            # Stop wakes writers and can shorten the last hold, even with a recorded release.
            pairs.extend(zip(updates[:-2:2],updates[1:-2:2],strict=True))
    result=[]
    for block,release in pairs:
        assert block["key"]==release["key"] and block["seq"]%2==1
        assert release["seq"]==block["seq"]+1
        assert block["committed"]<=block["end"]<=release["start"]<=release["committed"]<=release["end"]
        result.append(Hold(block["key"],(release["end"]-block["committed"])/1e9))
    return result


def evaluate(model,rows,regime):
    report={}
    details=[]
    for w in WINDOWS:
        loss=scores(model.rows,rows,w)
        method=model.method[w]
        mae={m:mean(abs(estimate(subset(model.rows,r.listing,m),w)["median_s"]-r.seconds)
                    for r in rows) for m in ("pooled","listing")}
        reasons=Counter()
        for i,r in enumerate(rows):
            for eligible in (2000,5000,8000):
                cart=dict(eligible=1,held=1,eligible_value=eligible,held_value=10000-eligible,
                          current=True,preference="flexible",window_s=w)
                advice,reason=model.advise(r.listing,regime,**cart)
                reasons[reason]+=1
                payoffs={"wait":10000*int(r.seconds<=w),"split":eligible}
                details.append(dict(index=i,listing=r.listing,seconds=r.seconds,window=w,
                    eligible=eligible,action=advice.action,reason=reason,
                    payoff=payoffs.get(advice.action),**payoffs))
        selected=[r for r in details if r["window"]==w and r["action"]!="choice"]
        report[w]=dict(method=method,cleared=sum(r.seconds<=w for r in rows),brier=loss,
                       selected_brier=loss[method],median_forecast_mae_s=mae,
                       reasons=dict(reasons),ranked=len(selected),cases=len(rows)*3,
                       value={k:sum(r[k] for r in selected) for k in ("payoff","wait","split")})
    return report,details


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    train,validation=extract("train"),extract("validation")
    model=Forecaster(train,validation)
    report=dict(files=FILES,development={role:[vars(r) for r in rows]
                for role,rows in (("train",train),("validation",validation))},
                validation=model.validation,methods=model.method)
    for role,regime in (("test",REGIME),("shift","matched-triplets")):
        rows=extract(role)
        metrics,details=evaluate(model,rows,regime)
        report[role]=dict(n=len(rows),metrics=metrics,details=details)
    return report


if __name__=="__main__":
    report=build()
    print("Development", {k:len(v) for k,v in report["development"].items()},report["methods"])
    for name in ("test","shift"):
        print(name,report[name]["n"])
        for w,m in report[name]["metrics"].items():
            print(w,m["cleared"],{k:round(v,4) for k,v in m["brier"].items()},
                  m["ranked"],m["cases"],m["value"],m["reasons"])
        print("MAE",m["median_forecast_mae_s"])
    (ROOT/"phase18-report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
