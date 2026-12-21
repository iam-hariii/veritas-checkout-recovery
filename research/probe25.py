"""The buyer in this local fixture explicitly accepts each valid offer."""
from contextlib import nullcontext
from phase25 import advise, CHECKPOINT, WINDOW, cases


def snapshot25():
    with transaction.atomic():
        return {k:guards[k].read(lock=True) for k in sorted(guards)}


def adaptive(cid, profile, initial_state, ready, begin, published, *,
             arm="adaptive", checkpoint=CHECKPOINT, decide=advise, amounts=None,
             patience_ns=None, policy_args=None, diagnostic=None, admission=None, finish_pair=None, lease=None):
    try:
        if lease is None:
            pid = configure()
            initial = observe(cid)
            ready.wait(120)
            first = attempt(cid,profile)
        else:
            pid,initial,first = lease.check(cid,profile,ready)
        begin.wait(180)
        result, finish, detail = first["decision"], first["end"], {}
        if sum(not v[1] for v in initial_state.values()) == 1:
            origin = published.deadline-WINDOW
            cutoff = origin + (patience_ns if patience_ns is not None else WINDOW)
            published.wait(max(0,(min(origin+checkpoint,cutoff)-clock())/1e9))
            permit = nullcontext("admitted")
            if admission is not None:
                detail["slot"] = {}
                permit = admission.slot(cutoff,detail["slot"])
            with permit as disposition:
                # Test workload sizes fit the configured backlog. No offer on refusal.
                if disposition not in ("expired","admitted"):
                    raise Refused(disposition)
                checked = clock()
                if patience_ns is not None and checked >= cutoff:
                    state, same = None, None
                else:
                    state = snapshot25()
                    same = items(cid) == initial["items"]
                decision_time = clock()
                action = decide(initial_state,state,decision_time-origin,current=same, **(policy_args or amounts or {}),
                                preference="flexible")
                detail.update(checked=checked,state=state,same=same,decision_time=decision_time,
                              action=action)
                if amounts is not None:
                    detail.update(amounts=amounts,checkpoint=checkpoint)
                if patience_ns is not None:
                    detail.update(patience_ns=patience_ns,checkpoint=checkpoint,cutoff=cutoff)
                measurement = nullcontext()
                if diagnostic is not None:
                    detail["timing"] = new29()
                    measurement = measure29(pid,detail["timing"],diagnostic.pilot and arm=="immediate")
                result = action
                if action == "full":
                    detail["dispatch"] = clock()
                    if detail["dispatch"] < cutoff:
                        with measurement:
                            detail["retry"] = attempt(cid, profile)
                        result = detail["retry"]["decision"]
                    else:
                        result = "abandoned" if patience_ns is not None else "expired"
                elif action == "split":
                    selected, = [k for k in state if state[k][1]]
                    terms = dict(cart=cid,channel=slug,lines=initial["items"],selected=selected,
                                 amount=0,currency=row.channel.currency_code,
                                 versions={guards[selected].key:state[selected][0]})
                    ticket = approve(buyer,terms,confirmed=True)
                    detail.update(ticket=ticket,terms=terms,start=clock())
                    if detail["start"] >= cutoff:
                        withdrawn = withdraw(ticket)
                        assert withdrawn
                        result = "abandoned" if patience_ns is not None else "expired"
                    else:
                        try:
                            with measurement:
                                purchase(cid,ticket,buyer,None,detail,finish_pair=finish_pair)
                            result = "partial"
                        except Refused as exc:
                            result = str(exc)
                    finish = clock()
                    with connections["default"].cursor() as cur:
                        cur.execute("SELECT status,order_id FROM veritas15_consent WHERE id=%s",[ticket])
                        detail["consent"] = cur.fetchone()
                    if "checkout" in detail:
                        detail["child"] = observe(detail["checkout"])
                if action != "split":
                    finish = clock()
        return dict(arm=arm,pid=pid,initial=initial,first=first,finish=finish,
                    detail=detail,result=result,after=observe(cid))
    finally:
        if lease is None:
            connections.close_all()
        else:
            lease.finish()


def run25(experiment=None, placement=None):
    arms25 = experiment.ARMS if experiment else ("adaptive","retry","split")
    n = len(arms25)
    for g in guards.values():
        g.install()
    install_observer()
    install()
    for k in guards:
        change(k)
        change(k)
    metadata = placement.preflight() if hasattr(placement,"preflight") else {}
    if hasattr(experiment, "calibration"):
        metadata["calibration"] = experiment.calibration
    diagnostic = experiment if hasattr(experiment,"pilot") else None
    if diagnostic:
        metadata.update(pilot=diagnostic.pilot,confirm=diagnostic.confirm)
    emit(scope=scope13,variants=variants,window=window_ns,**metadata)
    plans = experiment.cases() if experiment else cases()
    carts = [[seed(p) for _ in range(n)] for p,_,_,_ in plans]
    seeded = clock()
    with ExitStack() as resources:
        pool = resources.enter_context(ThreadPoolExecutor(max_workers=n+2))
        stop,started = Event(),Barrier(3)
        resources.callback(stop.set)
        streams = [pool.submit(background,k,stop,started) for k in guards]
        started.wait(120)
        if diagnostic:
            sampler = Thread(target=sample29,args=(stop,),daemon=True)
            sampler.start()
        for index,(profile,scenario,held,delay) in enumerate(plans):
            print("Group",index,profile,scenario,held,file=sys.stderr,flush=True)
            if diagnostic:
                mode_tags = select29(diagnostic.modes[index])
            existing = [observe(cid) for cid in carts[index]]
            assert all(c["exists"] and not c["orders"] and set(c["items"]) == set(profile)
                       for c in existing)
            checked = clock()
            changes = [change(k) for k in held]
            start_state = {k:g.read() for k,g in guards.items()}
            blocked = "".join(sorted(k for k in existing[0]["items"] if not start_state[k][1]))
            assert blocked == held
            placement_tags = {}
            if placement:
                (ready,begin,published),placement_tags = placement.group(index)
            else:
                ready,begin,published = Barrier(n),Barrier(n+1),Event()
            published.deadline = (changes[0]["committed"] if held else clock())+window_ns
            admission = experiment.admission(index) if hasattr(experiment,"admission") else None
            jobs = []
            for arm,cid in zip(arms25,carts[index],strict=True):
                if hasattr(placement,"submit"):
                    jobs.append(placement.submit(index,arm,cid,profile,start_state,scenario,held))
                    continue
                if arm in ("retry","split"):
                    jobs.append(pool.submit(trial,arm,cid,profile,scenario,held,ready,begin,published))
                    continue
                if placement:
                    jobs.append(pool.submit(placement.request,index,cid,profile,start_state,arm))
                    continue
                options = {}
                if experiment and hasattr(experiment,"options"):
                    options = experiment.options(arm,index)
                elif experiment:
                    eligible, deferred = experiment.CARTS[arm]
                    options = dict(arm=arm,checkpoint=experiment.checkpoint(eligible,deferred),
                                   amounts=dict(eligible=eligible,held=deferred),
                                   decide=experiment.advise)
                if admission is not None:
                    options["admission"] = admission
                if diagnostic:
                    options["diagnostic"] = diagnostic
                jobs.append(pool.submit(adaptive,cid,profile,start_state,ready,begin,published,**options))
            try:
                begin.wait(180)
                if scenario=="release":
                    sleep(delay)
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
            tags = mode_tags if diagnostic else placement_tags
            if admission is not None:
                assert not admission.active and not admission.queue
                tags.update(mode=experiment.modes[index],capacity=admission.capacity,peak=admission.peak)
            if hasattr(placement,"finish_group"):
                placement.finish_group(tags)
            emit(**tags,checked=checked,seeded=seeded,existing=existing,delay=delay,
                 deadline=published.deadline,index=index,profile=profile,scenario=scenario,
                 held=held,changes=changes,initial=start_state,final=end_state,trials=trials)
        stop.set()
        if diagnostic:
            select29("baseline")
            sampler.join(30)
            assert not sampler.is_alive()
        emit(background=[j.result() for j in streams])
    keys = [g.key for g in guards.values()]
    with connections["default"].cursor() as cur:
        cur.execute("SELECT n,listing,seq,action,cart::text,xid FROM veritas13_events "
                    "WHERE listing=ANY(%s) ORDER BY n",[keys])
        events = cur.fetchall()
        cur.execute("SELECT listing,cart::text,seq FROM veritas12_receipts WHERE listing=ANY(%s)",[keys])
        receipts = cur.fetchall()
        cur.execute("""
            SELECT o.checkout_token, l.variant_id, l.quantity, l.unit_price_net_amount,
                   l.unit_price_gross_amount, l.total_price_net_amount,
                   l.total_price_gross_amount, l.unit_discount_amount
            FROM order_order o JOIN order_orderline l ON o.id=l.order_id
            WHERE o.checkout_token IN (SELECT cart::text FROM veritas12_receipts
                                       WHERE listing=ANY(%s))""", [keys])
        prices = [[cart, codes[v], qty, *map(str,amounts)] for cart,v,qty,*amounts in cur.fetchall()]
        extra = {}
        if experiment and hasattr(experiment, "LIMITS"):
            cur.execute("""SELECT id::text, terms->>'cart', status, order_id
                           FROM veritas15_consent WHERE terms->>'cart'=ANY(%s)""",
                        [[cid for group in carts for cid in group]])
            extra["consents"] = cur.fetchall()
    emit(**extra,prices=prices,events=events,receipts=receipts,authority={k:services[k][0].call("inspect") for k in guards})


with ExitStack() as stack:
    placement25 = Placement(stack,experiment_module) if "Placement" in globals() else None
    for k in guards:
        folder = root11/k
        folder.mkdir()
        services[k] = (Service(folder,"authority"),Service(folder,"commerce"))
        for service in services[k]:
            stack.callback(service.stop)
    run25(globals().get("experiment_module"),placement25)
tmp11.cleanup()
emit(complete=True)

