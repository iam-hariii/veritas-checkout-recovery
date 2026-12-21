"""Run after the Phase 13 adapter definitions, with a fresh pair of authorities."""
from random import Random
from phase14 import RetryQueue


def allocation():
    rng = Random(1401)
    arms = {}
    for profile in profiles:
        arms[profile] = []
        for _ in range(12):
            first = bool(rng.randrange(2))
            arms[profile].extend([first,not first])
    return arms


def shopper(profile, carts, barrier, pace, assigned, queue):
    try:
        pid = configure()
        barrier.wait(90)
        results = []
        for cid,authorized in zip(carts,assigned,strict=True):
            result = attempt(cid,profile)
            result["authorized"] = authorized
            results.append(result)
            queue.offer(result,cid,authorized=authorized)
            if result["decision"]!="committed":
                sleep(max(0,pace-(clock()-result["start"])/1e9))
        return dict(worker=profile,pid=pid,results=results)
    finally:
        connections["default"].close()


def publisher(key,barrier,stop,pace,queue):
    try:
        pid = configure()
        barrier.wait(90)
        updates = []
        stop.wait(pace*(0.4 if key=="A" else 1.5))
        while not stop.is_set():
            updates.append(change(key))
            stop.wait(pace*(1.1 if key=="A" else 1.4))
            updates.append(change(key))
            queue.published()
            stop.wait(pace*(3 if key=="A" else 4))
        return dict(worker=key,pid=pid,updates=updates)
    finally:
        connections["default"].close()


def retry_worker(barrier,queue):
    try:
        pid = configure()
        barrier.wait(90)
        queue.worker(lambda p:read_set([guards[k].key for k in p]),attempt)
        return pid
    finally:
        connections["default"].close()


def experiment(streams,pace):
    print("Starting randomized traffic",file=sys.stderr,flush=True)
    queue = RetryQueue()
    assigned = allocation()
    stop = Event()
    barrier = Barrier(8)
    with ThreadPoolExecutor(max_workers=8) as executor:
        retry = [executor.submit(retry_worker,barrier,queue) for _ in range(2)]
        writers = [executor.submit(publisher,k,barrier,stop,pace,queue) for k in guards]
        jobs = [executor.submit(shopper,k,streams[k],barrier,pace,assigned[k],queue)
                for k in profiles]
        try:
            clients = [job.result() for job in jobs]
        finally:
            # Stop dispatch before any end-of-test releases. Already dispatched
            # purchases still face the complete transactional revision check.
            queue.close()
            stop.set()
        changes = [w.result() for w in writers]
        retry_pids = [r.result() for r in retry]
    emit(batch="traffic",clients=clients,writers=changes,pace=pace,window=queue.window,
         cutoff=queue.closed,retry_pids=retry_pids,tickets=queue.outcomes)
    done = {t["cart"] for t in queue.outcomes if t["outcome"]=="committed"}
    return {c["worker"]:[cid for cid,r in zip(streams[c["worker"]],c["results"],strict=True)
                          if r["decision"]!="committed" and r["cart"] not in done] for c in clients}


def run14():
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
        carts[profile] = [seed(profile) for _ in range(28)]
    baseline = batch("steady",{k:v[:4] for k,v in carts.items()})
    times = [r["end"]-r["start"] for c in baseline for r in c["results"]]
    pace = max(.15,min(3,median(times)/1e9))
    pending = experiment({k:v[4:] for k,v in carts.items()},pace)
    batch("recovery",pending)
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
    run14()
tmp11.cleanup()
emit(complete=True)
