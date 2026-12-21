from django.db import connections, transaction

assert field == "is_available_for_purchase"
writer = connections["default"].copy()
with writer.cursor() as cur:
    cur.execute("CREATE TABLE IF NOT EXISTS veritas_head (id bigint PRIMARY KEY, history jsonb NOT NULL)")


class Store:
    def __init__(self, event):
        self.event = event
        self.pending = [event["race"], event.get("again", ())]
        self.advance(event["append"])

    def advance(self, changes):
        if changes:
            with writer.cursor() as cur:
                cur.execute("UPDATE veritas_head SET history=history || %s::jsonb WHERE id=%s",
                            [json.dumps(changes), row.pk])
                assert cur.rowcount == 1

    def finish(self):
        for changes in self.pending:
            self.advance(changes)

    def visible(self):
        return Listing.objects.get(pk=row.pk).is_available_for_purchase

    def read(self, n):
        if self.event["fault"] == ("retry_offline" if n else "offline"):
            return None
        with connections["default"].cursor() as cur:
            cur.execute("SELECT history::text FROM veritas_head WHERE id=%s", [row.pk])
            return list(map(tuple, json.loads(cur.fetchone()[0])))

    def commit(self, version, n):
        self.advance(self.pending[n])
        self.pending[n] = ()
        fault = self.event["fault"]
        if fault == "disconnect":
            return "unavailable"
        with transaction.atomic():
            with connections["default"].cursor() as cur:
                cur.execute("SELECT jsonb_array_length(history) FROM veritas_head WHERE id=%s FOR UPDATE",
                            [row.pk])
                if cur.fetchone()[0] != version:
                    return "stale"
            changed = Listing.objects.filter(pk=row.pk, is_available_for_purchase=False).update(
                is_available_for_purchase=True)
            if changed != 1:
                raise RuntimeError("unexpected listing state")
            if fault == "rollback":
                transaction.set_rollback(True)
                return "uncommitted"
        return "ack_lost" if fault == "lost_ack" else "restored"


for name, schedule in schedules().items():
    for budget in (0, 1):
        set_flag(False)
        before = inspect_state(False)
        with writer.cursor() as cur:
            cur.execute("INSERT INTO veritas_head VALUES (%s,%s::jsonb) ON CONFLICT(id) DO UPDATE SET history=excluded.history",
                        [row.pk, json.dumps([A, B])])
        trace = []
        for event in schedule:
            store = Store(event)
            outcome6 = recover(store, "veritas", budget)
            after = inspect_state(store.visible())
            with writer.cursor() as cur:
                cur.execute("SELECT history::text FROM veritas_head WHERE id=%s", [row.pk])
                history = json.loads(cur.fetchone()[0])
            trace.append(dict(**outcome6, history=history, after=after))
        print("VERITAS "+json.dumps(dict(case=name,budget=budget,before=before,trace=trace)),flush=True)
writer.close()
print('VERITAS {"complete":true}',flush=True)
