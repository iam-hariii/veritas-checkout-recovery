"""Reconcile an uncertain split result without resubmitting a purchase."""
import json
from uuid import UUID
from django.db import connections, transaction
from graphql_relay import from_global_id
from phase15 import require


def outcome(ticket, actor, cart):
    require(all(isinstance(x,str) and x.strip() and "\x00" not in x
                for x in (ticket,actor,cart)), "unknown")
    try:
        valid = str(UUID(ticket)) == ticket
    except ValueError:
        valid = False
    require(valid, "unknown")
    with transaction.atomic(), connections["default"].cursor() as cur:
        cur.execute("""SELECT terms::text,status,order_id,expires>clock_timestamp()
                       FROM veritas15_consent WHERE id=%s AND buyer=%s AND terms->>'cart'=%s
                       FOR UPDATE""",[ticket,actor,cart])
        record=cur.fetchone()
        require(record, "unknown")
        raw,state,oid,live=record
        if state!="used":
            require(not oid,"review")
            return {"state":state if live else "expired"}
        terms=json.loads(raw)
        kind,pk=from_global_id(oid)
        require(kind=="Order" and pk and len(terms["versions"])==1,"review")
        cur.execute("""SELECT o.checkout_token,r.listing,r.seq FROM order_order o
                       JOIN veritas12_receipts r ON r.cart::text=o.checkout_token
                       WHERE o.id=%s""",[pk])
        rows=cur.fetchall()
        require(len(rows)==1 and {rows[0][1]:rows[0][2]}==terms["versions"],"review")
        return dict(state="used",order=oid,child=rows[0][0])
