"""Matched Saleor carts with a common starting state and independently committed orders."""
from threading import Event

arms = ("full","retry","split")
window_ns = 10_000_000_000


def query(q, **variables):
    # Phase 13's thread-local request path also covers child creation and deletion.
    if not hasattr(local13,"handler"):
        local13.handler = BaseHandler()
        local13.handler.load_middleware()
    req = RequestFactory(HTTP_HOST="localhost").post("/graphql/",
        data=json.dumps(dict(query=q,variables=variables)), content_type="application/json")
    response = local13.handler.get_response(req)
    payload = json.loads(response.content)
    assert response.status_code==200 and not payload.get("errors"), str(payload)[:500]
    return payload["data"]


def observe(cid):
    return dict(cart=cid,items=items(cid),exists=Checkout.objects.filter(pk=token(cid)).exists(),
                orders=list(map(str,Order.objects.filter(checkout_token=token(cid)).values_list("pk",flat=True))))


def trial(arm,cid,profile,scenario,held,ready,begin,published,*,lease=None):
    try:
        if lease is None:
            pid = configure()
            initial = observe(cid)
            ready.wait(120)
            first = attempt(cid,profile)
        else:
            pid,initial,first = lease.check(cid,profile,ready)
        terms = ticket = None
        if arm=="split" and len(held)==1:
            selected = "B" if held=="A" else "A"
            versions = read_set([guards[selected].key])
            assert versions
            terms = dict(cart=cid,channel=slug,lines=items(cid),selected=selected,amount=0,
                         currency=row.channel.currency_code,versions=versions)
            ticket = approve(buyer,terms,confirmed=True)
        begin.wait(180)
        result = first["decision"]
        finish = first["end"]
        evidence = {}
        if ticket:
            evidence.update(ticket=ticket,terms=terms,start=clock())
            try:
                purchase(cid,ticket,buyer,"block" if scenario=="race" else None,evidence)
                result = "partial"
            except Refused as exc:
                result = str(exc)
            finish = clock()
            with connections["default"].cursor() as cur:
                cur.execute("SELECT status,order_id FROM veritas15_consent WHERE id=%s",[ticket])
                evidence["consent"] = cur.fetchone()
            if "checkout" in evidence:
                evidence["child"] = observe(evidence["checkout"])
        elif arm=="retry" and result=="closed":
            deadline = first["end"]+window_ns
            published.wait(max(0,(deadline-clock())/1e9))
            eligible = read_set([guards[k].key for k in profile])
            dispatch = clock()
            if eligible and dispatch<deadline:
                again = attempt(cid,profile)
                evidence.update(dispatch=dispatch,ready=eligible,retry=again)
                result = again["decision"]
                finish = again["end"]
            else:
                result = "expired"
                finish = dispatch
        return dict(arm=arm,pid=pid,initial=initial,first=first,finish=finish,
                    detail=evidence,result=result,after=observe(cid))
    finally:
        if lease is None:
            connections.close_all()
        else:
            lease.finish()


def background(k,stop,started):
    try:
        pid = configure()
        results = []
        cid = seed(k)
        started.wait(120)
        while not stop.is_set():
            r = attempt(cid,k)
            results.append(r)
            if stop.wait(0.5):
                break
            if r["decision"]=="committed":
                cid = seed(k)
        return dict(pid=pid,key=k,results=results)
    finally:
        connections.close_all()


def run16():
    for g in guards.values():
        g.install()
    install_observer()
    install()
    for k in guards:
        change(k)
        change(k)
    emit(scope=scope13,variants=variants,window=window_ns)
    plans = [("open",""),("hold","A"),("release","B"),("both","AB"),
             ("hold","B"),("release","A"),("race","A")]
    cases = [(p,s,h) for p in ("AB","BA") for s,h in (plans if p=="AB" else reversed(plans))]
    # Isolate cart setup from the timed windows.
    carts = [[seed(p) for _ in arms] for p,_,_ in cases]
    with ExitStack() as resources:
        pool = resources.enter_context(ThreadPoolExecutor(max_workers=5))
        stop,started = Event(),Barrier(3)
        resources.callback(stop.set)
        streams = [pool.submit(background,k,stop,started) for k in guards]
        started.wait(120)
        for index,(profile,scenario,held) in enumerate(cases):
            print("Triplet",index,profile,scenario,held,file=sys.stderr,flush=True)
            changes = [change(k) for k in held]
            start_state = {k:g.read() for k,g in guards.items()}
            ready,begin,published = Barrier(3),Barrier(4),Event()
            jobs = [pool.submit(trial,arm,cid,profile,scenario,held,ready,begin,published)
                    for arm,cid in zip(arms,carts[index],strict=True)]
            try:
                begin.wait(180)
                if scenario=="release":
                    sleep(1)
                    changes.append(change(held))
                    published.set()
                trials = [j.result() for j in jobs]
            except Exception:
                for j in jobs:
                    if j.done() and j.exception():
                        raise j.exception()
                raise
            end_state = {k:g.read() for k,g in guards.items()}
            for k,g in guards.items():
                if not g.read()[1]:
                    changes.append(change(k))
            # Approval alone must leave every deferred line and order count untouched.
            for r in trials:
                r["reapproved"] = observe(r["initial"]["cart"])
                assert r["after"] == r["reapproved"]
            emit(index=index,profile=profile,scenario=scenario,held=held,changes=changes,
                 initial=start_state,final=end_state,trials=trials)
        stop.set()
        emit(background=[j.result() for j in streams])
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
    run16()
tmp11.cleanup()
emit(complete=True)
