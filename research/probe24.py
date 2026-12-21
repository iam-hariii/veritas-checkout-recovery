def run24():
    for g in guards.values():
        g.install()
    install_observer()
    install()
    for k in guards:
        change(k)
        change(k)
    advisors = {k:Advisor(samples24,k) for k in ("fresh","warm22","warm23")}
    emit(samples=samples24,scope=scope13,variants=variants,window=window_ns)
    plans = [("open",""),("hold","A"),("release","B"),("both","AB"),
             ("hold","B"),("release","A"),("race","A")]
    cases = [(p,s,h) for p in ("AB","BA") for s,h in (plans if p=="AB" else reversed(plans))]
    # Isolate cart setup from the timed windows.
    carts = [[seed(p) for _ in arms] for p,_,_ in cases]
    seeded = clock()
    with ExitStack() as resources:
        pool = resources.enter_context(ThreadPoolExecutor(max_workers=5))
        stop,started = Event(),Barrier(3)
        resources.callback(stop.set)
        streams = [pool.submit(background,k,stop,started) for k in guards]
        started.wait(120)
        for index,(profile,scenario,held) in enumerate(cases):
            print("Triplet",index,profile,scenario,held,file=sys.stderr,flush=True)
            existing = [observe(cid) for cid in carts[index]]
            assert all(c["exists"] and not c["orders"] and set(c["items"]) == set(profile)
                       for c in existing)
            checked = clock()
            changes = [change(k) for k in held]
            start_state = {k:g.read() for k,g in guards.items()}
            blocked = "".join(sorted(k for k in existing[0]["items"] if not start_state[k][1]))
            assert blocked == held
            ready,begin,published = Barrier(3),Barrier(4),Event()
            published.deadline = (changes[0]["committed"] if held else clock())+window_ns
            advice = {k:a.predict(index,blocked,changes) for k,a in advisors.items()}
            frozen = clock()
            emit(prediction=index,existing=existing,checked=checked,seeded=seeded,
                 advice=advice,frozen=frozen,deadline=published.deadline)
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
            for a in advisors.values():
                a.finish(index,held,changes)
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
    emit(alarm={k:a.monitor.alarm for k,a in advisors.items()},events=events,receipts=receipts,authority={k:services[k][0].call("inspect") for k in guards})


with ExitStack() as stack:
    for k in guards:
        folder = root11/k
        folder.mkdir()
        services[k] = (Service(folder,"authority"),Service(folder,"commerce"))
        for service in services[k]:
            stack.callback(service.stop)
    run24()
tmp11.cleanup()
emit(complete=True)
