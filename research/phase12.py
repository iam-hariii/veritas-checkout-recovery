"""One protected Saleor variant/channel. All authority updates must enter via enqueue."""
from django.db import connections, transaction


class Fence:
    def __init__(self, listing_id):
        self.key = listing_id

    def install(self):
        with connections["default"].cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS veritas12 (
                    listing text PRIMARY KEY, head bigint NOT NULL DEFAULT 0,
                    enabled boolean NOT NULL DEFAULT false,
                    quarantine boolean NOT NULL DEFAULT false);
                CREATE TABLE IF NOT EXISTS veritas12_log (
                    listing text, seq bigint, reason text, revision bigint, op text,
                    PRIMARY KEY(listing,seq));
                CREATE TABLE IF NOT EXISTS veritas12_receipts (
                    listing text, cart uuid, seq bigint, PRIMARY KEY(listing,cart));
            """)
            cur.execute("INSERT INTO veritas12(listing) VALUES(%s)", [self.key])

    def read(self, lock=False):
        db = connections["default"]
        if lock and not db.in_atomic_block:
            raise RuntimeError("The checkout transaction must own the lock")
        with db.cursor() as cur:
            cur.execute("SELECT head,enabled,quarantine FROM veritas12 WHERE listing=%s"
                        + (" FOR SHARE" if lock else ""), [self.key])
            return cur.fetchone() or (0,False,True)

    def enqueue(self, event):
        # Acknowledge only after both the local denial and event are durable.
        seq, reason, rev, op = event
        with transaction.atomic(durable=True), connections["default"].cursor() as cur:
            cur.execute("SELECT head,quarantine FROM veritas12 WHERE listing=%s FOR UPDATE",
                        [self.key])
            head, quarantine = cur.fetchone()
            if quarantine:
                return "review"
            if seq <= head:
                cur.execute("SELECT reason,revision,op FROM veritas12_log WHERE listing=%s AND seq=%s",
                            [self.key,seq])
                if cur.fetchone() == (reason,rev,op):
                    return "duplicate"
            if seq != head+1 or op not in ("block","release"):
                cur.execute("UPDATE veritas12 SET enabled=false,quarantine=true WHERE listing=%s",
                            [self.key])
                return "review"
            cur.execute("INSERT INTO veritas12_log VALUES(%s,%s,%s,%s,%s)", [self.key,*event])
            cur.execute("UPDATE veritas12 SET enabled=false,head=%s WHERE listing=%s",
                        [seq,self.key])
            return "queued"

    def reconcile(self, source, shop, recover, before_publish=None):
        # Replay the immutable prefix. The Phase 10 authority deduplicates each event.
        head, _, quarantine = self.read()
        if quarantine or not head:
            return "review"
        with connections["default"].cursor() as cur:
            cur.execute("SELECT seq,reason,revision,op FROM veritas12_log "
                        "WHERE listing=%s AND seq<=%s ORDER BY seq", [self.key,head])
            events = cur.fetchall()
        if len(events) != head:
            return "review"
        status = source.call("append", *events)
        if status != "recorded":
            return status or "unavailable"
        result = recover(source,shop,1)[-1]
        if result not in ("already_open","restored"):
            return result
        if source.call("snapshot") != (head,"restore",head) or shop.call("read") != head:
            return "unconfirmed"
        if before_publish:
            before_publish()
        with transaction.atomic(durable=True), connections["default"].cursor() as cur:
            cur.execute("UPDATE veritas12 SET enabled=true WHERE listing=%s AND head=%s "
                        "AND NOT quarantine AND NOT enabled", [self.key,head])
            if cur.rowcount:
                return "opened"
            return "unchanged" if self.read() == (head,True,False) else "stale"

    def admit(self, version, cart=None):
        # Called inside the same PostgreSQL transaction as the Saleor mutation.
        if self.read(lock=True) != (version,True,False):
            return False
        if cart is not None:
            with connections["default"].cursor() as cur:
                cur.execute("INSERT INTO veritas12_receipts VALUES(%s,%s,%s)",
                            [self.key,cart,version])
        return True

