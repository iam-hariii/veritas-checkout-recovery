"""Crash only local fixture workers and disconnect the fixture checkout transaction."""
from phase31 import outcome


def restart31(service):
    before=service.worker.pid
    service.stop()
    service.start()
    assert before!=service.worker.pid


def deny31(fn):
    try:
        fn()
    except Refused as exc:
        return str(exc)
    raise AssertionError("unexpected approval")


def run31():
    for g in guards.values():
        g.install()
    install_observer()
    install()
    for k in guards:
        change(k)
        change(k)
    cart=seed("AB")
    initial=observe(cart)
    emit(scope=scope13,variants=variants,initial=initial)
    gate=guards["A"]
    source,shop=services["A"]
    for version,stage in ((4,"before"),(6,"after")):
        change("A")
        assert gate.enqueue((version,"docs",version//2,"release"))=="queued"
        def interrupt(src,store,budget):
            return recover(src,store,budget,crash=stage)
        result=gate.reconcile(source,shop,interrupt)
        code=source.worker.exitcode
        assert result=="unknown" and code in (71,72)
        denied=attempt(cart,"AB")
        source.start()
        snapshot=source.call("snapshot")
        restart31(shop)
        reopened=gate.reconcile(source,shop,recover)
        repeated=gate.reconcile(source,shop,recover)
        emit(version=version,stage=stage,code=code,result=result,denied=denied,
             snapshot=snapshot,reopened=reopened,repeated=repeated,gate=gate.read())
    change("A")
    assert gate.enqueue((8,"docs",4,"release"))=="queued"
    def supersede():
        assert gate.enqueue((9,"docs",5,"block"))=="queued"
    result=gate.reconcile(source,shop,recover,before_publish=supersede)
    restart31(source)
    restart31(shop)
    emit(superseded=result,replayed=gate.reconcile(source,shop,recover),
         gate=gate.read(),denied=attempt(cart,"AB"))
    def issue():
        terms=dict(cart=cart,channel=slug,lines=items(cart),selected="B",amount=0,
                   currency=row.channel.currency_code,versions=read_set([guards["B"].key]))
        return approve(buyer,terms,confirmed=True)
    stale=issue()
    change("B")
    change("B")
    restart31(services["B"][0])
    denied=deny31(lambda:purchase(cart,stale,buyer,None,{}))
    assert withdraw(stale)
    emit(stale=denied,after=observe(cart),status=outcome(stale,buyer,cart))
    ticket=issue()
    failed={}
    before=configure()
    error=deny31(lambda:purchase(cart,ticket,buyer,"disconnect",failed))
    after=configure()
    emit(disconnect=error,pids=[before,after],after=observe(cart),
         child=observe(failed["checkout"]),status=outcome(ticket,buyer,cart))
    # Discard the committed reply, replace both services and the DB session.
    purchase(cart,ticket,buyer,None,{})
    connections.close_all()
    restart31(services["B"][0])
    restart31(services["B"][1])
    recovered=outcome(ticket,buyer,cart)
    replay=deny31(lambda:purchase(cart,ticket,buyer,None,{}))
    other=deny31(lambda:outcome(ticket,"another-buyer",cart))
    wrong=deny31(lambda:outcome(ticket,buyer,initial["items"]["A"][0]))
    invalid=[deny31(lambda:outcome(*params)) for params in (
        ("bad-id",buyer,cart),(ticket," ",cart),(ticket,buyer,None))]
    remainder=observe(cart)
    change("A")
    emit(recovered=recovered,repeated=outcome(ticket,buyer,cart),retry=replay,
         wrong_buyer=other,wrong_cart=wrong,invalid=invalid,remainder=remainder,after=observe(cart))
    keys=[g.key for g in guards.values()]
    with connections["default"].cursor() as cur:
        cur.execute("""SELECT n,listing,seq,action,cart::text,xid FROM veritas13_events
                       WHERE listing=ANY(%s) ORDER BY n""",[keys])
        events=cur.fetchall()
        cur.execute("""SELECT o.id::text,o.checkout_token,l.variant_id,l.quantity,
                        l.unit_price_net_amount,l.unit_price_gross_amount,l.total_price_net_amount,
                        l.total_price_gross_amount,l.unit_discount_amount,r.listing,r.seq
                        FROM order_order o JOIN order_orderline l ON l.order_id=o.id
                        JOIN veritas12_receipts r ON r.cart::text=o.checkout_token
                        WHERE r.listing=ANY(%s)""",[keys])
        orders=[[pk,c,codes[v],qty,*map(str,amounts),k,version]
                for pk,c,v,qty,*amounts,k,version in cur.fetchall()]
        cur.execute("SELECT status,order_id FROM veritas15_consent WHERE terms->>'cart'=%s ORDER BY status",[cart])
        consents=cur.fetchall()
    emit(events=events,orders=orders,consents=consents,
         authority={k:services[k][0].call("inspect") for k in guards})


with ExitStack() as stack:
    for k in guards:
        folder=root11/k
        folder.mkdir()
        services[k]=(Service(folder,"authority"),Service(folder,"commerce"))
        for service in services[k]:
            stack.callback(service.stop)
    run31()
tmp11.cleanup()
emit(complete=True)
