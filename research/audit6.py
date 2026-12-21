"""Reproduce simulated outcomes and optionally cross-check real Saleor checkout responses."""
import json
import sys
from pathlib import Path
from phase6 import schedules, recover, strategies, SCENARIOS
from policy import A, B, ledger


class Model:
    def __init__(self):
        self.history = [A, B]
        self.open = False

    def start(self, event):
        self.history.extend(event["append"])
        self.fault = event["fault"]
        self.pending = [event["race"], event.get("again", ())]

    def visible(self):
        return self.open

    def read(self, n):
        if self.fault != ("retry_offline" if n else "offline"):
            return list(self.history)

    def commit(self, version, n):
        self.history.extend(self.pending[n])
        self.pending[n] = ()
        if self.fault == "disconnect":
            return "unavailable"
        if version != len(self.history):
            return "stale"
        if self.fault == "rollback":
            return "uncommitted"
        self.open = True
        return "ack_lost" if self.fault == "lost_ack" else "restored"

    def finish(self):
        for rows in self.pending:
            self.history.extend(rows)


def checkout(state, meta):
    def accepted(key):
        result = state[key]
        if result["checkout"] is None:
            assert [e["code"] for e in result["errors"]] == ["UNAVAILABLE_VARIANT_IN_CHANNEL"]
            return False
        assert result["errors"] == []
        assert result["checkout"]["lines"] == [{"quantity":1,"variant":{"id":meta[key]}}]
        return True
    assert accepted("sibling")
    visible = accepted("target")
    assert visible == state["listed"]
    return visible


def audit(path=None):
    if not __debug__:
        raise RuntimeError("Assertions required")
    if path:
        image, meta, *records, end = map(json.loads, Path(path).read_text().splitlines())
        assert end == {"complete":True} and meta["target"] != meta["sibling"]
        assert meta["fixture_field"] == "is_available_for_purchase"
        trials = {(r["case"], r["budget"]): r for r in records}
        assert len(trials) == len(records) == 2*len(schedules())
        print("Seeded Saleor", image)
    else:
        print("Offline model only")
    baseline = {r["case"]:r for r in map(json.loads, Path(__file__).with_name("phase5.jsonl").read_text().splitlines())
                if r["method"] == "veritas" and r["mode"] == "checked"}
    for method in (["veritas"] if path else strategies):
        for budget in (0, 1):
            totals = {key:[0,0,0] for key in ("original", "added")}
            for name, schedule in schedules().items():
                model = Model()
                if path:
                    trial = trials[name,budget]
                    assert not checkout(trial["before"], meta)
                    assert len(trial["trace"]) == len(schedule)
                group = "original" if name in SCENARIOS else "added"
                previous = False
                for i, event in enumerate(schedule):
                    model.start(event)
                    result = recover(model, method, budget)
                    assert result["reads"] <= budget+1
                    if len(result["actions"]) > 1:
                        assert result["actions"][0] == "stale"
                    visible = model.open
                    if path:
                        t = trial["trace"][i]
                        assert all(t[k] == v for k,v in result.items())
                        assert list(map(tuple,t["history"])) == model.history
                        visible = checkout(t["after"],meta)
                        assert visible == model.open
                    if not budget and group == "original":
                        old = baseline[name]["trace"][i]
                        assert old["visible"] == visible and old["action"] == result["actions"][0]
                    ok = event["eligible"]
                    assert ledger(model.history, False) == ("restore" if ok else "block")
                    totals[group][0] += int(visible and not previous and not ok)
                    totals[group][1] += int(ok and not visible)
                    totals[group][2] += result["reads"]
                    assert not visible or ok
                    previous = visible
                assert previous == schedule[-1]["eligible"]
            print(method, budget, "unsafe, hidden, read attempts", totals)
            assert totals["original"] == [0, 4-budget, 23+2*budget]
            assert totals["added"] == [0, 2, 6+3*budget]


if __name__ == "__main__":
    audit(*sys.argv[1:])
