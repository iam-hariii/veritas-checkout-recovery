"""Two protected variants. Synthetic buyer, free merchandise and no payment."""
from phase15 import install, approve, withdraw, claim, consume, require, Refused

buyer = "fixture-owner"
db = connections["default"]
full_delete_q = "mutation($id:ID!,$line:ID!){checkoutLinesDelete(id:$id,linesIds:[$line]){" + cart_fields + "}}"
full_split_q = create_q.replace("$v:ID!", "$v:ID!, $qty:Int!").replace("quantity:1","quantity:$qty")
# Keep validation errors and the new checkout ID. The transaction verifies
# quantities and deferred lines from locked database rows after each mutation.
split_q = full_split_q.replace(cart_fields, "checkout{id} errors{code field}")
delete_q = full_delete_q.replace(cart_fields, "errors{code field}")
complete_q = complete_q.replace("gross{amount}", "gross{amount currency}")


def items(cid, lock=False):
    data = CheckoutLine.objects.filter(checkout_id=token(cid)).order_by("pk")
    if lock:
        data = data.select_for_update()
    result = {}
    for pk,v,q in data.values_list("pk","variant_id","quantity"):
        require(v in codes and codes[v] not in result,"unknown_line")
        result[codes[v]] = [str(pk),q]
    return result


def permission(cid,k,confirmed=True,seconds=900):
    snapshot = read_set([guards[k].key])
    require(snapshot,"closed")
    terms = dict(cart=cid,channel=slug,lines=items(cid),selected=k,amount=0,
                 currency=row.channel.currency_code,versions=snapshot)
    ticket = approve(buyer,terms,confirmed=confirmed,seconds=seconds)
    emit(offer=terms,confirmed=confirmed,ticket=ticket)
    return ticket


def status(cid,ticket):
    with db.cursor() as cur:
        cur.execute("SELECT status,order_id FROM veritas15_consent WHERE id=%s",[ticket])
        consent = cur.fetchone()
        cur.execute("SELECT count(*) FROM veritas12_receipts WHERE listing=ANY(%s)",
                    [[g.key for g in guards.values()]])
        receipts = cur.fetchone()[0]
    return dict(items=items(cid),orders=Order.objects.count(),carts=Checkout.objects.count(),
                exists=Checkout.objects.filter(pk=token(cid)).exists(),consent=consent,receipts=receipts)


def block_elsewhere(k):
    try:
        configure()
        return change(k)
    finally:
        connections.close_all()


def purchase(cid,ticket,actor,fault,evidence,*,finish_pair=None):
    with transaction.atomic(durable=True):
        terms = claim(ticket,actor,cid)
        require(terms["channel"]==slug,"wrong_channel")
        locked = Checkout.objects.select_for_update()
        if getattr(local13,"compact_reads",False):
            locked = locked.only("pk")
        locked.get(pk=token(cid),channel_id=row.channel_id)
        original = items(cid,True)
        require(original==terms["lines"],"cart_changed")
        selected = terms["selected"]
        key = guards[selected].key
        require(read_set([key])==terms["versions"],"approval_changed")
        line_id,qty = original[selected]
        remainder = {k:x for k,x in original.items() if k!=selected}
        checkout = cid
        if remainder:
            child = query(split_q,v=variants[selected],qty=qty,c=slug)["checkoutCreate"]
            require(not child["errors"],"split_failed")
            checkout = child["checkout"]["id"]
            child_lines = items(checkout)
            require(checkout!=cid and list(child_lines)==[selected] and
                    child_lines[selected][1]==qty,"split_mismatch")
        evidence["checkout"] = checkout
        joined = finish_pair is not None and bool(remainder)
        if joined:
            raw, removed = finish_pair(checkout,cid,line_id)
            evidence["remove_errors"] = removed["errors"]
        else:
            raw = complete_request(checkout)
        evidence["native"] = raw
        require(not raw["errors"] and not raw["confirmationNeeded"] and raw["order"],"completion_failed")
        order = raw["order"]
        require(order["total"]["gross"]==dict(amount=terms["amount"],currency=terms["currency"]),
                "total_changed")
        require(order["lines"]==[dict(quantity=qty,variant=dict(id=variants[selected]))],"order_changed")
        if remainder:
            if not joined:
                removed = query(delete_q,id=cid,line=graphene.Node.to_global_id("CheckoutLine",line_id))["checkoutLinesDelete"]
            require(not removed["errors"],"remainder_changed")
            retained = items(cid,True)
            require(retained==remainder,"remainder_changed")
            evidence["retained"] = retained if getattr(local13,"compact_reads",False) else items(cid)
        if fault=="after_removal":
            raise Refused("interrupted")
        if fault=="block":
            with ThreadPoolExecutor(max_workers=1) as pool:
                evidence["writer"] = pool.submit(block_elsewhere,selected).result(timeout=90)
        require(admit_cart([key],terms["versions"],token(checkout)),"stale")
        consume(ticket,order["id"])
        if fault=="disconnect":
            connections["default"].close()
            raise Refused("disconnected")
        if fault=="after_consumption":
            raise Refused("interrupted")
    return "committed"


def test(label,cid,ticket,expected,actor=buyer,fault=None):
    pre = status(cid,ticket)
    evidence = {}
    start = clock()
    try:
        result = purchase(cid,ticket,actor,fault,evidence)
    except Refused as error:
        result = str(error)
    elapsed = clock()-start
    post = status(cid,ticket)
    checked = evidence.get("checkout",cid)
    orders = list(map(str,Order.objects.filter(checkout_token=token(checked)).values_list("pk",flat=True)))
    emit(case=label,cart=cid,ticket=ticket,actor=actor,pre=pre,post=post,result=result,
         detail=evidence,orders=orders,elapsed=elapsed,gates={k:g.read() for k,g in guards.items()})
    assert result==expected,(label,result,expected)
    if result=="committed":
        assert len(orders)==1 and post["orders"]==pre["orders"]+1
    else:
        assert pre==post
        if checked!=cid:
            assert not orders and not Checkout.objects.filter(pk=token(checked)).exists()


def increase(cid,k):
    line = graphene.Node.to_global_id("CheckoutLine",items(cid)[k][0])
    assert not native("update",cid,None,line)["errors"]
    assert items(cid)[k][1]==2


def run15():
    for g in guards.values():
        g.install()
    install_observer()
    install()
    for k in guards:
        change(k)
        change(k)
    emit(scope=scope13,variants=variants)
    for held,now in (("A","B"),("B","A")):
        print("Testing hold",held,file=sys.stderr,flush=True)
        cart = seed(held+now)
        extra = seed(now+held)
        increase(cart,held)
        increase(cart,now)
        change(held)
        assert read_set([guards[k].key for k in guards]) is None
        emit(full_cart_denied=cart,items=items(cart),held=held)
        test("opt_out",cart,permission(cart,now,False),"missing")
        ticket = permission(cart,now)
        test("wrong_buyer",cart,ticket,"wrong_customer",actor="other")
        test("wrong_cart",extra,ticket,"wrong_cart")
        assert withdraw(ticket)
        test("withdrawn",cart,ticket,"withdrawn")
        test("expired",cart,permission(cart,now,seconds=-1),"expired")
        changed = permission(extra,now)
        increase(extra,now)
        test("quantity_change",extra,changed,"cart_changed")
        for fault in ("after_removal","after_consumption"):
            test(fault,cart,permission(cart,now),"interrupted",fault=fault)
        old = permission(cart,now)
        test("block_during_split",cart,old,"stale",fault="block")
        assert not read_set([guards[now].key])
        change(now)
        test("changed_revision",cart,old,"approval_changed")
        ok = permission(cart,now)
        test("partial",cart,ok,"committed")
        test("replay",cart,ok,"used")
        assert not read_set([guards[held].key])
        test("held_no_consent",cart,None,"missing")
        change(held)
        test("release_without_consent",cart,None,"missing")
        test("later",cart,permission(cart,held),"committed")
    keys = [g.key for g in guards.values()]
    with db.cursor() as cur:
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
    run15()
tmp11.cleanup()
emit(complete=True)
