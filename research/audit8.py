"""Recompute all Phase 8 timings from raw monotonic timestamps."""
from pathlib import Path
from statistics import median
from itertools import product
import json
import sys

from audit6 import checkout


def verify(r):
    count, ok, budget = r["count"], r["eligible"], r["budget"]
    revision = count + 1
    history = [[i, "docs", (i+1)//2, "block" if i%2 else "release"]
               for i in range(1, 2*revision+int(ok))]
    assert r["history"] == history
    jobs = r["writers"]
    assert len(jobs) == count and len(r["queue"]) == max(0,count-1)
    pids = [w["pid"] for w in jobs]
    assert len(set(pids)) == count and r["reader"] not in pids
    for i,w in enumerate(jobs):
        if i:
            assert set(r["queue"][i-1]).intersection(pids[:i])
        assert set(w["blockers"]).intersection(pids)
    jobs = sorted(jobs, key=lambda w:w["length"])
    for i,w in enumerate(jobs):
        assert w["length"] == min(2*i+4, len(history))
        assert r["began"] <= w["start"] <= w["ack"]
        if i:
            assert jobs[i-1]["start"] <= w["start"]
    start = jobs[-1]["start"] if count else r["began"]
    final = "restored" if ok else "block"
    actions = [[final]]
    if count:
        actions = [["stale", final]] if budget else [["stale"], [final]]
    assert [c["actions"] for c in r["cycles"]] == actions
    assert all(c["reads"] == len(c["actions"]) for c in r["cycles"])
    attempts = r["attempts"]
    expected = ([[2,"stale"]] if count else []) + ([[len(history),"restored"]] if ok else [])
    assert [a[:2] for a in attempts] == expected
    stamps = [start] + [a[2] for a in attempts] + [r["observed"]]
    assert stamps == sorted(stamps)
    if count and not budget:
        assert stamps[2]-stamps[1] >= r["delay"]*1_000_000
    if ok:
        return [(t-start)/1e6 for t in stamps[-2:]]


def audit(path):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image, meta, *rows, end = map(json.loads, Path(path).read_text().splitlines())
    assert end == {"complete":True} and meta["target"] != meta["sibling"]
    assert meta["fixture_field"] == "is_available_for_purchase"
    print(image["image"])
    times = {}
    reads = [0,0]
    groups = list(product((0,1,3),(0,50,250)))
    keys = [(p,c,d,e,b) for p in range(4) for c,d in groups
            for e in (True,False) for b in (p%2,1-p%2)]
    for r,key in zip(rows,keys,strict=True):
        assert tuple(r[k] for k in ("pair","count","delay","eligible","budget")) == key
        p,c,d,e,b = key
        assert not checkout(r["before"],meta)
        assert checkout(r["after"],meta) == e
        result = verify(r)
        reads[b] += sum(cycle["reads"] for cycle in r["cycles"])
        if e:
            times[c,d,p,b] = result
    print(len(rows),"trials, zero unsafe restores, source reads",reads)
    print("writers delay   baseline_ms retry_ms paired_saved_ms faster/4 write_saved_ms")
    for c,d in groups:
        a,b = [[times[c,d,p,k] for p in range(4)] for k in (0,1)]
        diff = [[x[i]-y[i] for x,y in zip(a,b)] for i in (0,1)]
        print("%7d %5d %13.2f %8.2f %15.2f %8d %14.2f" %
              (c,d,median(x[1] for x in a),median(x[1] for x in b),
               median(diff[1]),sum(v>0 for v in diff[1]),median(diff[0])))


if __name__ == "__main__":
    audit(sys.argv[1])
