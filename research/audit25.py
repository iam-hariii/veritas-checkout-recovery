"""Audit Phase 25 from pre-existing carts through persisted Saleor orders."""
from decimal import Decimal
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

from audit16 import audit as audit_orders, load
from phase25 import advise, cases, SECOND, WINDOW, CHECKPOINT

SHARES = (2000, 5000, 8000)


def validate_decision(g, tickets, *, target=CHECKPOINT, decide=advise, amounts=None, patience_ns=None):
    trial, retry, split = g["trials"]
    detail = trial["detail"]
    origin = g["changes"][0]["committed"]
    deadline = origin + (WINDOW if patience_ns is None else patience_ns)
    timeout = "expired" if patience_ns is None else "abandoned"
    held = g["held"]
    selected = "B" if held == "A" else "A"
    opening, = [x for x in g["changes"] if x["key"] == held and not x["seq"]%2]
    if "retry" in retry["detail"]:
        assert opening["end"] <= retry["detail"]["dispatch"] <= retry["detail"]["retry"]["start"]
    assert trial["first"]["end"] <= detail["checked"] <= detail["decision_time"] <= trial["finish"]
    assert detail["checked"] >= min(origin+target, opening["end"],deadline)
    state = detail["state"]
    if patience_ns is not None and detail["checked"] >= deadline:
        assert state is None and detail["same"] is None
    else:
        assert detail["same"] is True and set(state)==set(g["initial"])
    for k, v in (state or {}).items():
        original = g["initial"][k]
        if k == held:
            if detail["checked"] >= opening["end"]:
                assert v == [opening["seq"],True,False]
            elif detail["decision_time"] < opening["start"]:
                assert v == original
            else:
                assert v in (original,[opening["seq"],False,False],[opening["seq"],True,False])
        else:
            writer = split["detail"].get("writer")
            if not writer or detail["decision_time"] < writer["start"]:
                assert v == original
            elif detail["checked"] >= writer["end"]:
                assert v == [writer["seq"],False,False]
            else:
                assert v in (original,[writer["seq"],False,False])
    action = decide(g["initial"], state, detail["decision_time"]-origin, **(amounts or {}),
                    current=detail["same"], preference="flexible")
    assert action == detail["action"]
    result = trial["result"]
    if action == "abandoned":
        assert patience_ns is not None and detail["decision_time"] >= deadline
        assert result == "abandoned"
        assert not set(detail).intersection(("ticket","dispatch","retry","checkout","start","consent"))
    elif action == "full":
        assert "ticket" not in detail
        assert detail["decision_time"] <= detail["dispatch"]
        if detail["dispatch"] >= deadline:
            assert result == timeout and "retry" not in detail
        else:
            assert result == "committed"
            assert detail["dispatch"] <= detail["retry"]["start"] <= detail["retry"]["end"] <= trial["finish"]
    elif action == "split":
        terms = detail["terms"]
        assert "retry" not in detail
        assert detail["decision_time"] <= detail["start"] <= trial["finish"]
        assert terms["selected"] == selected and terms["lines"] == trial["initial"]["items"]
        assert terms["cart"] == trial["initial"]["cart"] and terms["amount"] == 0
        assert terms["versions"] == split["detail"]["terms"]["versions"]
        assert detail["ticket"] and detail["ticket"] not in tickets
        tickets.add(detail["ticket"])
        if detail["start"] >= deadline:
            assert result == timeout and detail["consent"] == ["withdrawn",None]
            assert "checkout" not in detail
        elif result != "partial":
            assert g["scenario"] == "race" and result in ("stale","approval_changed")
            assert detail["consent"] == ["ready",None]
            if "checkout" in detail:
                assert not detail["child"]["exists"] and not detail["child"]["orders"]
    else:
        assert action == result == "refresh" and "ticket" not in detail and "retry" not in detail
    return action


def score(groups, labels=("adaptive","always_wait","always_split")):
    results = {}
    for index, label in enumerate(labels):
        outcomes = Counter()
        elapsed, success = [], []
        totals = {str(v):0 for v in SHARES}
        on_time = 0
        for g in groups:
            r = g["trials"][index]
            outcome = r["result"]
            outcomes[outcome] += 1
            seconds = (r["finish"]-g["changes"][0]["committed"])/SECOND
            elapsed.append(seconds)
            if outcome in ("committed","partial"):
                success.append(seconds)
                on_time += int(r["finish"] <= g["deadline"])
                for value in SHARES:
                    totals[str(value)] += 10000 if outcome == "committed" else value
        results[label] = dict(outcomes=dict(outcomes),orders=len(success),
            units=2*outcomes["committed"]+outcomes["partial"], within_10s=on_time,
            median_result_s=median(elapsed), median_order_s=median(success) if success else None,
            modeled_value=totals)
    return results


def audit(records, *, experiment=None):
    if not __debug__:
        raise RuntimeError("Assertions required")
    counts = audit_orders(records, from_block=True, adaptive=True, experiment=experiment)
    image, meta, scope, *groups, bg, db, end = records
    assert image["image"].startswith("sha256:")
    checked_lines = []
    for cart,k,qty,*amounts in db["prices"]:
        assert qty == 1 and len(amounts)==5 and all(Decimal(n)==0 for n in amounts)
        checked_lines.append((cart,k))
    assert sorted(checked_lines)==sorted((cart,key[-1]) for key,cart,_ in db["receipts"])
    heads = dict(A=2,B=2)
    seeded = last = groups[0]["seeded"]
    tickets = {g["trials"][-1]["detail"]["ticket"] for g in groups if len(g["held"])==1}
    outcomes = Counter()
    actions = Counter()
    overlap = 0
    single = []
    rows = []
    plans = experiment.cases() if experiment else cases()
    for g, plan in zip(groups,plans,strict=True):
        assert g["delay"] == plan[3]
        assert seeded == g["seeded"] and last <= g["checked"]
        assert g["existing"] == [r["initial"] for r in g["trials"]]
        first = min(r["first"]["start"] for r in g["trials"])
        assert g["checked"] <= first
        assert all(r["first"]["end"] <= r["finish"] for r in g["trials"])
        last = max(r["finish"] for r in g["trials"])
        held = g["held"]
        changes = g["changes"]
        assert [x["key"] for x in changes[:len(held)]] == list(held)
        if held:
            assert g["deadline"] == changes[0]["committed"] + WINDOW
        for k in heads:
            assert g["initial"][k] == [heads[k]+int(k in held),k not in held,False]
        for x in changes[:len(held)]:
            assert g["checked"] <= x["start"] <= x["end"] <= first
        writer = g["trials"][-1]["detail"].get("writer")
        assert bool(writer) == (g["scenario"]=="race")
        for x in sorted(changes+([writer] if writer else []), key=lambda u:u["start"]):
            heads[x["key"]] += 1
            assert x["seq"] == heads[x["key"]]
            assert x["start"] <= x["committed"] <= x["end"]
            last = max(last,x["end"])
        assert all(v%2==0 for v in heads.values())
        if len(held)!=1:
            continue
        single.append(g)
        start = changes[0]["committed"]
        if all(any(r["start"] < last and start < r["end"] for r in b["results"])
               for b in bg["background"]):
            overlap += 1
        if experiment:
            continue
        action = validate_decision(g,tickets)
        actions[action] += 1
        a,w,s = g["trials"]
        wait_ok = w["result"] == "committed"
        split_ok = s["result"] == "partial"
        if not (wait_ok or split_ok):
            outcomes["neither_control"] += 1
        elif action not in ("full","split"):
            outcomes["abstained"] += 1
        else:
            outcomes["correct" if (action=="full") == wait_ok else "wrong"] += 1
        rows.append(dict(index=g["index"],scenario=g["scenario"],delay=g["delay"],held=held,
            action=action,decision_s=(a["detail"]["decision_time"]-start)/SECOND,
            results=[t["result"] for t in g["trials"]],
            elapsed_s=[(t["finish"]-start)/SECOND for t in g["trials"]]))
    assert heads == {k:v["active"] for k,v in db["authority"].items()}
    assert overlap > 0 and len(single)==sum(len(p[2])==1 for p in plans)
    traffic = Counter(r["decision"] for b in bg["background"] for r in b["results"])
    report = dict(image=image["image"],existing_carts=sum(len(g["trials"]) for g in groups),concurrent_groups=overlap,
        background=traffic,orders=traffic["committed"]+sum(c["partial"]+c["committed"] for c in counts.values()),
        receipts=len(db["receipts"]),zero_price_lines=len(checked_lines),openings=sum(len(v["versions"]) for v in db["authority"].values()),
        unsafe_restores=0,restricted_commits=0,retained=sum(c["partial"] for c in counts.values()))
    if experiment:
        return report, single, tickets
    return dict(report,actions=actions,comparison=outcomes,strategies=score(single),groups=rows)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps({k:v for k,v in report.items() if k!="groups"},indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n", encoding="utf8")
