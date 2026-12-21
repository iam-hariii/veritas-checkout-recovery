"""Two independently governed listings, four continuous checkout streams."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import sleep
from statistics import median
from uuid import uuid4
from django.db import connections
from phase12 import Fence
from django.core.handlers.base import BaseHandler
from django.test import RequestFactory
from threading import local

# Django's test client changes global request signal connections. Drive the
# middleware stack per thread instead so request cleanup cannot close another
# worker's checkout transaction. Worker shutdown owns connection cleanup.
local13 = local()


def complete_request(cid):
    if not hasattr(local13, "handler"):
        local13.handler = BaseHandler()
        local13.handler.load_middleware()
    request = RequestFactory(HTTP_HOST="localhost").post(
        "/graphql/", data=json.dumps({"query":complete_q,"variables":{"id":cid}}),
        content_type="application/json")
    response = local13.handler.get_response(request)
    if response.status_code != 200:
        raise RuntimeError((response.status_code,response.content[:250]))
    payload = json.loads(response.content)
    if payload.get("errors"):
        raise RuntimeError(str(payload["errors"])[:400])
    return payload["data"]["checkoutComplete"]

from phase13 import read_set, admit_cart, install_observer

if not __debug__:
    raise RuntimeError("Run this integration fixture with assertions")
scope13 = uuid4().hex
variants = {"A":target, "B":sibling}
codes = {variant_ids[v]:k for k,v in variants.items()}
guards = {k:Fence(scope13+":"+k) for k in variants}
profiles = ("AB","BA","A","B")
services = {}


def configure():
    with connections["default"].cursor() as cur:
        cur.execute("SET lock_timeout='30s'")
        cur.execute("SELECT pg_backend_pid()")
        return cur.fetchone()[0]


def change(key):
    guard = guards[key]
    seq = guard.read()[0]+1
    event = (seq,"docs",(seq+1)//2,"block" if seq%2 else "release")
    start = clock()
    assert guard.enqueue(event)=="queued"
    committed = clock()
    result = guard.reconcile(*services[key],recover)
    assert result == ("block" if seq%2 else "opened"), (key,seq,result)
    return dict(key=key,seq=seq,start=start,committed=committed,end=clock())


def seed(profile):
    if len(profile)==1:
        data = native("create",None,variants[profile],None)
    else:
        q = create_q.replace("$v:ID!", "$v:ID!, $w:ID!").replace(
            "{variantId:$v,quantity:1}", "{variantId:$v,quantity:1},{variantId:$w,quantity:1}")
        data = query(q, v=variants[profile[0]],w=variants[profile[1]],c=slug)["checkoutCreate"]
    assert not data["errors"], data
    assert sorted(x["variant"]["id"] for x in data["checkout"]["lines"]) == sorted(variants[k] for k in profile)
    return data["checkout"]["id"]


def attempt(cid, profile):
    t0 = clock()
    cart_id = token(cid)
    raw = other = None
    with transaction.atomic(durable=True):
        cart_query = Checkout.objects.select_for_update()
        if getattr(local13,"narrow_initial",False):
            # Only its key is read before locking lines. Keep the channel predicate.
            cart_query = cart_query.only(Checkout._meta.pk.name)
        obj = cart_query.get(pk=cart_id,channel_id=row.channel_id)
        lines = list(CheckoutLine.objects.select_for_update().filter(checkout=obj).order_by(
            "pk").values_list("variant_id","quantity"))
        # Derive scope from stored cart lines, never from the incoming profile.
        actual = sorted((codes[v],q) for v,q in lines)
        assert actual == sorted((k,1) for k in profile)
        keys = [guards[codes[v]].key for v,q in lines]
        snapshot = read_set(keys)
        decision = "closed"
        if snapshot:
            raw = complete_request(cid)
            if raw["errors"] or raw["confirmationNeeded"] or not raw["order"]:
                raise RuntimeError((profile,raw))
            order = raw["order"]
            assert order["total"]["gross"]["amount"] == 0
            assert sorted((x["variant"]["id"],x["quantity"]) for x in order["lines"]) == sorted(
                (variants[k],1) for k in profile)
            if admit_cart(keys,snapshot,cart_id):
                decision = "committed"
                if len(profile)==1:
                    other = guards["B" if profile=="A" else "A"].read()
            else:
                transaction.set_rollback(True)
                decision = "stale"
    end = clock()
    if getattr(local13,"compact_reads",False):
        verified = observe(cid)
        persisted = verified["orders"]
        remaining = sorted((k,item[1]) for k,item in verified["items"].items())
        exists = verified["exists"]
    else:
        persisted = list(Order.objects.filter(checkout_token=cart_id).values_list("pk",flat=True))
        remaining = sorted((codes[v],q) for v,q in CheckoutLine.objects.filter(
            checkout_id=cart_id).values_list("variant_id","quantity"))
        exists = Checkout.objects.filter(pk=cart_id).exists()
    if decision=="committed":
        assert not exists and not remaining and len(persisted)==1
    else:
        assert exists and remaining==actual and not persisted
    return dict(cart=cart_id,profile=profile,start=t0,end=end,snapshot=snapshot,
                decision=decision,other=other,remaining=remaining,orders=list(map(str,persisted)),raw=raw)


def checkout_worker(profile,carts,barrier,pace):
    try:
        pid = configure()
        barrier.wait(90)
        results = []
        for cid in carts:
            result = attempt(cid,profile)
            results.append(result)
            # A fast denial must not exhaust the backlog before restrictions clear.
            if result["decision"]!="committed" and pace:
                sleep(max(0,pace-(clock()-result["start"])/1e9))
        return dict(worker=profile,pid=pid,results=results)
    finally:
        connections["default"].close()


def writer_worker(key,barrier,stop,pace):
    try:
        pid = configure()
        barrier.wait(90)
        updates = []
        # Independent schedules deliberately drift relative to one another.
        stop.wait(pace*(0.4 if key=="A" else 1.5))
        while not stop.is_set():
            updates.append(change(key))
            stop.wait(pace*(1.1 if key=="A" else 1.4))
            updates.append(change(key))
            stop.wait(pace*(3 if key=="A" else 4))
        return dict(worker=key,pid=pid,updates=updates)
    finally:
        connections["default"].close()


def batch(name,streams,pace=0):
    print("Starting",name, file=sys.stderr,flush=True)
    stop = Event()
    barrier = Barrier(6 if name=="traffic" else 4)
    with ThreadPoolExecutor(max_workers=6) as executor:
        workers = [executor.submit(checkout_worker,k,streams[k],barrier,pace) for k in profiles]
        writers = [executor.submit(writer_worker,k,barrier,stop,pace) for k in guards] if name=="traffic" else []
        try:
            clients = [future.result() for future in workers]
        finally:
            stop.set()
        changes = [future.result() for future in writers]
    emit(batch=name,pace=pace,clients=clients,writers=changes)
    return clients


def run13():
    for guard in guards.values():
        guard.install()
    install_observer()
    for k in guards:
        change(k)
        change(k)
    emit(scope=scope13,variants=variants)
    carts = {}
    for profile in profiles:
        print("Preparing",profile,file=sys.stderr,flush=True)
        carts[profile] = [seed(profile) for i in range(28)]
    baseline = batch("steady",{k:v[:4] for k,v in carts.items()})
    times = [r["end"]-r["start"] for c in baseline for r in c["results"]]
    pace = max(.15,min(3,median(times)/1e9))
    traffic = batch("traffic",{k:v[4:] for k,v in carts.items()},pace)
    retries = {}
    for client_result in traffic:
        k = client_result["worker"]
        retries[k] = [cid for cid,r in zip(carts[k][4:], client_result["results"],strict=True)
                      if r["decision"]!="committed"]
    batch("recovery",retries)
    keys = [g.key for g in guards.values()]
    with connections["default"].cursor() as cur:
        cur.execute("SELECT n,listing,seq,action,cart::text,xid FROM veritas13_events "
                    "WHERE listing=ANY(%s) ORDER BY n",[keys])
        events = cur.fetchall()
        cur.execute("SELECT listing,cart::text,seq FROM veritas12_receipts WHERE listing=ANY(%s)",[keys])
        receipts = cur.fetchall()
    emit(events=events,receipts=receipts,authority={k:services[k][0].call("inspect") for k in guards})


with ExitStack() as stack:
    for k in guards:
        folder = root11/k
        folder.mkdir()
        services[k] = (Service(folder,"authority"),Service(folder,"commerce"))
        for service in services[k]:
            stack.callback(service.stop)
    run13()
tmp11.cleanup()
emit(complete=True)
