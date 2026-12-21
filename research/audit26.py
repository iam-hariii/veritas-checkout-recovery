"""Verify Phase 26 checkout, advisory and paired outcome evidence."""
from collections import Counter
import json
from pathlib import Path
import sys

import phase26
from phase25 import SECOND, CHECKPOINT
from audit25 import load, audit as check_carts, score, validate_decision


def payoff(trial, share):
    return {"committed":10000, "partial":share}.get(trial["result"], 0)


def paired(groups, label):
    share = phase26.CARTS[label][0]
    index = phase26.ARMS.index(label)
    fixed, candidate = Counter(), Counter()
    pairs = Counter()
    for group in groups:
        trials = group["trials"]
        values = []
        for trial, summary in ((trials[0],fixed), (trials[index],candidate)):
            value = payoff(trial, share)
            values.append(value)
            summary["value"] += value
            summary["within_window_value"] += value if trial["finish"] <= group["deadline"] else 0
            summary["orders"] += int(value>0)
            summary["within_window_orders"] += int(value>0 and trial["finish"] <= group["deadline"])
        pairs["better" if values[1]>values[0] else "worse" if values[1]<values[0] else "equal"] += 1
    return dict(eligible=share, fixed=fixed, value_aware=candidate, comparisons=pairs)


def sensitivity(groups):
    """Rescore observed strategies under equal weighting, keeping timing intact."""
    table = {}
    for label in (*phase26.ARMS, "value_aware"):
        by_share = {}
        for cohort, (share, _) in phase26.CARTS.items():
            index = phase26.ARMS.index(cohort if label=="value_aware" else label)
            values = [(payoff(g["trials"][index],share),
                       g["trials"][index]["finish"] <= g["deadline"]) for g in groups]
            by_share[str(share)] = dict(eventual=sum(v for v,_ in values),
                                        within_10s=sum(v for v,early in values if early))
        table[label] = dict(by_share=by_share, **{
            metric:sum(r[metric] for r in by_share.values())
            for metric in ("eventual","within_10s")})
    return table


def audit(records):
    report, single, tickets = check_carts(records, experiment=phase26)
    comparisons = {k:Counter() for k in phase26.CARTS}
    details = []
    for g in single:
        *candidates, retry, split = g["trials"]
        origin = g["changes"][0]["committed"]
        assert g["deadline"] == origin+10*SECOND
        if g["scenario"] == "release":
            opening, = [x for x in g["changes"] if x["key"]==g["held"] and x["seq"]%2==0]
            assert opening["start"] >= max(t["first"]["end"] for t in g["trials"])+int(g["delay"]*SECOND)
        if g["scenario"] == "race":
            writer = split["detail"]["writer"]
            assert split["detail"]["start"] <= writer["start"] <= writer["end"] <= split["finish"]
        row = dict(index=g["index"],scenario=g["scenario"],held=g["held"],delay=g["delay"],
                   results={t["arm"]:t["result"] for t in g["trials"]}, decisions={})
        for t in candidates:
            arm = t["arm"]
            eligible, held = phase26.CARTS[arm]
            target = phase26.checkpoint(eligible,held)
            d = t["detail"]
            assert d["amounts"] == dict(eligible=eligible,held=held)
            assert d["checkpoint"] == target
            # Verify the original fixed rule independently for the balanced cart.
            if arm=="fixed":
                assert target == CHECKPOINT
            kwargs = {} if arm=="fixed" else dict(decide=phase26.advise,amounts=d["amounts"])
            action = validate_decision(dict(g,trials=[t,retry,split]),tickets,target=target,**kwargs)
            summary = comparisons[arm]
            summary[action] += 1
            if retry["result"]!="committed" and split["result"]!="partial":
                summary["neither_control"] += 1
            elif action not in ("full","split"):
                summary["abstain"] += 1
            else:
                best = "full" if retry["result"]=="committed" else "split"
                summary["correct" if best==action else "wrong"] += 1
            row["decisions"][arm] = dict(action=action,observed_s=(d["decision_time"]-origin)/SECOND,
                                        finished_s=(t["finish"]-origin)/SECOND)
        details.append(row)
    return dict(report, sensitivity=sensitivity(single), strategies=score(single,phase26.ARMS), advice=comparisons,
                paired={k:paired(single,k) for k in phase26.CARTS}, groups=details)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps({k:v for k,v in report.items() if k!="groups"},indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n", encoding="utf8")
