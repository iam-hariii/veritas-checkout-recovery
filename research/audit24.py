"""Validate the raw Saleor evidence and score advice against matched orders."""
from collections import Counter
from statistics import median
from pathlib import Path
import json
import sys

from audit16 import audit as audit_orders, load
from audit18 import extract
from phase24 import Advisor


def audit(records):
    if not __debug__:
        raise RuntimeError("Assertions required")
    image, meta, scope, *middle, bg, db, end = records
    assert image["image"].startswith("sha256:") and len(middle) == 28
    forecasts, groups = middle[::2], middle[1::2]
    counts = audit_orders([image, meta, scope, *groups, bg, db, end], from_block=True)
    samples = [[h.listing, h.seconds] for role in ("train","validation") for h in extract(role)]
    assert [len(s) for s in scope["samples"]] == [8,16]
    assert sum(scope["samples"], []) == samples
    advisors = {k:Advisor(scope["samples"], k) for k in ("fresh","warm22","warm23")}
    results = {k:Counter() for k in advisors}
    seen_versions = dict(A=2, B=2)
    seeded = forecasts[0]["seeded"]
    last = seeded
    attempts = []
    overlap = 0
    for i, (prediction, group) in enumerate(zip(forecasts, groups, strict=True)):
        assert prediction["prediction"] == group["index"] == i
        trials = group["trials"]
        assert prediction["existing"] == [t["initial"] for t in trials]
        assert prediction["seeded"] == seeded
        checked, frozen = prediction["checked"], prediction["frozen"]
        assert last <= checked <= frozen < min(t["first"]["start"] for t in trials)
        last = max(t["finish"] for t in trials)
        assert all(t["first"]["start"] <= t["first"]["end"] <= t["finish"] for t in trials)
        held = group["held"]
        changes = group["changes"]
        assert [x["key"] for x in changes[:len(held)]] == list(held)
        for x in changes[:len(held)]:
            assert checked <= x["start"] <= x["end"] <= frozen
        writer = trials[2]["detail"].get("writer")
        updates = sorted(changes + ([writer] if writer else []), key=lambda x:x["start"])
        for x in updates:
            key = x["key"]
            seen_versions[key] += 1
            assert x["seq"] == seen_versions[key]
            assert x["start"] <= x["committed"] <= x["end"]
            last = max(last, x["end"])
        assert all(v%2 == 0 for v in seen_versions.values())
        assert set(prediction["advice"]) == set(advisors)
        baseline, retry, split = trials
        if held:
            assert prediction["deadline"] == changes[0]["committed"] + scope["window"]
        if len(held) == 1:
            start = changes[0]["committed"]
            opening, = [x for x in changes if x["key"] == held and x["seq"]%2 == 0]
            assert frozen < opening["start"] and frozen < prediction["deadline"]
            if "retry" in retry["detail"]:
                assert opening["end"] <= retry["detail"]["dispatch"]
                assert retry["detail"]["dispatch"] <= retry["detail"]["retry"]["start"]
            assert (writer is not None) == (group["scenario"] == "race")
            if writer:
                assert split["detail"]["start"] <= writer["start"] <= writer["end"] <= split["finish"]
            assert retry["result"] in ("committed","expired","stale","closed")
            assert split["result"] in ("partial","stale")
            assert (split["result"] == "stale") == bool(writer)
            attempts.append(dict(index=i, scenario=group["scenario"], held=held,
                hold_s=(opening["end"]-start)/1e9,
                decision_lag_s=(frozen-start)/1e9, retry=retry["result"], split=split["result"],
                retry_s=(retry["finish"]-start)/1e9, split_s=(split["finish"]-start)/1e9))
            overlap += int(all(any(r["start"] < last and r["end"] > start
                                   for r in b["results"]) for b in bg["background"]))
        for mode, advisor in advisors.items():
            expected = advisor.predict(i, held, changes)
            assert prediction["advice"][mode] == expected
            advisor.finish(i, held, changes)
            if len(held) != 1:
                assert expected == [{"action":"hold" if held else "full"}]
                continue
            for advice in expected:
                action = advice["action"]
                result = results[mode]
                result[action] += 1
                values = dict(wait=10000 if retry["result"] == "committed" else 0,
                              split=advice["value"] if split["result"] == "partial" else 0)
                if values["wait"] == values["split"]:
                    result["neither_completed"] += 1
                if action == "choice":
                    continue
                result["ranked"] += 1
                result["order"] += int(values[action] > 0)
                result["order_within_window"] += int(values[action] > 0 and
                    (retry if action == "wait" else split)["finish"] <= prediction["deadline"])
                if values["wait"] != values["split"]:
                    loss = max(values.values())-values[action]
                    result["regret"] += loss
                    result["wrong" if loss else "correct"] += 1
    assert db["alarm"] == {k:a.monitor.alarm for k,a in advisors.items()}
    assert seen_versions == {k:s["active"] for k,s in db["authority"].items()}
    assert overlap > 0
    background = Counter(r["decision"] for b in bg["background"] for r in b["results"])
    success_times = {}
    for arm in ("retry","split"):
        elapsed = [x[arm+"_s"] for x in attempts if x[arm] in ("partial","committed")]
        success_times[arm] = median(elapsed) if elapsed else None
    return dict(image=image["image"], foreground={k:dict(v) for k,v in counts.items()},
        orders=sum(c["committed"]+c["partial"] for c in counts.values())+background["committed"],
        median_success_s=success_times,
        background=dict(background), concurrent_single_holds=overlap,
        receipts=len(db["receipts"]), openings=sum(len(v["versions"]) for v in db["authority"].values()),
        unsafe_restores=0, restricted_commits=0, retained=counts["split"]["partial"],
        median_retry_s=median(x["retry_s"] for x in attempts),
        median_split_s=median(x["split_s"] for x in attempts),
        full_within_window=sum(x["retry"]=="committed" and x["retry_s"]<=10 for x in attempts),
        alarms=db["alarm"], advice=results, single_holds=attempts)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    report = audit(load(path))
    report["source"] = path.name
    print(json.dumps(report, indent=2))
    path.with_suffix(".report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
