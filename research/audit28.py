"""Verify fresh Saleor orders, consent, timing and the frozen training inputs."""
import json
from pathlib import Path
from statistics import median
import sys

from audit27 import audit as audit_timed, load, summarize
from calibrate28 import calibrate
from phase28 import Policy, PairedPolicy, SECOND


def timely_value(row):
    if row["finish_ns"] > row["limit_s"] * SECOND:
        return 0
    return {"committed":10000, "partial":5000}.get(row["result"],0)


def paired(rows, arm, baseline="budget"):
    def observed(name):
        return {r["group"]:timely_value(r) for r in rows if r["arm"]==name}
    before, after = observed(baseline), observed(arm)
    assert before.keys()==after.keys() and before
    change = [after[k]-v for k,v in before.items()]
    return dict(better=sum(d>0 for d in change), equal=change.count(0),
                worse=sum(d<0 for d in change),delta=sum(change))


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    frozen = calibrate()
    assert records[2]["calibration"] == frozen
    arms = tuple(t["arm"] for t in records[3]["trials"])
    assert arms in (Policy.ARMS,PairedPolicy.ARMS)
    experiment = (PairedPolicy if arms==PairedPolicy.ARMS else Policy)(frozen)
    report = audit_timed(records,policy=experiment)
    rows = report["rows"]
    report["calibration"] = frozen
    report["timed_arms"] = list(arms[:-2])
    report["execution_ns"] = {}
    for outcome in ("committed", "partial"):
        times = [r["finish_ns"]-r["dispatch_ns"] for r in rows if r["result"]==outcome]
        if times:
            report["execution_ns"][outcome] = dict(n=len(times),minimum=min(times),
                median=median(times),maximum=max(times),
                longer_than_max_patience=sum(d > max(experiment.LIMITS)*SECOND for d in times))
    report["checkpoints_ns"] = {arm:{str(p):experiment.target(arm,p)
                                     for p in experiment.LIMITS} for arm in experiment.TIMED}
    report["paired_vs_budget"] = {arm:paired(rows,arm) for arm in experiment.TIMED}
    report["without_races"] = {arm:summarize([r for r in rows
        if r["arm"] == arm and r["scenario"] != "race"]) for arm in experiment.TIMED}
    assert len({(r["group"],r["arm"]) for r in rows})==len(rows)
    for arm, totals in report["timed"].items():
        assert report["paired_vs_budget"][arm]["delta"] == (
            totals["on_time_value"]["5000"]-report["timed"]["budget"]["on_time_value"]["5000"])
        assert totals["orders"] == totals["on_time"] + totals["in_flight_at_limit"]
    return report


if __name__ == "__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps({k:v for k,v in report.items() if k not in
          ("rows","by_limit","without_races","checkpoints_ns","calibration")},indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
