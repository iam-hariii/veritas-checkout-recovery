"""Independent replay of the committed PostgreSQL observation log."""
import base64
import json
import sys
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median
from policy import ledger


def load(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def percentile(values,p):
    return sorted(values)[ceil(len(values)*p)-1]


def audit(records, *, parallel_recovery=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image,meta,scope,steady,traffic,recovery,db,end = records
    assert end=={"complete":True}
    assert [x["batch"] for x in (steady,traffic,recovery)] == ["steady","traffic","recovery"]
    assert scope["variants"]=={"A":meta["target"],"B":meta["sibling"]}
    assert meta["target"]!=meta["sibling"]
    keys = {k:scope["scope"]+":"+k for k in "AB"}
    assert not steady["writers"] and not recovery["writers"]
    assert len({w["pid"] for w in traffic["writers"]+traffic["clients"]})==6
    assert [w["worker"] for w in traffic["writers"]] == ["A","B"]
    block_times = []
    openings = []
    updates = []
    for writer in traffic["writers"]:
        k = writer["worker"]
        history = db["authority"][k]
        rows = list(map(tuple,history["events"]))
        assert not history["quarantine"] and len(rows)%2==0 and history["active"]==len(rows)
        assert history["versions"] == list(range(2,len(rows)+1,2))
        assert history["opens"]==len(history["versions"])
        assert rows==[(i,"docs",(i+1)//2,"block" if i%2 else "release") for i in range(1,len(rows)+1)]
        assert len(rows)>=6
        assert [u["seq"] for u in writer["updates"]]==list(range(3,len(rows)+1))
        last = 0
        for u in writer["updates"]:
            assert u["key"]==k and last<=u["start"]<=u["committed"]<=u["end"]
            last = u["end"]
            updates.append(u)
            if u["seq"]%2:
                block_times.append((u["committed"]-u["start"])/1e6)
            else:
                openings.append((u["end"]-u["start"])/1e6)

    # Conflicting events on each listing are serialized by its guard row.
    heads = dict.fromkeys(keys.values(),0)
    active = {}
    receipts = defaultdict(dict)
    txids = {}
    independent = set()
    previous = 0
    for n,key,v,action,cart,xid in db["events"]:
        assert n>previous and key in heads
        previous = n
        if action=="close":
            assert not cart and v==heads[key]+1
            heads[key]=v
            active.pop(key,None)
        elif action=="open":
            assert not cart and key not in active and v==heads[key]
            events = db["authority"][key[-1]]["events"]
            assert ledger(list(map(tuple,events[:v])),False)=="restore"
            active[key]=v
        else:
            assert action=="receipt" and cart and active.get(key)==v
            assert key not in receipts[cart]
            assert txids.setdefault(cart,xid)==xid
            receipts[cart][key]=v

    for k,key in keys.items():
        assert active[key]==heads[key]==db["authority"][k]["active"]
        assert sum(e[1]==key and e[3]=="open" for e in db["events"])==heads[key]//2
    assert sorted(db["receipts"])==sorted([key,cart,v] for cart,rc in receipts.items() for key,v in rc.items())
    committed = set()
    failed = {}
    original = set()
    orders = set()
    summaries = {}
    withheld = set()
    for batch in (steady,traffic,recovery):
        name = batch["batch"]
        clients = batch["clients"]
        assert [c["worker"] for c in clients]==["AB","BA","A","B"]
        attempts = []
        for c in clients:
            if name!="recovery":
                assert len(c["results"])==(4 if name=="steady" else 24)
            last = 0
            for r in c["results"]:
                cart,profile = r["cart"],r["profile"]
                assert profile==c["worker"] and last<=r["start"]<r["end"]
                last = 0 if parallel_recovery and name=="recovery" else r["end"]
                if name=="recovery":
                    assert failed.pop(cart)==profile
                else:
                    assert cart not in original
                    original.add(cart)
                attempts.append(r)
                decision = r["decision"]
                if decision=="closed":
                    assert r["snapshot"] is None and r["raw"] is None
                else:
                    assert set(r["snapshot"])=={keys[k] for k in profile}
                    raw = r["raw"]
                    assert not raw["errors"] and not raw["confirmationNeeded"]
                    order = raw["order"]
                    assert order["total"]["gross"]["amount"]==0
                    assert sorted((l["variant"]["id"],l["quantity"]) for l in order["lines"])==sorted(
                        (scope["variants"][k],1) for k in profile)
                if decision=="committed":
                    assert cart not in committed and len(r["orders"])==1 and not r["remaining"]
                    assert r["orders"][0] not in orders
                    assert base64.b64decode(order["id"]).decode() == "Order:"+r["orders"][0]
                    orders.add(r["orders"][0])
                    committed.add(cart)
                    assert receipts[cart]==r["snapshot"]
                    if len(profile)==1 and not r["other"][1]:
                        independent.add(cart)
                        if r["other"][0]%2:
                            withheld.add(cart)
                else:
                    assert name=="traffic" and decision in ("closed","stale")
                    assert not r["orders"] and r["remaining"]==sorted([k,1] for k in profile)
                    failed[cart]=profile
        counts = Counter(r["decision"] for r in attempts)
        span = (max(r["end"] for r in attempts)-min(r["start"] for r in attempts))/1e9
        durations = [(r["end"]-r["start"])/1e6 for r in attempts if r["decision"]=="committed"]
        assert durations
        print(name,dict(counts),"seconds %.2f, orders/s %.2f, committed p50/p95 ms %.2f/%.2f" %
              (span,len(durations)/span,median(durations),percentile(durations,.95)))
        summaries[name] = dict(counts)
        if name=="traffic":
            assert 0<len(failed)<len(attempts)
            assert max(c["results"][0]["start"] for c in clients)<min(c["results"][-1]["end"] for c in clients)
            common = min(c["results"][-1]["end"] for c in clients) - max(c["results"][0]["start"] for c in clients)
            print("All worker streams active %.2fs" % (common/1e9))
            overlap = [u for u in updates if any(r["start"]<=u["committed"]<=r["end"] and
                       u["key"] in r["profile"] for r in attempts)]
            assert {u["key"] for u in overlap}=={"A","B"}
            print("Overlapping event commits",len(overlap),"of",len(updates))
            for c in clients:
                print(c["worker"],dict(Counter(r["decision"] for r in c["results"])))
    assert not failed and committed==original==set(receipts) and len(orders)==112
    assert all(len(receipts[c])==1 for c in independent)
    print("Single-item orders with other gate closed",len(independent),"including active hold",len(withheld))
    print("Verified",len(orders),"orders,",len(db["receipts"]),"receipts,",
          sum(v//2 for v in heads.values()),"safe openings, 0 unsafe restores or restricted commits")
    for name,values in (("block",block_times),("release to published",openings)):
        print(name,len(values),"p50/p95/max ms %.2f/%.2f/%.2f" %
              (median(values),percentile(values,.95),max(values)))
    return summaries


if __name__=="__main__":
    audit(load(sys.argv[1]))

