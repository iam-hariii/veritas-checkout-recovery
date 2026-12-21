"""Appended to Phase 11's Saleor fixture and fixed mutation definitions."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep, monotonic
from uuid import uuid4
from django.db import connections
from phase12 import Fence

if not __debug__:
    raise RuntimeError("This fixture requires assertions")
db = connections["default"]
guard = Fence(f"{row.pk}:{uuid4().hex}")
guard.install()
emit(variants=variant_ids, scope=guard.key)


def event(seq):
    return (seq,"docs",(seq+1)//2,"block" if seq%2 else "release")


def receipts():
    with connections["default"].cursor() as cur:
        cur.execute("SELECT cart::text,seq FROM veritas12_receipts WHERE listing=%s ORDER BY seq,cart",
                    [guard.key])
        return cur.fetchall()


def sync(expected, hook=None):
    before = guard.read()
    result = guard.reconcile(source,shop,recover,hook)
    emit(sync=result,before=before,after=guard.read())
    assert result == expected, (result,expected)


def push():
    seq = guard.read()[0]+1
    assert guard.enqueue(event(seq)) == "queued"
    assert guard.read() == (seq,False,False)
    return seq


def block_worker(seq, started, ticket):
    conn = connections["default"]
    try:
        with conn.cursor() as cur:
            cur.execute("SET lock_timeout='20s'")
            cur.execute("SELECT pg_backend_pid()")
            ticket["pid"] = cur.fetchone()[0]
        started.set()
        t0 = clock()
        assert guard.enqueue(event(seq)) == "queued"
        return dict(pid=ticket["pid"], seq=seq, elapsed=clock()-t0,
                    receipts=receipts(), orders=Order.objects.count())
    finally:
        conn.close()


def request(stage,op,cid=None,vid=None,line=None,race=None):
    before = state(cid)
    initial = guard.read()
    response = None
    job = None
    overlap = None
    decision = "denied"
    t0 = clock()
    with transaction.atomic(durable=True):
        ids = set()
        if cid:
            cart_obj = Checkout.objects.select_for_update().get(pk=token(cid),channel_id=row.channel_id)
            ids.update(CheckoutLine.objects.select_for_update().filter(
                checkout=cart_obj).values_list("variant_id",flat=True))
        if op in ("create","add"):
            ids.add(variant_ids[vid])
        if not ids or not ids.issubset(set(variant_ids.values())):
            raise ValueError("Unmapped cart")
        protected = row.variant_id in ids
        head,enabled,quarantine = guard.read()
        if not protected or (enabled and not quarantine):
            response = native(op,cid,vid,line)
            if response["errors"]:
                raise RuntimeError(response)
            if race == "disconnect":
                source.stop()
            if race in ("block_first","order_first"):
                ready, ticket = Event(), {}
                with db.cursor() as cur:
                    cur.execute("SELECT pg_backend_pid()")
                    reader = cur.fetchone()[0]
                if race == "order_first":
                    if not guard.admit(head,token(cid)):
                        raise RuntimeError("Stale order-first candidate")
                job = pool.submit(block_worker,head+1,ready,ticket)
                if not ready.wait(20):
                    job.result()
                    raise TimeoutError("No writer")
                if race == "block_first":
                    job.result(timeout=25)
                else:
                    deadline = monotonic()+10
                    while True:
                        with db.cursor() as cur:
                            cur.execute("SELECT pg_blocking_pids(%s)",[ticket["pid"]])
                            blockers = cur.fetchone()[0]
                        if reader in blockers:
                            overlap = dict(reader=reader,blockers=blockers)
                            break
                        if monotonic() > deadline:
                            raise TimeoutError("Missing checkout lock")
                        sleep(.002)
            if not protected:
                decision = "sibling"
            elif race == "order_first" or guard.admit(head, token(cid) if op=="complete" else None):
                decision = "accepted"
            else:
                transaction.set_rollback(True)
                decision = "rolled_back"
    elapsed = clock()-t0
    observed = job.result(timeout=25) if job else None
    after = state(cid)
    if decision in ("rolled_back","denied"):
        assert before == after
    emit(stage=stage,op=op,cid=cid,vid=vid,decision=decision,raw=response,
         before=before,after=after,initial=initial,final=guard.read(),race=race,
         writer=observed,overlap=overlap,elapsed=elapsed,online=source.worker.is_alive())
    return response if decision in ("accepted","sibling") else None


def create(stage,vid=target):
    return request(stage,"create",vid=vid)["checkout"]


def run():
    push()
    sync("block")
    push()
    sync("opened")
    # Both race orders start with a previously created, eligible target cart.
    for n in range(3):
        for race in (("block_first","order_first") if n%2==0 else ("order_first","block_first")):
            cid = create("race_seed")["id"]
            request("race","complete",cid,race=race)
            sync("block")
            if race=="block_first":
                request("still_blocked","complete",cid)
            push()
            sync("opened")
            if race=="block_first":
                request("retry_same_cart","complete",cid)

    # Same five authority-outage opportunities as Phase 11.
    old = create("outage_seed")
    side = create("outage_seed",sibling)
    extra = create("outage_seed")
    request("lost_after_native","complete",extra["id"],race="disconnect")
    create("offline")
    request("offline","add",side["id"],target)
    request("offline","update",old["id"],line=old["lines"][0]["id"])
    request("offline","complete",old["id"])
    # Restrict while authority is down. Prior remote approval must not be reusable.
    seq = push()
    assert guard.enqueue(event(seq)) == "duplicate"
    sync("unavailable")
    request("offline_block","create",vid=target)
    request("offline_block","complete",side["id"])
    other = create("offline_sibling",sibling)
    request("offline_sibling","complete",other["id"])
    push()
    sync("unavailable")
    request("offline_release","complete",side["id"])
    source.start()
    # A newer restriction commits after remote activation but before local publication.
    sync("stale", push)
    request("delayed_approval","complete",side["id"])
    sync("block")
    push()
    sync("opened")
    sync("unchanged")
    request("mixed_recovered","complete",side["id"])
    # A conflicting duplicate disables access even though the approved head is unchanged.
    head = guard.read()[0]
    assert guard.enqueue((head,"other",1,"release")) == "review"
    sync("review")
    request("conflict","create",vid=target)
    emit(final_source=source.call("inspect"),receipts=receipts(),fence=guard.read())


with ExitStack() as stack:
    pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
    source = Service(root11,"authority")
    stack.callback(source.stop)
    shop = Service(root11,"commerce")
    stack.callback(shop.stop)
    run()
tmp11.cleanup()
emit(complete=True)
