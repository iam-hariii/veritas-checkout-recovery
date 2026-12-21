"""Validate lock overlap, source revisions, checkout outcomes and elapsed times."""
import json
import sys
from pathlib import Path
from statistics import median
from audit6 import checkout
from phase5 import A, B, C, D


def audit(path):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image, meta, *rows, end = map(json.loads, Path(path).read_text().splitlines())
    assert end == {"complete": True} and meta["target"] != meta["sibling"]
    assert meta["fixture_field"] == "is_available_for_purchase"
    print(image)
    native, rows = rows[:2], rows[2:]
    for r, requested in zip(native, [True, False], strict=True):
        assert r["native"] == requested and r["changes"] == int(requested)
        assert r["waiting"] != r["blocker"]
        assert checkout(r["after"], meta) == requested
    keys = [(p, ok, b) for p in range(10) for ok in (True,False) for b in (p%2,1-p%2)]
    times = {0: [], 1: []}
    reads = [0,0]
    for r, key in zip(rows, keys, strict=True):
        pair, ok, b = key
        assert (r["pair"], r["eligible"], r["budget"]) == key
        assert not checkout(r["before"], meta)
        assert checkout(r["after"], meta) == ok
        assert list(map(tuple,r["history"])) == [A,B,C] + ([D] if ok else [])
        t = r["timing"]
        assert t["writer"] in t["blockers"] and t["writer"] != t["reader"]
        cycles = r["cycles"]
        final = "restored" if ok else "block"
        expected = [["stale",final]] if b else [["stale"],[final]]
        assert [c["actions"] for c in cycles] == expected
        assert all(c["reads"] == len(c["actions"]) for c in cycles)
        reads[b] += sum(c["reads"] for c in cycles)
        attempts = r["attempts"]
        assert [a[:2] for a in attempts] == [[2,"stale"]] + ([[4,"restored"]] if ok else [])
        start = t["commit_start"]
        assert start <= t["commit_ack"] <= r["observed"]
        assert start <= attempts[0][2] <= attempts[-1][2] <= r["observed"]
        if ok:
            assert b or attempts[-1][2]-attempts[0][2] >= 250_000_000
            times[b].append([(end-start)/1e9 for end in (attempts[-1][2],r["observed"])])
    print("40 contended trials, 0 unsafe restores, 2 native checks passed. Reads",reads)
    for i, metric in enumerate(("listing write return", "checkout response")):
        x,y = [[v[i] for v in times[b]] for b in (0,1)]
        differences = [a-b for a,b in zip(x,y)]
        print(metric, "median seconds baseline %.6f retry %.6f paired saving %.6f faster %d/10" %
              (median(x),median(y),median(differences),sum(v>0 for v in differences)))


if __name__ == "__main__":
    audit(sys.argv[1])

