"""Paired existing carts and deterministic restriction races on real Saleor."""
import phase39


def inspect39(terms):
    cart = terms["cart"]
    require(terms["channel"]==slug and terms["currency"]==row.channel.currency_code
            and terms["amount"]==0,"terms_changed")
    Checkout.objects.select_for_update().get(pk=token(cart),channel_id=row.channel_id)
    require(items(cart,True)==terms["lines"],"cart_changed")
    key = guards[terms["selected"]].key
    require(set(terms["versions"])=={key},"wrong_listing")
    return read_set([key],lock=True)


def review39(ticket,actor,cart,**kwargs):
    try:
        return phase39.review(ticket,actor,cart,inspect39,**kwargs)
    except Refused as e:
        return dict(state=str(e))


def try39(cart,ticket,actor,finish=None):
    evidence = dict(ticket=ticket,start=clock())
    try:
        evidence["result"]=purchase(cart,ticket,actor,None,evidence,finish_pair=finish)
    except Refused as e:
        evidence["result"]=str(e)
    evidence.update(end=clock(),after=observe(cart))
    if "checkout" in evidence:
        evidence["child"]=observe(evidence["checkout"])
    return evidence


def worker39(fn,*args,**kwargs):
    try:
        pid=configure()
        return dict(fn(*args,**kwargs),pid=pid)
    finally:
        connections.close_all()


def run39():
    for g in guards.values():
        g.install()
    install_observer()
    install()
    phase39.install()
    for k in guards:
        change(k)
        change(k)
    emit(scope=scope13,variants=variants,repeat=repeat39,channel=slug,currency=row.channel.currency_code)
    prior_orders=set(map(str,Order.objects.values_list("pk",flat=True)))
    cases = list(phase39.CASES)
    if repeat39:
        cases.reverse()
    carts = [(seed("BA" if repeat39 else "AB"),seed("AB" if repeat39 else "BA")) for _ in cases]
    for index,(case,pair) in enumerate(zip(cases,carts,strict=True)):
        print("Pair",index,case,file=sys.stderr,flush=True)
        selected = "A" if (index+repeat39)%2 else "B"
        held = "B" if selected=="A" else "A"
        events=[]
        def move(k):
            events.append(change(k))
        move(held)
        def issue(cart):
            initial = observe(cart)
            terms = dict(cart=cart,lines=initial["items"],channel=slug,selected=selected,
                         currency=row.channel.currency_code,amount=0,
                         versions=read_set([guards[selected].key]))
            assert terms["versions"]
            ticket = approve(buyer,terms,confirmed=True,seconds=-1 if case=="expired" else 900)
            if case=="withdrawn":
                assert withdraw(ticket)
            if case=="cart_edit":
                lid=graphene.Node.to_global_id("CheckoutLine",terms["lines"][held][0])
                assert not native("update",cart,None,lid)["errors"]
            return dict(initial=initial,terms=terms,ticket=ticket,expected=observe(cart),tries=[])
        left,right=map(issue,pair)
        cart,ticket=pair[1],right["ticket"]
        def check(**kwargs):
            return review39(ticket,buyer,cart,**kwargs)
        def baseline():
            left["tries"].append(try39(pair[0],left["ticket"],buyer))
        if case=="other_release":
            move(held)
        if case.startswith("during_"):
            right["first"]=check()
            # Both native orders are uncommitted. The independent writer must
            # finish before either transaction reaches its final receipt fence.
            arrived,proceed=Barrier(3),Event()
            def pause(child,source,line):
                raw=complete_request(child)
                removed=query(delete_q,id=source,line=graphene.Node.to_global_id("CheckoutLine",line))["checkoutLinesDelete"]
                arrived.wait(180)
                assert proceed.wait(180)
                return raw,removed
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs=[pool.submit(worker39,try39,c,t["ticket"],buyer,pause)
                      for c,t in zip(pair,(left,right))]
                try:
                    arrived.wait(180)
                    move(selected)
                    if case=="during_release":
                        move(selected)
                finally:
                    proceed.set()
                for t,j in zip((left,right),jobs):
                    t["tries"].append(j.result())
                    assert t["tries"][0]["result"]=="stale"
        elif case not in ("stable","other_release"):
            move(selected)
            if case!="blocked":
                move(selected)
        if not case.startswith("during_") and (index%2==0):
            baseline()
        review=right["review"]=check()
        if review["state"]=="current":
            right["tries"].append(try39(cart,ticket,buyer))
        elif review["state"]=="offer":
            offer=review["terms"]
            if case=="churn":
                move(selected)
                move(selected)
            if case=="renew":
                right["invalid"]=[
                    review39(ticket,"different-owner",cart,offer=offer,confirmed=True),
                    review39(ticket,buyer,pair[0],offer=offer,confirmed=True),
                    check(offer=dict(offer,amount=1),confirmed=True),
                    check(offer=offer)]
            accepted=right["confirmed"]=case!="decline"
            if case=="double":
                gate=Barrier(2)
                def simultaneous():
                    gate.wait(90)
                    return check(offer=offer,confirmed=True)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    jobs=[pool.submit(worker39,simultaneous) for _ in range(2)]
                    answers=right["answers"]=[j.result() for j in jobs]
                result,=[a for a in answers if a["state"]=="renewed"]
            else:
                result=check(offer=offer,confirmed=accepted)
            right["decision"]=result
            if result["state"]=="renewed":
                fresh=result["ticket"]
                right["consent_replay"]=check(offer=offer,confirmed=True)
                right["limit"]=review39(fresh,buyer,cart)
                if case=="reblocked":
                    move(selected)
                right["tries"].append(try39(cart,fresh,buyer))
                if right["tries"][-1]["result"]=="committed":
                    right["duplicate"]=try39(cart,fresh,buyer)
        if not case.startswith("during_") and index%2:
            baseline()
        for c,t in zip(pair,(left,right)):
            t["after"]=observe(c)
        final={k:g.read() for k,g in guards.items()}
        for k,g in guards.items():
            if not g.read()[1]:
                move(k)
        for c,t in zip(pair,(left,right)):
            t["reapproved"]=observe(c)
        emit(case=case,selected=selected,control=left,candidate=right,changes=events,final=final)
    keys=[g.key for g in guards.values()]
    with connections["default"].cursor() as cur:
        cur.execute("""SELECT n,listing,seq,action,cart::text,xid FROM veritas13_events
                       WHERE listing=ANY(%s) ORDER BY n""",[keys])
        events=cur.fetchall()
        cur.execute("""SELECT listing,cart::text,seq FROM veritas12_receipts
                       WHERE listing=ANY(%s)""",[keys])
        receipts=cur.fetchall()
        cur.execute("""SELECT o.id::text,o.checkout_token,l.variant_id,l.quantity,
                        l.unit_price_net_amount,l.unit_price_gross_amount,l.total_price_net_amount,
                        l.total_price_gross_amount,l.unit_discount_amount
                        FROM order_order o JOIN order_orderline l ON l.order_id=o.id
                        WHERE l.variant_id=ANY(%s)""",[list(codes)])
        orders=[[pk,c,codes[v],qty,*map(str,amounts)] for pk,c,v,qty,*amounts in cur.fetchall() if pk not in prior_orders]
        cur.execute("""SELECT t.id::text,t.terms::text,t.status,t.order_id,t.buyer=%s,
                       r.original::text,t.expires=old.expires
                       FROM veritas15_consent t LEFT JOIN veritas39_replacements r ON t.id=r.fresh
                       LEFT JOIN veritas15_consent old ON old.id=r.original
                       WHERE t.terms->>'cart'=ANY(%s)""",[buyer,[c for pair in carts for c in pair]])
        tickets=[[k,json.loads(terms),*rest] for k,terms,*rest in cur.fetchall()]
    emit(events=events,orders=orders,receipts=receipts,tickets=tickets,
         authority={k:services[k][0].call("inspect") for k in guards})


with ExitStack() as stack:
    for k in guards:
        folder=root11/k
        folder.mkdir()
        services[k]=(Service(folder,"authority"),Service(folder,"commerce"))
        for service in services[k]:
            stack.callback(service.stop)
    run39()
tmp11.cleanup()
emit(complete=True)
