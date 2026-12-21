"""Derive and freeze latency estimates from the audited Phase 27 run only."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from statistics import median

from audit27 import audit, load
from phase27 import LIMITS, SECOND

SOURCE = Path(__file__).with_name("saleor27-verified-ac4b1f3dee.jsonl")


def score(checkpoint, limit, openings, full, split):
    # At equal item value, an on-time full purchase counts twice a split.
    # Combine observed durations independently, using integers for comparisons.
    full_hits = sum(t+d <= limit for t in openings if t <= checkpoint for d in full)
    split_hits = sum(t > checkpoint for t in openings)*sum(checkpoint+d <= limit for d in split)
    return 2*full_hits*len(split)+split_hits*len(full)


def best(limit, openings, full, split):
    if not openings or not full or not split:
        raise ValueError("Both completion paths and release observations required")
    grid = range(0,min(limit,8*SECOND+1),SECOND//2)
    return max(grid, key=lambda t:score(t,limit,openings,full,split))


def calibrate():
    records = load(SOURCE)
    with redirect_stdout(StringIO()):
        report = audit(records)
    openings = []
    delays = {"committed":[], "partial":[]}
    dispatch = {"committed":[], "partial":[]}
    for g in records[3:-3]:
        if len(g["held"])!=1 or g["scenario"]=="race":
            continue
        start = g["changes"][0]["committed"]
        # End-of-trial cleanup is not an observed release during the wait.
        cleared = g["changes"][1]["end"]-start if g["scenario"]=="release" else 11*SECOND
        openings.append(cleared)
        for t in g["trials"][:-2]:
            outcome = t["result"]
            if outcome not in delays:
                continue
            d = t["detail"]
            sent = d.get("dispatch",d.get("start"))
            # Include wakeup, gate validation and approval in the reserve.
            wake = min(cleared,d["checkpoint"])
            assert start+wake <= sent <= t["finish"]
            dispatch[outcome].append(t["finish"]-sent)
            delays[outcome].append(t["finish"]-start-wake)
    full, split = delays["committed"], sorted(delays["partial"])
    assert report["unsafe_restores"]==0 and len(openings)==18 and full and split
    return dict(source=SOURCE.name, sha256=sha256(SOURCE.read_bytes()).hexdigest(),
                holds=len(openings), full=len(full), split=len(split),
                dispatch_median_ns={k:median(v) for k,v in dispatch.items()},
                p80_split_ns=split[(4*len(split)-1)//5],
                targets_ns={str(p):best(p*SECOND,openings,full,split) for p in LIMITS})


if __name__=="__main__":
    print(calibrate())
