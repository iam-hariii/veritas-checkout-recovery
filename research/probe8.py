"""Controlled contention on the shared restriction row. Run inside the Saleor fixture."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, monotonic_ns as clock, sleep
from phase5 import step


def wait_for_block(cur, pid):
    deadline = monotonic() + 20
    while monotonic() < deadline:
        cur.execute("SELECT pg_blocking_pids(%s)", [pid])
        blockers = cur.fetchone()[0]
        if blockers:
            return blockers
        sleep(.003)
    raise TimeoutError("Missing lock overlap")


def append_events(index, ready, pids, reader):
    db = connections["default"]
    try:
        with transaction.atomic():
            with db.cursor() as cur:
                cur.execute("SELECT pg_backend_pid()")
                pids.append(cur.fetchone()[0])
                if index:
                    ready.set()
                cur.execute("SELECT jsonb_array_length(history) FROM veritas_head WHERE id=%s FOR UPDATE", [row.pk])
                prior = cur.fetchone()[0]
                assert prior % 2 == 0, prior
                rev = prior//2 + 1
                changes = [(prior+1, "docs", rev, "block")]
                if eligible or rev <= count:
                    changes.append((prior+2, "docs", rev, "release"))
                cur.execute("UPDATE veritas_head SET history=history || %s::jsonb WHERE id=%s "
                            "RETURNING jsonb_array_length(history)", [json.dumps(changes), row.pk])
                length = cur.fetchone()[0]
                assert length == changes[-1][0], (prior, length, changes)
                ready.set()
                blockers = wait_for_block(cur, reader)
                start = clock()
        return dict(pid=pids[index], length=length, blockers=blockers, start=start, ack=clock())
    finally:
        db.close()


class QueueStore(Store):
    def commit(self, version, n):
        if not self.attempts and count:
            with connections["default"].cursor() as cur:
                cur.execute("SET lock_timeout = '30s'")
                cur.execute("SELECT pg_backend_pid()")
                self.reader = cur.fetchone()[0]
                pids = []
                for index in range(count):
                    ready = Event()
                    job = pool.submit(append_events, index, ready, pids, self.reader)
                    self.jobs.append(job)
                    if not ready.wait(25):
                        job.result()
                        raise TimeoutError("Writer setup")
                    if index:
                        self.queue.append(wait_for_block(cur, pids[-1]))
        outcome = super().commit(version, n)
        self.attempts.append([version, outcome, clock()])
        return outcome


with ThreadPoolExecutor(max_workers=3) as pool:
    for pair in range(4):
        for count in (0, 1, 3):
            for delay in (0, 50, 250):
                for eligible in (True, False):
                    for budget in (pair % 2, 1 - pair % 2):
                        set_flag(False)
                        before = inspect_state(False)
                        initial = [A, B] if count or eligible else [A]
                        with writer.cursor() as cur:
                            cur.execute("INSERT INTO veritas_head VALUES (%s,%s::jsonb) "
                                        "ON CONFLICT(id) DO UPDATE SET history=excluded.history",
                                        [row.pk, json.dumps(initial)])
                        store = QueueStore(step(eligible))
                        store.attempts, store.jobs, store.queue = [], [], []
                        store.reader = None
                        began = clock()
                        cycles = [recover(store, "veritas", budget)]
                        if cycles[0]["actions"][-1] == "stale":
                            if delay:
                                sleep(delay/1000)
                            cycles.append(recover(store, "veritas", budget))
                        result = cart(target)
                        observed = clock()
                        writers = [job.result() for job in store.jobs]
                        with writer.cursor() as cur:
                            cur.execute("SELECT history::text FROM veritas_head WHERE id=%s", [row.pk])
                            history = json.loads(cur.fetchone()[0])
                        print("VERITAS "+json.dumps(dict(pair=pair, count=count, delay=delay,
                            eligible=eligible, budget=budget, began=began, observed=observed,
                            reader=store.reader, queue=store.queue, writers=writers, cycles=cycles,
                            attempts=store.attempts, history=history, before=before,
                            after=dict(target=result, sibling=cart(sibling), listed=store.visible()))),flush=True)
writer.close()
print('VERITAS {"complete":true}',flush=True)
