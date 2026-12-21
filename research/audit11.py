"""Audit the saved Saleor responses, durable mutations and admission decisions."""
import json
import sys
from statistics import median
from pathlib import Path
from policy import ledger

OPS = ("create","add","update","complete")


def lines(raw, op):
    assert not raw["errors"], raw
    if op == "complete":
        assert not raw["confirmationNeeded"]
        assert raw["order"]["total"]["gross"]["amount"] == 0
        items = raw["order"]["lines"]
    else:
        items = raw["checkout"]["lines"]
    return sorted((x["variant"]["id"],x["quantity"]) for x in items)


def audit(path):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,*records,end = map(json.loads,Path(path).read_text().splitlines())
    rescue = records.pop() if records[-1].get("rescue") else None
    summary = records.pop()
    assert end == {"complete": True}
    target,side = meta["target"],meta["sibling"]
    assert target != side and meta["fixture_field"] == "is_available_for_purchase"
    ids = scope["variants"]
    assert set(ids) == {target,side} and len(set(ids.values())) == 2
    state = summary["final"]
    assert state["versions"] == list(range(2,15,2))
    assert state["active"] == 14 and state["opens"] == 7 and not state["quarantine"]
    for version in state["versions"]:
        assert ledger([tuple(e) for e in state["events"][:version]],False) == "restore"
    main = [r for r in records if "stage" in r]
    controls = [r for r in records if "control" in r]
    pairs = [r for r in records if "pair" in r]
    assert len(records) == len(main)+len(controls)+len(pairs)
    assert [r["op"] for r in controls] == list(OPS)
    for control in controls:
        assert [e["code"] for e in control["raw"]["errors"]] == ["UNAVAILABLE_VARIANT_IN_CHANNEL"]
    print("Native hidden listing controls",[(r["op"], [e["code"] for e in r["raw"]["errors"]]) for r in controls])
    matrix = [("seed","create","allowed"),("seed","create","sibling")]
    for stage,decision in (("blocked","closed"),("offline","unavailable")):
        matrix.extend((stage,op,decision) for op in OPS)
        matrix.append((stage,"create","sibling"))
        if stage=="blocked":
            matrix.append(("blocked","add","closed"))
    matrix.extend(("during_write",op,"revoked") for op in OPS)
    matrix.append(("lost_during_write","complete","unavailable"))
    matrix.extend(("recovered",op,"allowed") for op in OPS[:3])
    matrix.extend([("mixed_block","complete","closed")]*2)
    matrix.extend([("recovered","complete","allowed"),("mixed_recovered","complete","allowed")])
    assert [(r["stage"],r["op"],r["decision"]) for r in main] == matrix
    old,other = [r["raw"]["checkout"] for r in main[:2]]
    assert old["id"] != other["id"]
    mixed = sorted([(target,1),(side,1)])
    def expected(r):
        op = r["op"]
        if op == "create":
            return [(side if r["decision"]=="sibling" else target,1)]
        if op == "add" or r.get("stage") == "mixed_recovered":
            return mixed
        return [(target,2 if op=="update" or r.get("stage")=="recovered" else 1)]

    if rescue:
        a = rescue["source_before"]
        assert a == rescue["source_after"] and not a["active"]
        assert a["versions"] == state["versions"] and a["events"][:-1] == state["events"]
        assert ledger(list(map(tuple,a["events"])),False) == "block"
        assert a["admissions"] == state["admissions"]+1
        assert rescue["addition"]["admission"] is True
        assert lines(rescue["addition"]["raw"],"add") == mixed
        assert rescue["denial"]["decision"] == "closed" and not rescue["denial"]["raw"]
        assert rescue["before"] == rescue["unchanged"]
        assert rescue["before"]["lines"] == sorted([[ids[target],1],[ids[side],1]])
        assert rescue["reduced"]["lines"] == [[ids[side],1]]
        for cart in [rescue["addition"]["raw"]["checkout"],rescue["deletion"]["checkout"]]:
            assert cart["id"] == rescue["cid"]
        assert [x["id"] for x in rescue["addition"]["raw"]["checkout"]["lines"]
                if x["variant"]["id"] == target] == [rescue["removed"]]
        assert lines(rescue["deletion"],"delete") == [(side,1)]
        assert rescue["sale"]["decision"] == "sibling"
        assert lines(rescue["sale"]["raw"],"complete") == [(side,1)]
        assert rescue["after"]["orders"] == rescue["before"]["orders"]+1
        assert rescue["after"]["carts"] == rescue["before"]["carts"]-1
        assert not rescue["after"]["lines"]
        print("Verified sibling-only completion with restriction still active")
    closed = 0
    for r in main:
        op,stage,decision = r["op"],r["stage"],r["decision"]
        before,after = r["before"],r["after"]
        if op == "update":
            assert r["line"] == old["lines"][0]["id"]
        if op != "create":
            assert r["cid"] in (old["id"],other["id"])
            if op == "add" and r["vid"] == side:
                assert r["cid"] == old["id"]
            if op == "complete" or op=="update":
                assert any(v==ids[target] for v,q in before["lines"])
        if decision in ("closed","unavailable","revoked"):
            closed += 1
            assert before == after and r["admission"] is not True
            if stage in ("during_write","lost_during_write"):
                assert lines(r["raw"],op) == expected(r)
                if stage == "during_write":
                    assert r["admission"] is False
            else:
                assert r["raw"] is None
            continue
        if decision == "allowed":
            assert r["admission"] is True and r["prepared"] in state["versions"]
            assert r["prepared"] == (2 if stage=="seed" else 14 if op=="complete" else 12)
        else:
            assert r["vid"] == side and r["admission"] is None
        assert lines(r["raw"],op) == expected(r)
        assert after["orders"]-before["orders"] == int(op=="complete")
        assert after["carts"]-before["carts"] == int(op=="create")-int(op=="complete")
        if op in ("add","update"):
            assert r["raw"]["checkout"]["id"] == r["cid"]
            assert after["lines"] == sorted([[ids[v],q] for v,q in expected(r)])
        if op=="complete":
            assert not after["lines"]
    assert [r["cid"] for r in main[-4:]] == [other["id"],old["id"],old["id"],other["id"]]
    assert main[-1]["after"]["orders"] - main[0]["before"]["orders"] == 2
    assert len(pairs) == 48
    assert state["admissions"] == sum(r["decision"]=="allowed" for r in main+pairs)
    print(image["image"],len(main),"functional requests,",closed,"denials, 2 zero-total completions")
    print("Median milliseconds: native / guarded / paired delta / gate RPC")
    for op in OPS:
        group = [r for r in pairs if r["op"]==op]
        assert [(r["pair"],r["guarded"]) for r in group] == [
            (i,b) for i in range(6) for b in (bool(i%2),not bool(i%2))]
        for r in group:
            assert lines(r["raw"],op)==expected(r)
            if r["guarded"]:
                assert r["decision"]=="allowed" and r["prepared"]==2 and r["admission"] is True
            else:
                assert r["decision"]=="native" and not r["gate_ns"]
        a,b = [[r["elapsed_ns"] for r in group if r["guarded"]==flag] for flag in (False,True)]
        durations = (a,b,[y-x for x,y in zip(a,b)],[r["gate_ns"] for r in group if r["guarded"]])
        print(op,*[round(median(v)/1e6,3) for v in durations])
    return main


if __name__ == "__main__":
    audit(sys.argv[1])
