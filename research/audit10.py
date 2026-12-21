"""Paired integration fixtures. Inject changes at RPC boundaries, never inside the policy."""
import json
import tempfile
from pathlib import Path
from contextlib import ExitStack

from phase10 import Service, checkout, recover
from policy import A, B, C, ledger
from phase5 import D

E = (5, "docs", 3, "block")
F = (6, "docs", 3, "release")

# Each tuple labels eligibility at the end of successive scheduled intervals.
CASES = {
    "clean": (True, True),
    "block_race": (False, False),
    "clear_race": (True, True),
    "two_clear_races": (True, True),
    "second_block": (False, False),
    "revoked_before_checkout": (False, False),
    "old_messages_after_reapproval": (True, False, True),
    "authority_offline": (True, True),
    "authority_lost_after_prepare": (True, True),
    "commerce_offline": (True, True),
    "admission_outage": (True, True),
    "crash_before_commit": (True, True),
    "crash_after_commit": (True, True),
    "duplicate_release": (True, True),
    "independent_hold": (False, True),
    "sequence_gap": (False, False),
    "conflict": (False, False),
}


def trial(name, budget):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        def service(role):
            obj = Service(Path(tmp), role)
            stack.callback(obj.stop)
            return obj

        source, shop = service("authority"), service("commerce")

        def append(*events, expected="recorded"):
            result = source.call("append", *events)
            assert result == expected
        append(A, B)
        trace = []
        previous = 0
        for tick, eligible in enumerate(CASES[name]):
            if tick == 0:
                if name == "authority_offline":
                    source.stop()
                if name == "commerce_offline":
                    shop.stop()
            elif name == "old_messages_after_reapproval":
                append(C if tick == 1 else D)
            elif name == "independent_hold":
                append((4, "safety", 1, "release"))

            def race(n):
                if tick:
                    return
                if n == 0:
                    if name == "block_race":
                        append(C)
                    elif name in ("clear_race","two_clear_races","second_block"):
                        append(C,D)
                    elif name == "independent_hold":
                        append((3, "safety", 1, "block"))
                    elif name == "authority_lost_after_prepare":
                        source.stop()
                    elif name == "duplicate_release":
                        append(B)
                elif name == "two_clear_races":
                    append(E,F)
                elif name == "second_block":
                    append(E)

            crash = {"crash_before_commit":"before","crash_after_commit":"after"}.get(name)
            start = source.calls + shop.calls
            actions = recover(source, shop, budget, race, crash if not tick else None)
            calls = source.calls + shop.calls - start
            if not tick and name in ("two_clear_races","second_block") and not budget:
                # Same source updates even when the baseline skips a second read.
                race(1)
            if not tick:
                if name == "revoked_before_checkout":
                    append(C)
                elif name == "admission_outage":
                    source.stop()
                elif name == "sequence_gap":
                    append(D, expected="review")
                elif name == "conflict":
                    append((2,"docs",2,"release"), expected="review")
            if name == "old_messages_after_reapproval" and tick:
                assert source.call("activate",2) == "stale"
                if tick == 2:
                    assert shop.call("prepare",2) == "stale"
                    assert source.call("checkout",2) is False
            admitted = checkout(source, shop)
            for obj in (source, shop):
                if not obj.worker.is_alive():
                    if not tick and crash and obj is source:
                        assert obj.worker.exitcode == (71 if crash == "before" else 72)
                    obj.start()
            state = source.call("inspect")
            assert state is not None
            assert (not state["quarantine"] and ledger(state["events"],False)=="restore") == eligible
            assert not admitted or eligible
            assert not state["active"] or (eligible and state["active"] == len(state["events"]))
            assert state["admissions"] == sum(t["admitted"] for t in trace)+int(admitted)
            # A valid earlier activation can be revoked before checkout in the same tick.
            assert state["opens"] - previous in (0,1)
            previous = state["opens"]
            trace.append(dict(eligible=eligible, actions=actions, admitted=admitted,
                              recovery_calls=calls, state=state))
        assert trace[-1]["admitted"] == CASES[name][-1]
        return trace


def audit(rows):
    summaries = []
    for budget in (0,1):
        group = [r for r in rows if r["budget"]==budget]
        assert [r["case"] for r in group] == list(CASES)
        flat = []
        for r in group:
            name = r["case"]
            trace = r["trace"]
            assert [t["eligible"] for t in trace] == list(CASES[name])
            assert trace[-1]["admitted"] == CASES[name][-1]
            if name.startswith("crash"):
                assert trace[0]["actions"] == ["unknown"]
                assert trace[0]["state"]["opens"] == int(name == "crash_after_commit")
                assert trace[-1]["state"]["opens"] == 1
            if name == "clear_race":
                assert trace[0]["admitted"] == bool(budget)
            if name == "second_block" and budget:
                assert trace[0]["actions"] == ["stale","stale"]
            flat.extend(trace)
        unsafe = 0
        for row in group:
            state = row["trace"][-1]["state"]
            assert len(state["versions"]) == state["opens"]
            for v in state["versions"]:
                unsafe += ledger([tuple(e) for e in state["events"][:v]],False) != "restore"
        assert not unsafe
        summary = dict(unsafe_restores=unsafe,budget=budget, trials=len(group), intervals=len(flat),
                       denied_eligible=sum(t["eligible"] and not t["admitted"] for t in flat),
                       unsafe_admissions=sum(t["admitted"] and not t["eligible"] for t in flat),
                       calls=sum(t["recovery_calls"] for t in flat))
        assert not summary["unsafe_admissions"]
        summaries.append(summary)
    return summaries


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows = []
    for name in CASES:
        for budget in (0,1):
            trace = trial(name,budget)
            rows.append(dict(case=name,budget=budget,trace=trace))
        assert [t["state"]["events"] for t in rows[-1]["trace"]] == [
            t["state"]["events"] for t in rows[-2]["trace"]]
        print(name, "passed", flush=True)
    print(audit(rows))
    Path(__file__).with_name("phase10-local.jsonl").write_text(
        "".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")

