"""Local two-service experiment, one listing and channel per database pair.

A prepared row is private. A checkout is admitted only at the authority's
transaction boundary. Never issue a reusable allow token or cache a success.
"""
import multiprocessing as mp
import os
import sqlite3
from contextlib import closing

from policy import veritas


def authority(db, op, args):
    if op == "append":
        for event in args:
            seq, reason, rev, action = event
            existing = db.execute("SELECT * FROM events WHERE seq=?", (seq,)).fetchone()
            if existing == event:
                continue
            if existing or seq != db.execute("SELECT count(*)+1 FROM events").fetchone()[0]:
                # An inconsistent feed needs manual reconciliation. Never silently
                # continue to serve the previously approved revision.
                db.execute("UPDATE gate SET quarantined=1, active=0")
                return "review"
            db.execute("INSERT INTO events VALUES(?,?,?,?)", (seq, reason, rev, action))
            db.execute("UPDATE gate SET active=0")
        return "recorded"

    rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
    active, quarantine, opens, admissions = db.execute("SELECT * FROM gate").fetchone()
    version = len(rows)
    decision = "review" if quarantine else veritas(rows, False)
    if op == "snapshot":
        return version, decision, active
    if op == "inspect":
        versions = [r[0] for r in db.execute("SELECT version FROM activations ORDER BY version")]
        return dict(versions=versions, events=rows, active=active, quarantine=quarantine,
                    opens=opens, admissions=admissions)
    if op == "activate":
        if args != (version,):
            return "stale"
        if decision != "restore":
            return decision
        if active == version:
            return "already_open"
        db.execute("INSERT INTO activations VALUES(?)", (version,))
        db.execute("UPDATE gate SET active=?, opens=opens+1", (version,))
        return "restored"
    if op == "checkout":
        if decision != "restore" or active != version or args != (version,):
            return False
        db.execute("UPDATE gate SET admissions=admissions+1")
        return True
    raise ValueError(op)


def commerce(db, op, args):
    current, = db.execute("SELECT prepared FROM listing").fetchone()
    if op == "read":
        return current
    if op == "prepare":
        version, = args
        if version < current:
            return "stale"
        db.execute("UPDATE listing SET prepared=?", (version,))
        return "prepared"
    raise ValueError(op)


def serve(path, role, pipe):
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        if role == "authority":
            db.executescript("""
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, reason, rev, action);
                CREATE TABLE IF NOT EXISTS activations(version INTEGER PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS gate(active, quarantined, opens, admissions);
                INSERT INTO gate SELECT 0,0,0,0 WHERE NOT EXISTS(SELECT 1 FROM gate);
            """)
        else:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS listing(prepared);
                INSERT INTO listing SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM listing);
            """)
        dispatch = authority if role == "authority" else commerce
        pipe.send("ready")
        while True:
            try:
                message = pipe.recv()
            except EOFError:
                return
            if message is None:
                return
            op, args, crash = message
            db.execute("BEGIN IMMEDIATE")
            answer = dispatch(db, op, args)
            if crash == "before":
                os._exit(71)
            db.commit()
            if crash == "after":
                os._exit(72)
            pipe.send(answer)


class Service:
    def __init__(self, root, role):
        self.path = str(root / (role + ".db"))
        self.role = role
        self.calls = 0
        self.worker = None
        self.start()

    def start(self):
        ctx = mp.get_context("spawn")
        self.pipe, remote = ctx.Pipe()
        self.worker = ctx.Process(target=serve, args=(self.path, self.role, remote), daemon=True)
        self.worker.start()
        remote.close()
        if not self.pipe.poll(30) or self.pipe.recv() != "ready":
            raise RuntimeError("Service startup failed")

    def stop(self):
        if self.worker.is_alive():
            try:
                self.pipe.send(None)
            except OSError:
                pass
        self.worker.join(5)
        if self.worker.is_alive():
            self.worker.terminate()
            self.worker.join()
        self.pipe.close()

    def call(self, op, *args, crash=None):
        self.calls += 1
        try:
            self.pipe.send((op, args, crash))
            if self.pipe.poll(5):
                return self.pipe.recv()
        except (EOFError, OSError):
            pass
        # Discard the connection so a late answer cannot authorize another request.
        self.stop()
        return None


def recover(source, shop, budget, after_prepare=None, crash=None):
    if budget not in (0, 1):
        raise ValueError("One bounded retry at most")
    trace = []
    for attempt in range(budget + 1):
        snapshot = source.call("snapshot")
        if snapshot is None:
            return trace + ["unavailable"]
        version, decision, active = snapshot
        if decision != "restore":
            return trace + [decision]
        ready = shop.call("prepare", version)
        if ready != "prepared":
            return trace + [ready or "unavailable"]
        if after_prepare:
            after_prepare(attempt)
        result = source.call("activate", version, crash=crash)
        trace.append(result or "unknown")
        if result != "stale":
            break
    return trace


def checkout(source, shop):
    prepared = shop.call("read")
    return bool(prepared and source.call("checkout", prepared) is True)

