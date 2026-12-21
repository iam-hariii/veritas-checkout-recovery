"""Paired comparison. Freeze the cart grid before each release."""
import json
from copy import deepcopy
from audit21 import ROOT, replay, stream
from phase18 import WINDOWS
from phase22 import GraduatedRecovery
from phase23 import ContinuousRecovery


def workload(seed, name, shift):
    for i, (k, seconds) in enumerate(stream(seed, name)):
        if i >= shift:
            if name == "faster" or (name == "A_only" and k == "A"):
                seconds = 3
            elif name == "slower":
                seconds = 35
            elif name == "moderate":
                seconds = 8
        yield k, seconds


def grid(m, k, time):
    return [m.advise(k, now=time, trusted=True, eligible=1, held=1,
                     eligible_value=v, held_value=10000-v, current=True,
                     preference="flexible", window_s=w)[0].action
            for w in WINDOWS for v in (2000, 5000, 8000)]


def sample():
    return dict(cases=0, correct=0, wrong=0, regret=0)


def compare(initial, name, first, count, shift):
    result = dict(first_seed=first, streams=count, delay_holds=shift-123,
                  promoted=0, active_at_boundary=0, phase22=sample(), phase23=sample())
    for seed in range(first, first+count):
        a, b = deepcopy(initial)
        for i, (k, seconds) in enumerate(workload(seed, name, shift)):
            start = a.time+1
            for m in (a,b):
                m.start(str(i), k, start)
            if i == 123:
                result["promoted"] += int(not a.alarm)
            if i == shift:
                result["active_at_boundary"] += int(not a.alarm)
            assert a.alarm == b.alarm
            if i >= shift and not a.alarm:
                baseline, protected = grid(a,k,start), grid(b,k,start)
                assert all(y == x or y == "choice" for x,y in zip(baseline,protected))
            elif i >= shift:
                baseline = protected = ["choice"]*9
            for m in (a,b):
                m.release(str(i), start+seconds)
            assert a.alarm == b.alarm
            if i < shift:
                continue
            for label, decisions in (("phase22",baseline), ("phase23",protected)):
                stats = result[label]
                stats["cases"] += len(decisions)
                for j, action in enumerate(decisions):
                    if action == "choice":
                        continue
                    payoff = dict(wait=10000*int(seconds <= WINDOWS[j//3]),
                                  split=(2000,5000,8000)[j%3])
                    loss = max(payoff.values())-payoff[action]
                    stats["regret"] += loss
                    stats["wrong" if loss else "correct"] += 1
    return result


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    initial = (replay(GraduatedRecovery), replay(ContinuousRecovery))
    report = dict(saved_paused=bool(initial[1].alarm), synthetic={})
    for name, seed, count, delay in (
            ("stable", 51000, 60, 0), ("variable", 52000, 60, 0),
            ("faster", 53000, 40, 12), ("slower", 54000, 40, 18),
            ("moderate", 55000, 40, 24), ("A_only", 56000, 40, 12)):
        report["synthetic"][name] = compare(initial, name, seed, count, 123+delay)
    report["phase22_replay"] = compare(initial, "faster", 36000, 30, 135)
    return report


if __name__ == "__main__":
    report = build()
    (ROOT/"phase23-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    for name, row in report["synthetic"].items():
        print(name, row)
    print(report["phase22_replay"])
