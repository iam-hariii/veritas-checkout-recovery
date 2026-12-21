"""Offline matched-group replay. No production decision or checkout writes."""
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
import json

import audit30
from phase30 import Policy

ROOT = Path(__file__).resolve().parent
SOURCES = ("saleor30-verified-fc4bae376e.jsonl", "saleor32-verified-f92fedc053.jsonl")


def score(rows):
    totals = audit30.summarize(rows)
    return {key: totals[key] for key in ("carts", "orders", "on_time", "abandoned",
                                        "on_time_value", "eventual_value")}


def improves(candidate, baseline):
    return (candidate["carts"] == baseline["carts"]
            and candidate["orders"] >= baseline["orders"]
            and candidate["abandoned"] <= baseline["abandoned"]
            and candidate["on_time"] > baseline["on_time"]
            and all(candidate[key][share] >= value
                    for key in ("eventual_value", "on_time_value")
                    for share, value in baseline[key].items()))


def compare(rows, policy):
    groups = {i: [] for i in range(2, len(policy.plans))}
    for row in rows:
        groups[row["group"]].append(row)
    pairs = []
    for i in range(2, len(policy.plans), 2):
        plan = policy.plans[i]
        assert plan == policy.plans[i+1]
        pair = {}
        for j in (i, i+1):
            assert sorted(r["arm"] for r in groups[j]) == sorted(policy.TIMED)
            assert all((r["scenario"], r["delay"], r["limit_s"]) ==
                       (plan[1], plan[3], plan[4]) for r in groups[j])
            pair[policy.modes[j]] = groups[j]
        assert set(pair) == {"control", "limited"}
        pairs.append((plan[-1], pair))

    def replay(bits):
        chosen = [row for bit, (_, pair) in zip(bits, pairs, strict=True)
                  for row in pair["limited" if bit else "control"]]
        return score(chosen)

    strategies = []
    for bits in product((False, True), repeat=len(policy.LIMITS)):
        limits = [p for p, use in zip(policy.LIMITS, bits, strict=True) if use]
        result = replay([limit in limits for limit, _ in pairs])
        baseline = strategies[0]["result"] if strategies else result
        strategies.append(dict(limited_at_seconds=limits, result=result,
                               qualifies=improves(result, baseline)))

    # Optimistic diagnostic only. This search sees both outcomes of every pair.
    options = product((False, True), repeat=len(pairs))
    winners = []
    for bits in options:
        candidate = replay(bits)
        if improves(candidate, baseline):
            winners.append((candidate, [2+2*i for i, use in enumerate(bits) if use]))
    best = max(winners, key=lambda w: (w[0]["on_time"], w[0]["orders"], -len(w[1])),
               default=None)
    return dict(deadline_rules=strategies, hindsight_combinations=2**len(pairs),
                hindsight_qualifying=len(winners), hindsight_best=best and
                dict(result=best[0], limited_pair_starts=best[1]))


def run():
    if not __debug__:
        raise RuntimeError("Replay requires assertions")
    results = {}
    for scale, name in enumerate(SOURCES):
        with redirect_stdout(StringIO()):
            checked = audit30.audit(audit30.load(ROOT/name), scale=bool(scale))
        replay = compare(checked["rows"], Policy(bool(scale)))
        for index, mode in ((0,"control"),(-1,"limited")):
            totals = replay["deadline_rules"][index]["result"]
            assert all(checked["comparison"][mode][k] == v for k,v in totals.items())
        results[name] = dict(replay, unsafe_restores=checked["unsafe_restores"],
                             restricted_commits=checked["restricted_commits"])
    return results


if __name__ == "__main__":
    results = run()
    (ROOT/"phase34-report.json").write_text(json.dumps(results, indent=2)+"\n", encoding="ascii")
    for name, result in results.items():
        print(name, sum(r["qualifies"] for r in result["deadline_rules"]),
              result["hindsight_qualifying"], result["hindsight_best"])
