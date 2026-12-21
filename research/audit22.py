"""Paired advisory exposure on independent synthetic continuations."""
import json
from audit21 import ROOT, replay, stream, run, summarize, ActionRecovery
from phase20 import Recovery
from phase22 import GraduatedRecovery


def workload(seed, name):
    for i, (k, duration) in enumerate(stream(seed, name)):
        if name == "late_clearance" and i >= 123:
            duration = 35
        if name == "delayed_speedup" and i >= 135:
            duration = 3
        yield k, duration


def build():
    if not __debug__:
        raise RuntimeError("Assertions required")
    policies = [replay(Recovery), replay(ActionRecovery), replay(GraduatedRecovery)]
    report = dict(saved_paused=bool(policies[2].alarm), synthetic={})
    for index, (name, n) in enumerate((("stable", 100), ("variable", 50),
            ("after", 50), ("late_clearance", 50), ("delayed_speedup", 30))):
        first = 32000 + 1000*index
        pairs = []
        for seed in range(first, first+n):
            rows = list(workload(seed, name))
            base, a, b = [run(p, rows, exposure=True) for p in policies]
            assert all(a[k] == b[k] for k in ("paused_seconds", "promoted", "sustained"))
            assert b["wrong"] <= a["wrong"] and b["regret"] <= a["regret"]
            pairs.append((base,a,b))
        entry = dict(first_seed=first, streams=n)
        for key, results in zip(("phase20","phase21","phase22"), zip(*pairs)):
            summary = summarize(results)
            summary["unranked_seconds"] = round(summary["unranked_seconds"]/n, 2)
            entry[key] = summary
        report["synthetic"][name] = entry
    return report


if __name__ == "__main__":
    report = build()
    (ROOT/"phase22-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    for name, entry in report["synthetic"].items():
        print(name, entry["phase20"]["unranked_seconds"], entry["phase22"]["unranked_seconds"])
