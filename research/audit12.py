"""Verify the admission receipts, block ordering and business outcomes offline."""
import base64
import json
from pathlib import Path
from statistics import median
import sys

from policy import ledger


def load(path):
    return list(map(json.loads,Path(path).read_text().splitlines()))


def token(cid):
    kind,sep,value = base64.b64decode(cid).decode().partition(":")
    assert sep and kind == "Checkout"
    return value


def audit(path):
    if not __debug__:
        raise RuntimeError("Use assertions")
    image,meta,scope,*records,final,end = load(path)
    assert end == {"complete":True}
    old = load(Path(__file__).with_name("saleor11-3bd8c6a039.jsonl"))
    assert old[0] == image
    target,side = meta["target"],meta["sibling"]
    assert target != side and meta["fixture_field"] == "is_available_for_purchase"
    ids = scope["variants"]
    assert set(ids)=={target,side} and len(set(ids.values()))==2
    source = final["final_source"]
    history = list(map(tuple,source["events"]))
    assert len(history)==18 and final["fence"]==[18,False,True]
    assert history == [(n,"docs",(n+1)//2,"block" if n%2 else "release") for n in range(1,19)]
    assert source["versions"]==list(range(2,19,2)) and source["active"]==18
    for v in source["versions"]:
        assert ledger(history[:v],False)=="restore"
    syncs = [r for r in records if "sync" in r]
    assert [r["sync"] for r in syncs] == ["block","opened"]*7 + [
        "unavailable","unavailable","stale","block","opened","unchanged","review"]
    opened = []
    for r in syncs:
        v,enabled,bad = r["after"]
        if r["sync"]=="opened":
            assert enabled and not bad and v in source["versions"]
            assert r["before"]==[v,False,False]
            opened.append(v)
        elif r["sync"]=="unchanged":
            assert r["before"] == r["after"] == [18,True,False]
        else:
            assert not enabled
        if r["sync"]=="stale":
            assert r["before"]==[16,False,False] and r["after"]==[17,False,False]
    assert opened==list(range(2,15,2))+[18]

    rows = [r for r in records if "stage" in r]
    assert len(rows)+len(syncs)==len(records)
    def group(stage):
        return [r for r in rows if r["stage"]==stage]
    expected = {"race_seed":6,"race":6,"still_blocked":3,"retry_same_cart":3,
                "outage_seed":3,"lost_after_native":1,"offline":4,"offline_block":2,
                "offline_sibling":2,"offline_release":1,"delayed_approval":1,
                "mixed_recovered":1,"conflict":1}
    assert {k:len(group(k)) for k in expected} == expected and len(rows)==sum(expected.values())
    receipts = []
    waits = []
    orders = set()
    active = None
    for r in records:
        if "sync" in r:
            active = r["after"] if r["after"][1] else None
            continue
        op,cid,d = r["op"],r["cid"],r["decision"]
        stage = r["stage"]
        before,after = r["before"],r["after"]
        v,enabled,bad = r["initial"]
        if stage in ("offline","lost_after_native","offline_block","offline_release","offline_sibling"):
            assert not r["online"]
        if stage in ("still_blocked","offline_block","offline_release","delayed_approval","conflict"):
            assert d=="denied" and not enabled and r["raw"] is None and before==after
            continue
        raw = r["raw"]
        assert raw and not raw["errors"]
        obj = raw["order"] if op=="complete" else raw["checkout"]
        actual = sorted([ids[line["variant"]["id"]],line["quantity"]] for line in obj["lines"])
        if op=="complete":
            assert actual == before["lines"] and not raw["confirmationNeeded"]
            assert obj["total"]["gross"]["amount"] == 0
        elif op=="create":
            assert actual == [[ids[r["vid"]],1]]
        else:
            assert obj["id"] == cid and after["lines"] == actual
        protected = any(key==ids[target] for key,q in actual)
        if protected:
            assert enabled and not bad and r["initial"]==active and v in opened
        if stage=="race":
            assert op=="complete" and protected
            w = r["writer"]
            assert w["seq"]==v+1 and r["final"]==[v+1,False,False]
            assert w["orders"]==after["orders"]
            if r["race"]=="block_first":
                assert d=="rolled_back" and before==after and not r["overlap"]
                assert w["receipts"]==sorted(receipts,key=lambda p:(p[1],p[0]))
                continue
            assert r["race"]=="order_first"
            lock = r["overlap"]
            assert lock["reader"] in lock["blockers"] and w["pid"]!=lock["reader"]
            waits.append(w["elapsed"]/1e6)
        assert d==("accepted" if protected else "sibling")
        assert after["orders"]-before["orders"] == int(op=="complete")
        assert after["carts"]-before["carts"] == int(op=="create")-int(op=="complete")
        if op=="complete":
            assert not after["lines"] and obj["id"] not in orders
            orders.add(obj["id"])
            if protected:
                receipts.append([token(cid),v])
            if stage=="race":
                assert w["receipts"]==sorted(receipts,key=lambda p:(p[1],p[0]))
    assert len(waits)==3 and len(receipts)==9 and len(orders)==10
    assert final["receipts"]==sorted(receipts,key=lambda p:(p[1],p[0]))
    assert len({cart for cart,v in receipts})==len(receipts)
    denied = [r["cid"] for r in group("race") if r["race"]=="block_first"]
    assert denied==[r["cid"] for r in group("still_blocked")]==[r["cid"] for r in group("retry_same_cart")]
    assert [r["cid"] for r in group("race")]==[r["raw"]["checkout"]["id"] for r in group("race_seed")]
    old_outage = [r for r in old if r.get("stage") in ("offline","lost_during_write") and r["decision"]=="unavailable"]
    new_outage = group("offline")+group("lost_after_native")
    assert [r["op"] for r in new_outage]==[r["op"] for r in old_outage]==["create","add","update","complete","complete"]
    assert all(r["decision"]=="accepted" for r in new_outage)
    mixed = group("offline")[1]["cid"]
    assert all(group(stage)[-1]["cid"]==mixed for stage in
               ("offline_block","offline_release","delayed_approval","mixed_recovered"))
    assert group("mixed_recovered")[0]["before"]["lines"]==sorted([[ids[target],1],[ids[side],1]])
    print(image["image"])
    print("Local activations",opened,"unsafe restores 0; protected receipts",len(receipts))
    print("3 rollbacks and same-cart recoveries; 3 checkout-first commits before block")
    print("Median competing block request duration %.2f ms" % median(waits))
    print("Eligible outage operations accepted: Phase 11 0/5; Phase 12 5/5 (2 completions)")
    print("10 zero-value orders including 1 sibling-only order; blocked mixed cart retained")


if __name__ == "__main__":
    audit(sys.argv[1])

