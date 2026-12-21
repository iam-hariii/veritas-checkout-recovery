"""Disposable, single-channel adapter. Invoked by saleor11.py in Django shell."""
from contextlib import ExitStack
from time import monotonic_ns as clock
from graphql_relay import from_global_id
from django.db import transaction
from saleor.checkout.models import Checkout, CheckoutLine
from saleor.order.models import Order
from saleor.product.models import ProductType
from phase10 import Service, recover
from policy import A,B
from decimal import Decimal

assert field == "is_available_for_purchase"
variant_ids = {target:row.variant_id, sibling:valid[1][0].variant_id}
def emit(**data):
    print("VERITAS "+json.dumps(data),flush=True)


# Synthetic, free and non-shipping to exercise completion without payment services.
ProductType.objects.filter(pk=row.variant.product.product_type_id).update(is_shipping_required=False)
Listing.objects.filter(pk__in=[row.pk,valid[1][0].pk]).update(price_amount=Decimal("0"))
type(row.variant).objects.filter(pk__in=variant_ids.values()).update(track_inventory=False)
cart_fields = "checkout{id lines{id quantity variant{id}}} errors{code field}"
create_q = """mutation($v:ID!, $c:String!){
 checkoutCreate(input:{channel:$c,email:"fixture@example.invalid",
 billingAddress:{firstName:"Casey",lastName:"Tester",streetAddress1:"10 Main Street",
 city:"Austin",countryArea:"TX",postalCode:"78701",country:US},
 lines:[{variantId:$v,quantity:1}]}){""" + cart_fields + "}}"
add_q = """mutation($id:ID!, $v:ID!){
 checkoutLinesAdd(id:$id,lines:[{variantId:$v,quantity:1}]){""" + cart_fields + "}}"
update_q = """mutation($id:ID!, $line:ID!){
 checkoutLinesUpdate(id:$id,lines:[{lineId:$line,quantity:2}]){""" + cart_fields + "}}"
complete_q = """mutation($id:ID!){
 checkoutComplete(id:$id){order{id total{gross{amount}} lines{quantity variant{id}}}
 confirmationNeeded errors{code field}}}"""


def native(op, cid, vid, line):
    if op == "create":
        return query(create_q, v=vid, c=slug)["checkoutCreate"]
    if op == "add":
        return query(add_q, id=cid, v=vid)["checkoutLinesAdd"]
    if op == "update":
        return query(update_q, id=cid, line=line)["checkoutLinesUpdate"]
    if op == "complete":
        return query(complete_q, id=cid)["checkoutComplete"]
    raise ValueError(op)


def token(cid):
    kind, value = from_global_id(cid)
    assert kind == "Checkout"
    return value


def state(cid):
    lines = []
    if cid:
        lines = sorted([int(v),q] for v,q in CheckoutLine.objects.filter(
            checkout_id=token(cid)).values_list("variant_id","quantity"))
    return dict(orders=Order.objects.count(), carts=Checkout.objects.count(), lines=lines)


def execute(op, cid=None, vid=None, line=None, *, guarded=True, fault=None):
    """Only these fixed single-mutation documents are exposed through this experiment."""
    start = clock()
    gate_ns = 0
    reply = None
    version = None
    accepted_now = None
    decision = "native"
    with transaction.atomic():
        if guarded:
            ids = set()
            if cid:
                cart_row = Checkout.objects.select_for_update().get(pk=token(cid),channel_id=row.channel_id)
                ids.update(CheckoutLine.objects.select_for_update().filter(
                    checkout=cart_row).values_list("variant_id",flat=True))
            if op in ("create","add"):
                ids.add(variant_ids[vid])
            if not ids or not ids.issubset(set(variant_ids.values())):
                raise ValueError("Unmapped fixture")
            protected = row.variant_id in ids
            decision = "sibling"
            if protected:
                t = clock()
                version = shop.call("read")
                snap = source.call("snapshot")
                gate_ns += clock()-t
                if not version or not snap or snap != (version,"restore",version):
                    decision = "unavailable" if not snap or not version else "closed"
                else:
                    decision = "pending"
        if decision not in ("closed","unavailable"):
            reply = native(op,cid,vid,line)
            if reply["errors"]:
                decision = "saleor_error"
                transaction.set_rollback(True)
            elif decision == "pending":
                if fault == "block":
                    restrict()
                if fault == "offline":
                    source.stop()
                t = clock()
                accepted_now = source.call("checkout",version)
                gate_ns += clock()-t
                if accepted_now is True:
                    decision = "allowed"
                else:
                    decision = "unavailable" if accepted_now is None else "revoked"
                    transaction.set_rollback(True)
    # The native payload is internal evidence only. Never send rolled-back data to a client.
    return dict(decision=decision, raw=reply, elapsed_ns=clock()-start, gate_ns=gate_ns,
                prepared=version, admission=accepted_now)


def restrict():
    version,_,_ = source.call("snapshot")
    assert version % 2 == 0
    assert source.call("append",(version+1,"docs",version//2+1,"block")) == "recorded"


def release():
    version,_,_ = source.call("snapshot")
    assert version % 2
    assert source.call("append",(version+1,"docs",(version+1)//2,"release")) == "recorded"
    assert recover(source,shop,1) == ["restored"]


def probe(stage,op,expected,cid=None,vid=None,line=None,**kw):
    before = state(cid)
    result = execute(op,cid,vid,line,**kw)
    after = state(cid)
    emit(stage=stage,op=op,cid=cid,vid=vid,line=line,before=before,after=after,**result)
    assert result["decision"] == expected, (stage,op,expected,result)
    if expected not in ("allowed","sibling"):
        assert before == after
    return result["raw"]


def suite(stage,expected, fault=None):
    probe(stage,"create",expected,vid=target,fault=fault)
    probe(stage,"add",expected,side_id,vid=target,fault=fault)
    probe(stage,"update",expected,old_id,line=old_line,fault=fault)
    probe(stage,"complete",expected,old_id,fault=fault)
    probe(stage,"create","sibling",vid=sibling)


def run_suite():
    global old_id,old_line,side_id
    emit(scope="single channel",variants=variant_ids)
    assert source.call("append",A,B) == "recorded"
    assert recover(source,shop,1) == ["restored"]
    first = probe("seed","create","allowed",vid=target)["checkout"]
    old_id,old_line = first["id"],first["lines"][0]["id"]
    side_id = probe("seed","create","sibling",vid=sibling)["checkout"]["id"]
    # Check Saleor's own listing guard separately with the authority still eligible.
    with transaction.atomic():
        Listing.objects.filter(pk=row.pk).update(is_available_for_purchase=False)
        for op,cid,vid,line in [("create",None,target,None),("add",side_id,target,None),
                                ("update",old_id,None,old_line),("complete",old_id,None,None)]:
            with transaction.atomic():
                response = native(op,cid,vid,line)
                transaction.set_rollback(True)
            emit(control="native_hidden",op=op,raw=response)
        transaction.set_rollback(True)
    # All timing pairs use the same carts, isolated by rollback after each measurement.
    for pair in range(6):
        for op,cid,vid,line in [("create",None,target,None),("add",side_id,target,None),
                                ("update",old_id,None,old_line),("complete",old_id,None,None)]:
            for guarded in (bool(pair%2),not bool(pair%2)):
                with transaction.atomic():
                    result = execute(op,cid,vid,line,guarded=guarded)
                    assert result["decision"] == ("allowed" if guarded else "native"), (op,result)
                    transaction.set_rollback(True)
                emit(pair=pair,op=op,guarded=guarded,**result)

    restrict()
    suite("blocked","closed")
    # No extra target input on this mutation. Existing cart membership must still gate it.
    probe("blocked","add","closed",old_id,vid=sibling)
    assert recover(source,shop,1) == ["block"]
    release()
    source.stop()
    suite("offline","unavailable")
    source.start()
    for op,cid,vid,line in [("create",None,target,None),("add",side_id,target,None),
                            ("update",old_id,None,old_line),("complete",old_id,None,None)]:
        probe("during_write",op,"revoked",cid,vid,line,fault="block")
        assert source.call("snapshot")[1] == "block"
        release()
    probe("lost_during_write","complete","unavailable",old_id,fault="offline")
    source.start()
    probe("recovered","create","allowed",vid=target)
    probe("recovered","add","allowed",side_id,vid=target)
    probe("recovered","update","allowed",old_id,line=old_line)
    restrict()
    probe("mixed_block","complete","closed",side_id)
    probe("mixed_block","complete","closed",old_id)
    release()
    probe("recovered","complete","allowed",old_id)
    probe("mixed_recovered","complete","allowed",side_id)
    emit(final=source.call("inspect"))
    rescue_cart()


def rescue_cart():
    # Only the exact target line may be removed. The other lines must survive unchanged.
    seed = execute("create",vid=sibling)
    cid = seed["raw"]["checkout"]["id"]
    addition = execute("add",cid,vid=target)
    assert seed["decision"] == "sibling" and addition["decision"] == "allowed"
    protected_line, = [x["id"] for x in addition["raw"]["checkout"]["lines"]
                       if x["variant"]["id"] == target]
    restrict()
    blocked_state = source.call("inspect")
    before = state(cid)
    denial = execute("complete",cid)
    unchanged = state(cid)
    assert denial["decision"] == "closed" and unchanged == before
    with transaction.atomic():
        cart_row = Checkout.objects.select_for_update().get(pk=token(cid),channel_id=row.channel_id)
        locked = list(CheckoutLine.objects.select_for_update().filter(checkout=cart_row))
        keep = {x.pk:(x.variant_id,x.quantity) for x in locked if x.variant_id != row.variant_id}
        removed, = [x for x in locked if x.variant_id == row.variant_id]
        if not keep or protected_line != graphene.Node.to_global_id("CheckoutLine",removed.pk):
            raise ValueError("Unexpected removal")
        deletion = query("mutation($id:ID!, $line:ID!){checkoutLinesDelete(id:$id,linesIds:[$line]){"
                         + cart_fields + "}}",id=cid,line=protected_line)["checkoutLinesDelete"]
        remaining = {x.pk:(x.variant_id,x.quantity) for x in CheckoutLine.objects.filter(checkout=cart_row)}
        if deletion["errors"] or remaining != keep:
            raise ValueError(("Unexpected lines after removal",deletion))
    reduced = state(cid)
    sale = execute("complete",cid)
    assert sale["decision"] == "sibling" and source.call("inspect") == blocked_state
    emit(rescue=True,cid=cid,addition=addition,denial=denial,removed=protected_line,
         deletion=deletion,sale=sale,before=before,unchanged=unchanged,reduced=reduced,
         after=state(cid),source_before=blocked_state,source_after=source.call("inspect"))


with ExitStack() as stack:
    source = Service(root11,"authority")
    stack.callback(source.stop)
    shop = Service(root11,"commerce")
    stack.callback(shop.stop)
    run_suite()
tmp11.cleanup()
emit(complete=True)
