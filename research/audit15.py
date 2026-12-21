"""Replay saved Saleor partial-purchase records without Docker."""
import base64
import json
from pathlib import Path
import sys
from policy import ledger


def decode(value,kind):
    prefix,pk = base64.b64decode(value).decode().split(":",1)
    assert prefix==kind
    return pk


def load(path):
    return list(map(json.loads,Path(path).read_text().splitlines()))


EXPECTED = dict(opt_out="missing",wrong_buyer="wrong_customer",wrong_cart="wrong_cart",
                withdrawn="withdrawn",expired="expired",quantity_change="cart_changed",
                after_removal="interrupted",after_consumption="interrupted",
                block_during_split="stale",changed_revision="approval_changed",
                partial="committed",replay="used",held_no_consent="missing",
                release_without_consent="missing",later="committed")


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,*rows,db,end = records
    assert end=={"complete":True}
    variants = scope["variants"]
    assert variants=={"A":meta["target"],"B":meta["sibling"]} and variants["A"]!=variants["B"]
    keys = {k:scope["scope"]+":"+k for k in variants}
    offers = {}
    groups = []
    for r in rows:
        if "full_cart_denied" in r:
            groups.append((r,[]))
        elif "offer" in r:
            if r["confirmed"]:
                assert r["ticket"] and r["ticket"] not in offers
                offers[r["ticket"]]=r["offer"]
            else:
                assert r["ticket"] is None
        else:
            groups[-1][1].append(r)
    assert [x["held"] for x,_ in groups]==["A","B"]
    receipts = []
    used,orders = set(),set()
    for header,tests in groups:
        assert [(r["case"],r["result"]) for r in tests]==list(EXPECTED.items())
        by = {r["case"]:r for r in tests}
        held = header["held"]
        now = "B" if held=="A" else "A"
        cart = header["full_cart_denied"]
        original = header["items"]
        assert set(original)==set(variants) and all(x[1]==2 for x in original.values())
        saved = {held:original[held]}
        assert by["wrong_buyer"]["actor"]!="fixture-owner"
        assert by["wrong_cart"]["cart"]!=cart
        assert by["quantity_change"]["pre"]["items"][now][1]==2
        assert offers[by["quantity_change"]["ticket"]]["lines"][now][1]==1
        assert by["replay"]["ticket"]==by["partial"]["ticket"]
        assert by["changed_revision"]["ticket"]==by["block_during_split"]["ticket"]
        assert by["block_during_split"]["detail"]["writer"]["key"]==now
        assert by["release_without_consent"]["gates"][held][1]
        assert not by["held_no_consent"]["gates"][held][1]
        for r in tests:
            pre,post = r["pre"],r["post"]
            if r["case"] not in ("wrong_cart","quantity_change"):
                assert r["cart"]==cart
                assert pre["items"]==(saved if r["case"] in (
                    "replay","held_no_consent","release_without_consent","later") else original)
            if r["result"]!="committed":
                assert pre==post and not r["orders"]
                if r["result"] in ("interrupted","stale"):
                    assert r["detail"]["retained"]==saved
                    assert r["detail"]["native"]["order"]
                    assert pre["consent"]==["ready",None]
                continue
            partial = r["case"]=="partial"
            selected = now if partial else held
            key = keys[selected]
            ticket = r["ticket"]
            terms = offers[ticket]
            assert ticket not in used and r["actor"]=="fixture-owner"
            used.add(ticket)
            assert terms["cart"]==cart and terms["channel"]==meta["channel"]
            assert terms["lines"]==pre["items"] and terms["selected"]==selected
            seq,enabled,bad = r["gates"][selected]
            assert enabled and not bad and terms["versions"]=={key:seq}
            detail = r["detail"]
            checkout = detail["checkout"]
            assert (checkout!=cart)==partial
            if partial:
                assert not r["gates"][held][1] and detail["retained"]==saved
            assert post["items"]==(saved if partial else {})
            assert post["exists"]==partial and post["carts"]==pre["carts"]-int(not partial)
            assert post["orders"]==pre["orders"]+1 and post["receipts"]==pre["receipts"]+1
            raw = detail["native"]
            order = raw["order"]
            assert not raw["errors"] and not raw["confirmationNeeded"]
            assert order["lines"]==[dict(quantity=2,variant=dict(id=variants[selected]))]
            assert terms["amount"]==0 and order["total"]["gross"]==dict(amount=0,currency=terms["currency"])
            assert order["id"] not in orders and r["orders"]==[decode(order["id"],"Order")]
            orders.add(order["id"])
            assert pre["consent"]==["ready",None] and post["consent"]==["used",order["id"]]
            receipts.append([key,decode(checkout,"Checkout"),seq])
    assert len(used)==len(orders)==4
    assert sorted(db["receipts"])==sorted(receipts)
    observed = []
    for k,key in keys.items():
        source = db["authority"][k]
        history = list(map(tuple,source["events"]))
        assert history==[(i,"docs",(i+1)//2,"block" if i%2 else "release") for i in range(1,7)]
        assert source["versions"]==[2,4,6] and not source["quarantine"]
        head,active = 0,None
        openings=[]
        for n,listing,v,action,cart,xid in db["events"]:
            if listing!=key:
                continue
            if action=="close":
                assert v==head+1
                head,active=v,None
            elif action=="open":
                assert v==head and ledger(history[:v],False)=="restore"
                active=v
                openings.append(v)
            else:
                assert action=="receipt" and active==v
                observed.append([key,cart,v])
        assert openings==source["versions"]
    assert sorted(observed)==sorted(receipts)
    print("2 partial purchases, 2 retained lines, 2 separately approved later orders")
    print("26 non-commits preserved state, 4 unique receipts, 6 approved openings, zero unsafe restores")


if __name__=="__main__":
    audit(load(sys.argv[1]))
