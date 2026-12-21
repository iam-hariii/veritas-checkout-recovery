"""Single-shop zero-total offer renewal. Never carries consent to a new revision."""
from copy import deepcopy
import json

CASES = ("stable","other_release","renew","blocked","during_release","during_hold",
         "decline","churn","reblocked","expired","withdrawn","cart_edit","double")


def replacement(terms, current):
    """Build a new offer, never a purchase. Only the revision may change."""
    if not current or not isinstance(current,dict):
        return None
    old = terms["versions"]
    if len(old)!=1 or current.keys()!=old.keys():
        return None
    key, = old
    if any(type(v) is not int or v<=0 for v in (current[key],old[key])):
        return None
    if current[key]<=old[key]:
        return None
    return dict(deepcopy(terms),versions=dict(current))


def install():
    from django.db import connections
    with connections["default"].cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS veritas39_replacements(
            original uuid PRIMARY KEY REFERENCES veritas15_consent(id),
            fresh uuid UNIQUE NOT NULL REFERENCES veritas15_consent(id))""")


def matches(offer,proposed):
    """Keep booleans, numbers, nulls and strings distinct on the wire."""
    try:
        return json.dumps(offer,sort_keys=True,allow_nan=False)==json.dumps(proposed,sort_keys=True,allow_nan=False)
    except (ValueError,TypeError):
        return False


def review(ticket,actor,cart,inspect,*,offer=None,confirmed=None):
    """Inspect server-side terms again after the buyer sees the new offer.

    inspect locks the stored cart and exact listing in the purchase lock order.
    No locks are held while awaiting a decision. No network requests or orders.
    """
    from django.db import transaction,connections
    from phase15 import claim,withdraw,approve,require
    with transaction.atomic(durable=True), connections["default"].cursor() as cur:
        terms = claim(ticket,actor,cart)
        cur.execute("SELECT 1 FROM veritas39_replacements WHERE fresh=%s",[ticket])
        require(not cur.fetchone(),"renewal_limit")
        current = inspect(terms)
        if current==terms["versions"] and offer is None:
            return dict(state="current")
        proposed = replacement(terms,current)
        if proposed is None:
            return dict(state="unavailable")
        if offer is None:
            return dict(state="offer",terms=proposed)
        require(matches(offer,proposed),"offer_changed")
        require(confirmed is True or confirmed is False,"confirmation_required")
        require(withdraw(ticket),"invalidated")
        if not confirmed:
            return dict(state="declined")
        fresh = approve(actor,proposed,confirmed=True)
        # Expiry is a hard limit even if the buyer waited on a row lock.
        cur.execute("""UPDATE veritas15_consent n SET expires=o.expires
                       FROM veritas15_consent o WHERE n.id=%s AND o.id=%s
                       AND o.expires>clock_timestamp()""",[fresh,ticket])
        require(cur.rowcount==1,"expired")
        cur.execute("INSERT INTO veritas39_replacements VALUES(%s,%s)",[ticket,fresh])
        return dict(state="renewed",ticket=fresh)
