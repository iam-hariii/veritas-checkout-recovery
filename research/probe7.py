"""Appended to the Phase 6 fixture and Store class by saleor7.py."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from phase5 import C, D, step

clock = time.monotonic_ns
def competing_update(changes, ready, reader_pid):
    db = connections["default"]
    try:
        with transaction.atomic():
            with db.cursor() as cur:
                cur.execute("UPDATE veritas_head SET history=history || %s::jsonb WHERE id=%s RETURNING pg_backend_pid()",
                            [json.dumps(changes), row.pk])
                pid = cur.fetchone()[0]
                ready.set()
                deadline = time.monotonic() + 10
                while True:
                    cur.execute("SELECT pg_blocking_pids(%s)", [reader_pid])
                    blockers = cur.fetchone()[0]
                    if pid in blockers:
                        break
                    if time.monotonic() > deadline:
                        raise RuntimeError("No overlapping row lock")
                    time.sleep(.002)
                start = clock()
        return dict(writer=pid, reader=reader_pid, blockers=blockers,
                    commit_start=start, commit_ack=clock())
    finally:
        db.close()


class Contended(Store):
    def commit(self, version, n):
        if self.future is None:
            with connections["default"].cursor() as cur:
                cur.execute("SET lock_timeout = '15s'")
                cur.execute("SELECT pg_backend_pid()")
                reader_pid = cur.fetchone()[0]
            ready = Event()
            self.future = pool.submit(competing_update, self.changes, ready, reader_pid)
            if not ready.wait(12):
                self.future.result()
                raise RuntimeError("Writer did not acquire lock")
        action = super().commit(version, n)
        self.attempts.append([version, action, clock()])
        return action


with ThreadPoolExecutor(max_workers=1) as pool:
    for pair in range(10):
        for eligible in (True, False):
            for budget in (pair % 2, 1 - pair % 2):
                set_flag(False)
                before = inspect_state(False)
                with writer.cursor() as cur:
                    cur.execute("INSERT INTO veritas_head VALUES (%s,%s::jsonb) ON CONFLICT(id) DO UPDATE SET history=excluded.history",
                                [row.pk, json.dumps([A, B])])
                store = Contended(step(eligible))
                store.future = None
                store.attempts = []
                store.changes = [C, D] if eligible else [C]
                cycles = [recover(store, "veritas", budget)]
                if cycles[0]["actions"][-1] == "stale":
                    time.sleep(.25)
                    cycles.append(recover(store, "veritas", budget))
                result = cart(target)
                observed = clock()
                timing = store.future.result()
                with writer.cursor() as cur:
                    cur.execute("SELECT history::text FROM veritas_head WHERE id=%s", [row.pk])
                    final_history = json.loads(cur.fetchone()[0])
                print("VERITAS "+json.dumps(dict(pair=pair, eligible=eligible, budget=budget,
                      cycles=cycles, attempts=store.attempts, timing=timing, observed=observed,
                      before=before, after=dict(target=result, sibling=cart(sibling), listed=store.visible()),
                      history=final_history)),flush=True)
writer.close()
print('VERITAS {"complete":true}',flush=True)

