"""Rebuild authority history, cart state and receipts after process failures."""
import json
import sys
from decimal import Decimal
from pathlib import Path
from audit15 import load, decode
from policy import ledger


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,before,after,conflict,stale,lost,success,db,end=records
    assert end=={"complete":True} and image["image"].startswith("sha256:")
    assert scope["variants"]==dict(A=meta["target"],B=meta["sibling"])
    initial=scope["initial"]
    assert initial["exists"] and not initial["orders"]
    assert {k:v[1] for k,v in initial["items"].items()}=={"A":1,"B":1}
    for x in (before,after,conflict):
        r=x["denied"]
        assert r["cart"]==decode(initial["cart"],"Checkout")
        assert r["decision"]=="closed" and r["snapshot"] is None
        assert not r["orders"] and r["remaining"]==[["A",1],["B",1]]
    for row,version,stage,code,active in ((before,4,"before",71,0),(after,6,"after",72,6)):
        assert (row["version"],row["stage"],row["code"])==(version,stage,code)
        assert row["result"]=="unknown" and row["snapshot"]==[version,"restore",active]
        assert row["reopened"]=="opened" and row["repeated"]=="unchanged"
        assert row["gate"]==[version,True,False]
    assert conflict["superseded"]=="stale" and conflict["replayed"]=="block"
    assert conflict["gate"]==[9,False,False]
    assert stale["stale"]=="approval_changed" and stale["status"]=={"state":"withdrawn"}
    assert stale["after"]==initial==lost["after"]
    assert lost["pids"][0]!=lost["pids"][1] and lost["disconnect"]=="disconnected"
    assert not lost["child"]["exists"] and not lost["child"]["orders"]
    assert lost["status"]=={"state":"ready"}
    received=success["recovered"]
    assert received==success["repeated"] and received["state"]=="used"
    assert success["wrong_buyer"]==success["wrong_cart"]=="unknown"
    assert success["invalid"]==["unknown"]*3
    assert success["retry"]=="used"
    assert success["remainder"]==success["after"]==dict(initial,items={"A":initial["items"]["A"]})
    assert db["consents"]==[["used",received["order"]],["withdrawn",None]]
    assert len(db["orders"])==1
    pk,child,k,qty,*amounts,listing,revision=db["orders"][0]
    assert child==received["child"]!=decode(lost["child"]["cart"],"Checkout")
    assert pk==decode(received["order"],"Order") and k=="B" and qty==1
    assert len(amounts)==5 and all(Decimal(v)==0 for v in amounts)
    assert listing==scope["scope"]+":B" and revision==4
    heads={"A":0,"B":0}
    opened={"A":[],"B":[]}
    live={}
    receipts=[]
    previous=0
    for n,key,v,op,cart,xid in db["events"]:
        assert n>previous and key==scope["scope"]+":"+key[-1]
        previous=n
        letter=key[-1]
        if op=="close":
            assert v==heads[letter]+1
            heads[letter]=v
            live.pop(letter,None)
        elif op=="open":
            assert letter not in live and heads[letter]==v
            source=db["authority"][letter]
            assert v in source["versions"] and ledger(list(map(tuple,source["events"][:v])),False)=="restore"
            opened[letter].append(v)
            live[letter]=v
        else:
            assert op=="receipt" and live.get(letter)==v
            receipts.append([key,v,cart])
    assert receipts==[[listing,revision,child]]
    assert live==heads=={"A":10,"B":4} and opened=={"A":[2,4,6,10],"B":[2,4]}
    for k,v in heads.items():
        source=db["authority"][k]
        assert source["active"]==v and not source["quarantine"]
        assert source["versions"]==list(range(2,v+1,2))
        assert source["opens"]==len(source["versions"])
        assert source["events"]==[[i,"docs",(i+1)//2,"block" if i%2 else "release"] for i in range(1,v+1)]
    return dict(phase=31,worker_crashes=2,closed_attempts=3,openings=sum(map(len,opened.values())),
                stale_publications_blocked=1,rolled_back_disconnects=1,recovered_orders=1,
                duplicate_orders=0,unauthorized_lookups_denied=2,invalid_lookups_denied=3,retained=1,
                unsafe_restores=0,restricted_commits=0)


if __name__=="__main__":
    path=Path(sys.argv[1])
    report=dict(audit(load(path)),source=path.name)
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(report)
