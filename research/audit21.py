"""Paired offline experiment. No checkout or restore calls."""
import json
from copy import deepcopy
from random import Random

from audit20 import replay, ROOT
from phase18 import WINDOWS
from phase20 import Recovery
from phase21 import ActionRecovery


def stream(seed, scenario):
    rng = Random(seed)
    for i in range(187):
        k = "AB"[i % 2]
        u = rng.random()
        fast, late = (.06, .10) if scenario == "variable" else (.03, .05)
        bounds = (1, 4) if u < fast else (31, 36) if u < late else (12, 27)
        if scenario == "fast_A" and i >= 111 and k == "A":
            bounds = (1, 4)
        if scenario == "slow" and i >= 111:
            bounds = (32, 45)
        if scenario == "after" and i >= 123:
            bounds = (1, 4)
        yield k, rng.uniform(*bounds)


def run(initial, rows, *, exposure=False):
    m = deepcopy(initial)
    result = dict(promoted=0, sustained=0, shadow_alarm=0, paused_holds=0,
                  paused_seconds=0, ranked=0, regret=0, wrong=0)
    if exposure:
        result.update(unranked_seconds=0, correct=0)
    for i, (listing, seconds) in enumerate(rows):
        key = str(i)
        start = m.time + 1
        m.start(key, listing, start)
        paused = m.alarm is not None
        frozen = []
        if i >= 123 and not paused:
            for w in WINDOWS:
                for v in (2000, 5000, 8000):
                    advice, _ = m.advise(listing, now=start, trusted=True, eligible=1,
                        held=1, eligible_value=v, held_value=10000-v, current=True,
                        preference="flexible", window_s=w)
                    if advice.action != "choice":
                        frozen.append((w, v, advice.action))
        if exposure:
            result["unranked_seconds"] += seconds * (9-len(frozen))/9
        m.release(key, start+seconds)
        if paused:
            result["paused_holds"] += 1
            result["paused_seconds"] += seconds
        elif m.alarm:
            result["paused_seconds"] += m.time-m.alarm["time"]
        if i == 122:
            result["promoted"] = int(not m.alarm)
            result["shadow_alarm"] = int(bool(m.history[-1]["shadow_alarm"]))
        for w, v, action in frozen:
            values = dict(wait=10000*int(seconds <= w), split=v)
            loss = max(values.values())-values[action]
            result["ranked"] += 1
            result["regret"] += loss
            result["wrong"] += int(loss > 0)
    result["sustained"] = int(not m.alarm)
    if exposure:
        result["correct"] = result["ranked"] - result["wrong"]
    return result


def summarize(results):
    totals = {key: sum(r[key] for r in results) for key in results[0]}
    for key in ("paused_seconds", "paused_holds"):
        totals[key] = round(totals[key]/len(results), 2)
    n = totals["ranked"]
    totals["regret_per_rank"] = round(totals["regret"]/n, 2) if n else None
    return totals


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    policies = [replay(Recovery), replay(ActionRecovery)]
    report = dict(saved_fresh_holds=len(policies[1].batch), saved_paused=bool(policies[1].alarm),
                  synthetic={})
    for index, (scenario, count) in enumerate(
            (("stable", 100), ("variable", 50), ("fast_A", 30), ("slow", 30), ("after", 30))):
        first = 21000 + index*1000
        pairs = []
        for seed in range(first, first+count):
            rows = list(stream(seed, scenario))
            pairs.append([run(p, rows) for p in policies])
        old, new = zip(*pairs)
        report["synthetic"][scenario] = dict(first_seed=first, streams=count,
            phase20=summarize(old), phase21=summarize(new),
            added=[first+i for i,(a,b) in enumerate(pairs) if b["promoted"] > a["promoted"]],
            lost=[first+i for i,(a,b) in enumerate(pairs) if b["promoted"] < a["promoted"]])
    return report


if __name__ == "__main__":
    report = build()
    (ROOT/"phase21-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    for name, row in report["synthetic"].items():
        print(name, row["phase20"], row["phase21"])
