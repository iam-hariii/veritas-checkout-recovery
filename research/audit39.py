"""Replay matched approvals, cart preservation and transaction-ordered receipts."""
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import sys
from audit15 import load, decode
from policy import ledger
from phase39 import CASES

OFFER = {"renew","during_release","decline","double","churn","reblocked"}
RENEWED = OFFER - {"decline","churn"}
STABLE = {"stable","other_release"}
DENIALS = {"expired":"expired","withdrawn":"withdrawn","cart_edit":"cart_changed"}


def history(db,keys):
    heads=dict.fromkeys(keys.values(),0)
    live={}
    opened={k:[] for k in heads}
    receipts=[]
    previous=0
    for n,key,v,op,cart,xid in db["events"]:
        assert n>previous and key in heads and xid>0
        previous=n
        if op=="close":
            assert v==heads[key]+1
            heads[key]=v
            live.pop(key,None)
        elif op=="open":
            assert v==heads[key] and key not in live
            src=db["authority"][key[-1]]
            assert v in src["versions"] and ledger(list(map(tuple,src["events"][:v])),False)=="restore"
            opened[key].append(v)
            live[key]=v
        else:
            assert op=="receipt" and live.get(key)==v and cart
            receipts.append([key,cart,v])
    assert live==heads and sorted(receipts)==sorted(db["receipts"])
    for letter,key in keys.items():
        src=db["authority"][letter]
        assert src["active"]==heads[key] and not src["quarantine"]
        assert src["versions"]==opened[key]==list(range(2,heads[key]+1,2))
        assert src["opens"]==len(opened[key])
        assert src["events"]==[[i,"docs",(i+1)//2,"block" if i%2 else "release"]
                              for i in range(1,heads[key]+1)]
    return heads


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,*groups,db,end=records
    assert image["image"].startswith("sha256:") and end=={"complete":True}
    assert scope["variants"]==dict(A=meta["target"],B=meta["sibling"])
    keys={k:scope["scope"]+":"+k for k in ("A","B")}
    heads=history(db,keys)
    repeat=scope["repeat"]
    assert type(repeat) is bool
    assert [g["case"] for g in groups]==list(reversed(CASES) if repeat else CASES)
    versions=dict.fromkeys(keys.values(),2)
    tickets={}
    carts=set()
    orders={}
    receipts=[]
    results={k:Counter() for k in ("control","candidate")}
    recovered=[]
    for index,g in enumerate(groups):
        case=g["case"]
        k=g["selected"]
        assert k==("A" if (index+repeat)%2 else "B")
        held="A" if k=="B" else "B"
        key=keys[k]
        old=versions[key]
        changes=g["changes"]
        expected=[held]
        if case=="other_release":
            expected.append(held)
        elif case!="stable":
            expected.extend([k]*({"blocked":1,"during_hold":1,"churn":4,"reblocked":3}.get(case,2)))
        assert [e["key"] for e in changes[:len(expected)]]==expected
        for n,e in enumerate(changes):
            letter=e["key"]
            versions[keys[letter]]+=1
            assert e["seq"]==versions[keys[letter]] and e["start"]<=e["committed"]<=e["end"]
            if n+1==len(expected):
                assert g["final"]=={a:[versions[b],versions[b]%2==0,False] for a,b in keys.items()}
                assert [x["key"] for x in changes[n+1:]]==[a for a in keys if not g["final"][a][1]]
        right=g["candidate"]
        if case.startswith("during_"):
            assert right["first"]=={"state":"current"}
            attempts=[g[m]["tries"][0] for m in results]
            assert len({a["pid"] for a in attempts})==2
            assert max(a["start"] for a in attempts)<=changes[1]["start"]
            assert changes[len(expected)-1]["end"]<=min(a["end"] for a in attempts)
        review=right["review"]
        if case in OFFER:
            assert review==dict(state="offer",terms=dict(right["terms"],versions={key:old+2}))
            assert right["confirmed"] is (case!="decline")
            assert right["decision"]["state"]==dict(churn="offer_changed",decline="declined").get(case,"renewed")
        else:
            assert "decision" not in right
            assert review==dict(state="current" if case in STABLE else DENIALS.get(case,"unavailable"))
        if case=="renew":
            assert [a["state"] for a in right["invalid"]]==["wrong_customer","wrong_cart","offer_changed","confirmation_required"]
        if case=="double":
            assert sorted(a["state"] for a in right["answers"])==["renewed","withdrawn"]
            assert len({a["pid"] for a in right["answers"]})==2
            assert right["decision"] in right["answers"]
        for mode,counts in results.items():
            t=g[mode]
            initial=t["initial"]
            cart=initial["cart"]
            assert cart not in carts and initial["exists"] and not initial["orders"]
            carts.add(cart)
            assert {a:v[1] for a,v in initial["items"].items()}=={"A":1,"B":1}
            assert t["terms"]==dict(cart=cart,channel=scope["channel"],selected=k,
                                   currency=scope["currency"],lines=initial["items"],amount=0,versions={key:old})
            before=t["expected"]
            if case=="cart_edit":
                assert before==dict(initial,items={k:initial["items"][k],held:[initial["items"][held][0],2]})
            else:
                assert before==initial
            fresh=mode=="candidate" and case in RENEWED
            tries=t["tries"]
            want=[]
            if case in STABLE:
                want=["committed"]
            elif case.startswith("during_"):
                want=["stale"]
            elif mode=="control":
                want=[DENIALS.get(case,"approval_changed")]
            if fresh:
                want.append("approval_changed" if case=="reblocked" else "committed")
                assert right["limit"]==dict(state="renewal_limit")
                assert right["consent_replay"]==dict(state="withdrawn")
            assert [a["result"] for a in tries]==want
            counts.update(want)
            original=t["ticket"]
            assert original not in tickets
            status="withdrawn" if case=="withdrawn" or fresh or (mode=="candidate" and case=="decline") else "ready"
            tickets[original]=[t["terms"],status,None,True,None,None]
            if fresh:
                replacement=right["decision"]["ticket"]
                assert replacement not in tickets
                tickets[replacement]=[review["terms"],"ready",None,True,original,True]
            after=before
            for i,a in enumerate(tries):
                renewing=fresh and i==len(tries)-1
                assert a["ticket"]==(replacement if renewing else original)
                assert a["start"]<a["end"]
                if i:
                    assert tries[i-1]["end"]<a["start"]
                if a["result"] in ("committed","stale"):
                    child=a["child"]
                    assert child["cart"]==a["checkout"] and child["cart"] not in carts
                    carts.add(child["cart"])
                    assert not child["exists"] and not child["items"]
                    native=a["native"]
                    assert not native["errors"] and not native["confirmationNeeded"]
                    order=native["order"]
                    assert order["total"]["gross"]==dict(amount=0,currency=scope["currency"])
                    assert order["lines"]==[dict(quantity=1,variant=dict(id=scope["variants"][k]))]
                    assert a["retained"]=={held:initial["items"][held]}
                    if a["result"]=="committed":
                        pk=decode(order["id"],"Order")
                        token=decode(child["cart"],"Checkout")
                        assert child["orders"]==[pk] and pk not in orders
                        orders[pk]=(token,k)
                        receipts.append([key,token,old+2 if renewing else old])
                        tickets[a["ticket"]][1:3]=["used",order["id"]]
                        after=dict(initial,items=a["retained"])
                        if renewing:
                            recovered.append(case)
                            dup=t["duplicate"]
                            assert dup["ticket"]==replacement and dup["result"]=="used"
                            assert dup["after"]==after and "checkout" not in dup
                    else:
                        assert not child["orders"]
                else:
                    assert "checkout" not in a
                assert a["after"]==after
            assert t["after"]==t["reapproved"]==after
    assert versions==heads and sorted(receipts)==sorted(db["receipts"])
    assert len(db["orders"])==len(orders)
    for pk,cart,k,qty,*amounts in db["orders"]:
        assert orders.pop(pk)==(cart,k) and qty==1 and len(amounts)==5 and all(Decimal(x)==0 for x in amounts)
    assert not orders and len(tickets)==len(db["tickets"])
    assert tickets=={ticket:rest for ticket,*rest in db["tickets"]}
    assert set(recovered)=={"renew","during_release","double"}
    return dict(phase=39,repeat=repeat,pairs=len(groups),results=results,recovered=recovered,
                explicit_replacements=len(RENEWED),orders=len(receipts),retained=len(receipts),
                openings=sum(v//2 for v in heads.values()),unsafe_restores=0,restricted_commits=0,
                duplicate_orders=0)


if __name__=="__main__":
    path=Path(sys.argv[1])
    report=dict(audit(load(path)),source=path.name)
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(report)
