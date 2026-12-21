"""Replay verified holds first. Every subsequent observation is synthetic."""
import json
from copy import deepcopy
from random import Random
from audit19 import ROOT, extract, timeline, Forecaster
from phase20 import Recovery, metrics
from phase18 import Hold


def replay(policy=Recovery):
    monitor = policy(Forecaster(extract("train"), extract("validation")))
    for role in ("test", "shift"):
        offset = monitor.time + 1
        events = []
        for i, (start, end, listing) in enumerate(timeline(role)):
            key = f"{role}-{i}"
            events.extend([(start, 1, key, listing), (end, 0, key, listing)])
        for t, opening, key, listing in sorted(events):
            if opening:
                monitor.start(key, listing, t+offset)
            else:
                monitor.release(key, t+offset)
    assert monitor.alarm and not monitor.history and len(monitor.batch) == 5
    return monitor


def simulate(monitor, count, seed, fast=False, mixed=True):
    rng = Random(seed)
    rows = []
    for i in range(count):
        start = monitor.time + 1
        key = f"synthetic-{seed}-{i}"
        monitor.start(key, "AB"[i%2], start)
        seconds = rng.uniform(12, 27)
        if fast or (mixed and i in (12, 43)):
            seconds = rng.uniform(1, 4)
        elif mixed and i == 28:
            seconds = rng.uniform(31, 36)
        monitor.release(key, start + seconds)
        rows.append(Hold("AB"[i%2], seconds))
    return rows


def trials(initial):
    # Same distribution throughout each trial, independent draws per hold.
    stats = dict(streams=100, promoted=0, paused_again=0, still_active=0)
    for seed in range(stats["streams"]):
        m = deepcopy(initial)
        rng = Random(20000+seed)
        for i in range(123+64):
            key = f"trial-{seed}-{i}"
            start = m.time + 1
            m.start(key, "AB"[i%2], start)
            u = rng.random()
            limits = (1, 4) if u < .03 else (31, 36) if u < .05 else (12, 27)
            m.release(key, start+rng.uniform(*limits))
            if i == 122:
                if m.alarm:
                    break
                stats["promoted"] += 1
        else:
            stats["paused_again" if m.alarm else "still_active"] += 1
    return stats


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    m = replay()
    old = m.model
    saved = dict(alarm=m.alarm, fresh_holds=len(m.batch), paused=True)
    simulate(m, 59, 201, mixed=False)
    assert m.shadow and m.alarm
    mixed = deepcopy(m)
    simulate(mixed, 64, 202)
    assert mixed.alarm and mixed.history[-1]["result"] == "rejected"
    simulate(m, 64, 202, mixed=False)
    assert m.model is not old and not m.alarm
    uniform = deepcopy(m)
    simulate(uniform, 64, 203, mixed=False)
    assert uniform.alarm
    unseen = simulate(m, 64, 203)
    assert not m.alarm
    followup = dict(before=metrics(old, unseen), after=metrics(m.model, unseen))
    simulate(m, 10, 204, fast=True)
    assert m.alarm
    reversal = replay()
    simulate(reversal, 59, 201, mixed=False)
    simulate(reversal, 52, 202, mixed=False)
    simulate(reversal, 12, 205, fast=True)
    assert reversal.alarm and reversal.history[-1]["result"] == "rejected"
    return dict(saved=saved, synthetic=dict(trials=trials(replay()), stable=m.history, followup=followup,
                uniform_alarm=uniform.alarm, mixed_rejection=mixed.history[-1],
                subsequent_alarm=m.alarm, reversal=reversal.history[-1]))


if __name__ == "__main__":
    report = build()
    print(report["saved"], report["synthetic"]["followup"])
    (ROOT/"phase20-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
