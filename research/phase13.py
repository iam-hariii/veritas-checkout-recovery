"""The caller owns the outer transaction containing checkoutComplete."""
from django.db import connections


def read_set(keys, *, lock=False):
    db = connections["default"]
    if lock and not db.in_atomic_block:
        raise RuntimeError("Checkout must own the transaction")
    requested = sorted(set(keys))
    if not requested:
        raise ValueError("An empty cart has no approval")
    # Sort immutable keys inside PostgreSQL before acquiring any row locks.
    with db.cursor() as cur:
        cur.execute('SELECT listing,head,enabled,quarantine FROM veritas12 '
                    'WHERE listing=ANY(%s) ORDER BY listing COLLATE "C"'
                    + (' FOR SHARE' if lock else ''), [requested])
        rows = cur.fetchall()
    if [r[0] for r in rows] != requested:
        return None
    if any(not enabled or bad or seq <= 0 for _,seq,enabled,bad in rows):
        return None
    return {k:seq for k,seq,_,_ in rows}


def admit_cart(keys, expected, cart):
    # Even one newly released listing requires a fresh attempt at its new revision.
    current = read_set(keys, lock=True)
    if not current or current != expected:
        return False
    with connections["default"].cursor() as cur:
        cur.executemany("INSERT INTO veritas12_receipts(listing,cart,seq) VALUES(%s,%s,%s)",
                        [(key,cart,version) for key,version in current.items()])
    return True


def install_observer():
    # Test only. Sequence values order conflicting actions under the same row lock.
    # They do not give a global commit order for unrelated transactions.
    with connections["default"].cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS veritas13_events (
              n bigserial PRIMARY KEY, listing text, seq bigint, action text,
              cart uuid, xid bigint NOT NULL DEFAULT txid_current());
            CREATE OR REPLACE FUNCTION veritas13_record() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF TG_TABLE_NAME='veritas12' THEN
                INSERT INTO veritas13_events(listing,seq,action) VALUES
                    (NEW.listing,NEW.head,CASE WHEN NEW.enabled THEN 'open' ELSE 'close' END);
              ELSE
                INSERT INTO veritas13_events(listing,seq,action,cart)
                    VALUES(NEW.listing,NEW.seq,'receipt',NEW.cart);
              END IF;
              RETURN NEW;
            END $$;
            CREATE OR REPLACE TRIGGER veritas13_state AFTER UPDATE ON veritas12
              FOR EACH ROW EXECUTE FUNCTION veritas13_record();
            CREATE OR REPLACE TRIGGER veritas13_order AFTER INSERT ON veritas12_receipts
              FOR EACH ROW EXECUTE FUNCTION veritas13_record();
        """)

