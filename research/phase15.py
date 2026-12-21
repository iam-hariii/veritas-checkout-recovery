"""Single-use approvals for the zero-total Saleor integration fixture."""
import json
from uuid import uuid4
from django.db import connections


class Refused(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def install():
    with connections["default"].cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS veritas15_consent(
            id uuid PRIMARY KEY, buyer text NOT NULL, terms jsonb NOT NULL,
            expires timestamptz NOT NULL, status text NOT NULL,
            order_id text UNIQUE)""")


def approve(buyer, terms, *, confirmed, seconds=900):
    if confirmed is not True:
        return None
    require(terms["amount"] == 0 and terms["selected"] in terms["lines"], "invalid_terms")
    key = str(uuid4())
    with connections["default"].cursor() as cur:
        cur.execute("""INSERT INTO veritas15_consent VALUES(%s,%s,%s::jsonb,
            clock_timestamp()+%s*interval '1 second','ready',NULL)""",
                    [key,buyer,json.dumps(terms),seconds])
    return key


def withdraw(key):
    with connections["default"].cursor() as cur:
        cur.execute("UPDATE veritas15_consent SET status='withdrawn' WHERE id=%s AND status='ready'",[key])
        return cur.rowcount==1


def claim(key, buyer, cart):
    require(key is not None, "missing")
    db = connections["default"]
    require(db.in_atomic_block, "transaction_required")
    with db.cursor() as cur:
        cur.execute("""SELECT buyer,terms::text,status,expires>clock_timestamp()
                       FROM veritas15_consent WHERE id=%s FOR UPDATE""",[key])
        record = cur.fetchone()
        require(record and record[0]==buyer,"wrong_customer")
        terms = json.loads(record[1])
        require(terms["cart"]==cart,"wrong_cart")
        require(record[2]=="ready",record[2])
        require(record[3],"expired")
        return terms


def consume(key, order_id):
    db = connections["default"]
    require(db.in_atomic_block, "transaction_required")
    with db.cursor() as cur:
        cur.execute("""UPDATE veritas15_consent SET status='used',order_id=%s
                       WHERE id=%s AND status='ready' AND expires>clock_timestamp()""",
                    [order_id,key])
        require(cur.rowcount==1,"expired")

