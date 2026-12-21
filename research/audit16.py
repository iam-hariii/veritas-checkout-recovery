"""Audit matched carts independently of benchmark control flow."""
from collections import Counter, defaultdict
from statistics import median
import sys
from audit15 import load, decode
from policy import ledger


def audit(records, *, from_block=False, adaptive=False, experiment=None):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,*groups,bg,db,end = records
    assert end=={"complete":True} and scope["window"]==10**10
    ids = scope["variants"]
    assert ids=={"A":meta["target"],"B":meta["sibling"]} and ids["A"]!=ids["B"]
    keys = {k:scope["scope"]+":"+k for k in ids}
    heads = dict.fromkeys(keys.values(),0)
    active,tx = {},{}
    receipts = defaultdict(dict)
    versions = defaultdict(list)
    previous=0
    for n,key,v,op,cart,xid in db["events"]:
        assert n>previous and key in heads
        previous=n
        if op=="close":
            assert v==heads[key]+1
            heads[key]=v
            active.pop(key,None)
        elif op=="open":
            assert v==heads[key] and key not in active
            history = db["authority"][key[-1]]["events"]
            assert ledger(list(map(tuple,history[:v])),False)=="restore"
            active[key]=v
            versions[key].append(v)
        else:
            assert op=="receipt" and active.get(key)==v
            assert key not in receipts[cart] and tx.setdefault(cart,xid)==xid
            receipts[cart][key]=v
    for k,key in keys.items():
        src=db["authority"][k]
        assert src["events"]==[[i,"docs",(i+1)//2,"block" if i%2 else "release"]
                               for i in range(1,heads[key]+1)]
        assert versions[key]==src["versions"] and src["active"]==active[key]==heads[key]
        assert not src["quarantine"]
    assert sorted(db["receipts"])==sorted([k,c,v] for c,d in receipts.items() for k,v in d.items())
    orders=set()
    purchased=set()

    def verify(cart,raw,persisted,snapshot,profile):
        assert cart not in purchased and receipts.get(cart)==snapshot
        assert set(snapshot)=={keys[k] for k in profile}
        assert not raw["errors"] and not raw["confirmationNeeded"]
        order=raw["order"]
        assert order["id"] not in orders and order["total"]["gross"]["amount"]==0
        assert persisted==[decode(order["id"],"Order")]
        assert sorted((l["variant"]["id"],l["quantity"]) for l in order["lines"])==sorted(
            (ids[k],1) for k in profile)
        orders.add(order["id"])
        purchased.add(cart)

    bg_counts=Counter()
    spans=[]
    assert [b["key"] for b in bg["background"]]==["A","B"]
    for stream in bg["background"]:
        k=stream["key"]
        last=0
        spans.append((stream["results"][0]["start"],stream["results"][-1]["end"]))
        for r in stream["results"]:
            assert r["profile"]==k and last<=r["start"]<r["end"]
            last=r["end"]
            bg_counts[r["decision"]]+=1
            if r["decision"]=="committed":
                verify(r["cart"],r["raw"],r["orders"],r["snapshot"],k)
            else:
                assert r["decision"] in ("closed","stale") and not r["orders"] and r["remaining"]==[[k,1]]

    counts=defaultdict(Counter)
    elapsed=defaultdict(list)
    seen=set()
    tickets=set()
    plans=[("open",""),("hold","A"),("release","B"),("both","AB"),
           ("hold","B"),("release","A"),("race","A")]
    arms = ["adaptive" if adaptive else "full","retry","split"]
    if experiment:
        assert adaptive and from_block
        arms = list(experiment.ARMS)
        expected = [(p,s,h) for p,s,h,_ in experiment.cases()]
    elif adaptive:
        from phase25 import cases
        assert from_block
        expected = [(p,s,h) for p,s,h,_ in cases()]
    else:
        expected = [(p,s,h) for p in ("AB","BA") for s,h in (plans if p=="AB" else reversed(plans))]
    assert [(g["profile"],g["scenario"],g["held"]) for g in groups]==expected
    for index,g in enumerate(groups):
        assert g["index"]==index
        scenario,held=g["scenario"],g["held"]
        assert {k for k,x in g["initial"].items() if not x[1]}==set(held)
        assert [r["arm"] for r in g["trials"]]==arms
        assert len({r["pid"] for r in g["trials"]+bg["background"]})==len(arms)+2
        for r in g["trials"]:
            arm="adaptive" if experiment and r["arm"] in experiment.CARTS else r["arm"]
            initial,after=r["initial"],r["after"]
            assert after==r["reapproved"] and after["cart"]==initial["cart"]
            cid=initial["cart"]
            cart=decode(cid,"Checkout")
            assert cart not in seen and initial["exists"] and not initial["orders"]
            seen.add(cart)
            assert {k:v[1] for k,v in initial["items"].items()}=={"A":1,"B":1}
            first=r["first"]
            assert first["cart"]==cart and first["profile"]==g["profile"]
            assert first["decision"]==("closed" if held else "committed")
            if held:
                assert not first["orders"] and first["remaining"]==[["A",1],["B",1]]
            detail=r["detail"]
            if arm=="adaptive" and len(held)==1 and r["result"]!="partial":
                # Phase 25 checks the decision, deadline and any aborted ticket.
                if r["result"]=="committed":
                    assert detail["retry"]["cart"]==cart and detail["retry"]["decision"]=="committed"
                else:
                    allowed = {"refresh","expired","stale","approval_changed"}
                    if experiment and hasattr(experiment,"LIMITS"):
                        allowed.add("abandoned")
                    assert r["result"] in allowed
            elif arm=="retry" and held:
                deadline = (g["changes"][0]["committed"] if from_block else first["end"]) + scope["window"]
                if "retry" in detail:
                    assert scenario=="release"
                    assert first["end"]<=detail["dispatch"]<deadline
                    assert detail["retry"]["cart"]==cart and detail["retry"]["decision"]==r["result"]
                else:
                    assert r["result"]=="expired" and r["finish"]>=deadline
            elif arm in ("split","adaptive") and len(held)==1:
                selected="B" if held=="A" else "A"
                terms=detail["terms"]
                assert terms["cart"]==cid and terms["lines"]==initial["items"]
                assert terms["selected"]==selected and terms["amount"]==0
                assert terms["versions"]=={keys[selected]:g["initial"][selected][0]}
                assert detail["ticket"] and detail["ticket"] not in tickets
                tickets.add(detail["ticket"])
                assert detail["retained"]=={held:initial["items"][held]}
                assert detail["child"]["cart"]==detail["checkout"]!=cid and not detail["child"]["exists"]
                if scenario=="race" and arm=="split":
                    assert r["result"]=="stale" and not detail["child"]["orders"]
                    assert detail["consent"]==["ready",None] and not g["final"][selected][1]
                else:
                    assert r["result"]=="partial" and after["items"]==detail["retained"]
                    assert after["exists"] and not after["orders"]
                    assert detail["consent"]==["used",detail["native"]["order"]["id"]]
                    verify(decode(detail["checkout"],"Checkout"),detail["native"],
                           detail["child"]["orders"],terms["versions"],selected)
            else:
                assert r["result"]==first["decision"]
            if r["result"]=="committed":
                done=detail.get("retry",first)
                assert not after["exists"] and not after["items"]
                verify(cart,done["raw"],after["orders"],done["snapshot"],g["profile"])
            elif r["result"]!="partial":
                assert after==initial
            if r["result"] in ("partial","committed"):
                elapsed[r["arm"]].append((r["finish"]-first["start"])/1e9)
            counts[r["arm"]][r["result"]]+=1
    assert set(receipts)==purchased and len(orders)==len(purchased)
    assert max(a for a,b in spans)<min(b for a,b in spans)
    for arm,c in counts.items():
        print(arm,dict(c),"units",2*c["committed"]+c["partial"],
              "median seconds to success",round(median(elapsed[arm]),3))
    print("Background",dict(bg_counts),"common span seconds",round((min(b for a,b in spans)-max(a for a,b in spans))/1e9,2))
    print("Orders",len(orders),"receipts",len(db["receipts"]),"safe openings",sum(map(len,versions.values())))
    return counts


if __name__=="__main__":
    audit(load(sys.argv[1]))
