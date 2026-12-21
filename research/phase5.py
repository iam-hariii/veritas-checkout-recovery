"""Phase 5. Local SQLite experiment with scripted delivery and failure schedules."""
import json
import sqlite3
import tempfile
from pathlib import Path

from policy import A, B, C, strategies

D = (4, "docs", 2, "release")
MODES = ("feed", "snapshot", "checked")
# Each step is one retry interval. Source changes happen before the read
# (append) or between read and write (race). Eligibility is independently labelled.
def step(eligible, delivered=2, append=(), race=(), fault=""):
    return dict(eligible=eligible, delivered=delivered, append=append, race=race, fault=fault)


clear = step(True)
blocked = step(False, 3)
late = step(True, 1)
race = step(False, race=(C,))
SCENARIOS = {
    "clean": [clear, clear],
    "late_release": [late, late, clear],
    "lost_block": [step(False, append=(C,)), step(False)],
    "new_block_during_write": [race, blocked],
    "outage_clear": [step(True, fault="offline"), clear],
    "outage_blocked": [step(False, append=(C,), fault="offline"), blocked],
    "authority_lost_after_read": [step(False, race=(C,), fault="disconnect"), blocked],
    "crash_before_commit": [step(True, fault="rollback"), clear],
    "crash_then_block": [step(True, fault="rollback"), step(False, append=(C,)), blocked],
    "crash_after_commit": [step(True, fault="lost_ack"), clear],
    "revision_changed_but_clear": [step(True, race=(C, D)), step(True, 4)],
    "reapproved_after_race": [race, blocked, step(True, 3, append=(D,)), step(True, 4)],
}


def attempt(db, decide, mode, feed, event, advance):
    fault = event["fault"]
    if db.execute("SELECT visible FROM listing").fetchone()[0]:
        action = "already_open"
    elif mode != "feed" and fault == "offline":
        action = "unavailable"
    else:
        rows = feed if mode == "feed" else db.execute("SELECT * FROM source ORDER BY seq").fetchall()
        action = decide(rows, False)
    advance(event["race"])
    if action != "restore":
        return action
    if mode == "checked" and fault == "disconnect":
        return "unavailable"
    # One database owns both the append-only source and listing. No read/write gap
    # between the version predicate and mutation. An external API needs equivalent support.
    sql = "UPDATE listing SET visible=1, writes=writes+1 WHERE visible=0"
    args = ()
    if mode == "checked":
        sql += " AND (SELECT MAX(seq) FROM source)=?"
        args = (rows[-1][0],)
    changed = db.execute(sql, args).rowcount
    if fault == "rollback":
        return "uncommitted"  # caller closes the connection without committing
    db.commit()
    if fault == "lost_ack":
        return "ack_lost"
    return "restored" if changed else "stale"


def run(schedule, method, mode):
    trace = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "trial.db"
        writer = sqlite3.connect(path)
        try:
            writer.executescript("""
                CREATE TABLE source(seq INTEGER PRIMARY KEY, reason TEXT, revision INTEGER, op TEXT);
                CREATE TABLE listing(visible INTEGER, writes INTEGER);
                INSERT INTO listing VALUES(0,0);
            """)

            def advance(rows):
                if rows:
                    with writer:
                        writer.executemany("INSERT INTO source VALUES(?,?,?,?)", rows)

            advance((A, B))
            writes = 0
            for event in schedule:
                advance(event["append"])
                feed = writer.execute("SELECT * FROM source WHERE seq<=? ORDER BY seq",
                                      (event["delivered"],)).fetchall()
                worker = sqlite3.connect(path)
                try:
                    action = attempt(worker, strategies[method], mode, feed, event, advance)
                finally:
                    worker.close()
                visible, count = writer.execute("SELECT * FROM listing").fetchone()
                eligible = event["eligible"]
                trace.append(dict(action=action, visible=visible, writes=count,
                                  unsafe=(count-writes) if not eligible else 0,
                                  downtime=int(eligible and not visible),
                                  exposed=int(not eligible and visible)))
                writes = count
        finally:
            writer.close()
    return trace


def main():
    for name, schedule in SCENARIOS.items():
        for method in strategies:
            for mode in MODES:
                trace = run(schedule, method, mode)
                metrics = {k: sum(t[k] for t in trace) for k in ("unsafe", "downtime", "exposed")}
                print(json.dumps(dict(case=name, method=method, mode=mode, schedule=schedule,
                                      trace=trace, **metrics)))


if __name__ == "__main__":
    main()
