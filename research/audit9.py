"""Deterministic simulated episodes. No elapsed time or live DB load inferred."""
import json
from pathlib import Path

from audit6 import Model
from phase6 import recover, schedules
from phase9 import RetryController
from policy import ledger

SCHEDULES = schedules()
CLEAR = "revision_changed_but_clear"
CHURN = "churn_clear"
DOWN = "retry_offline"
STREAMS = {
    "original": list(SCHEDULES),
    "stable": [CLEAR]*12,
    "churn": [CHURN]*12,
    "outage": [DOWN]*12,
    "alternating": [CHURN, CLEAR]*6,
    "burst_then_clear": [CHURN]*6 + [CLEAR]*6,
    "two_then_clear": [CHURN, CHURN, CLEAR]*4,
    "blocked": ["churn_block", "new_block_during_write"]*6,
}


def simulate(names, policy, delay):
    controller = RetryController(cooldown=1 if policy in ("skip1", "guarded") else 2,
                                 threshold=2 if policy == "guarded" else 1)
    trace = []
    for name in names:
        # New hidden episode on the same key. Only controller feedback persists.
        model = Model()
        for tick, event in enumerate(SCHEDULES[name]):
            model.start(event)
            if policy in ("skip1", "skip2", "guarded"):
                result = controller.run(model, delay)
            else:
                result = recover(model, "veritas", int(policy == "fixed"))
            eligible = event["eligible"]
            assert ledger(model.history, False) == ("restore" if eligible else "block")
            assert not model.open or eligible
            assert result["reads"] <= 2
            if len(result["actions"]) == 2:
                assert result["actions"][0] == "stale"
            trace.append(dict(name=name, tick=tick, **result, remaining=controller.remaining,
                              visible=model.open, eligible=eligible))
        assert model.open == SCHEDULES[name][-1]["eligible"]
    return dict(reads=sum(t["reads"] for t in trace),
                hidden=sum(t["eligible"] and not t["visible"] for t in trace),
                unsafe=sum(t["visible"] and not t["eligible"] for t in trace),
                trace=trace)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    print("Offline only. Cells show eligible hidden intervals / authority read attempts")
    policies = ("scheduled", "fixed", "skip1", "skip2", "guarded")
    print("stream", *policies)
    rows = []
    for group, names in STREAMS.items():
        cells = []
        for policy in policies:
            result = simulate(names, policy, 250)
            rows.append(dict(stream=group, policy=policy, delay_ms=250, **result))
            cells.append(str(result["hidden"])+"/"+str(result["reads"]))
            if policy not in ("scheduled", "fixed"):
                assert simulate(names, policy, 0) == simulate(names, "scheduled", 0)
                assert simulate(names, policy, 50) == result
        print(group, *cells)
    Path(__file__).with_name("phase9-simulated.jsonl").write_text(
        "".join(json.dumps(row)+"\n" for row in rows), encoding="utf8")


if __name__ == "__main__":
    main()
