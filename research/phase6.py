"""One immediate retry only after a confirmed version mismatch."""
from policy import strategies
from phase5 import SCENARIOS, step, C, D


def schedules():
    second = ((5, "docs", 3, "block"),)
    churn = second + ((6, "docs", 3, "release"),)
    first = dict(step(True, race=(C, D)))
    return {**SCENARIOS,
            "churn_clear": [dict(first, again=churn), step(True, 6)],
            "churn_block": [dict(first, eligible=False, again=second), step(False, 5)],
            "retry_offline": [dict(first, fault="retry_offline"), step(True, 4)]}


def recover(adapter, method, budget):
    if budget not in (0, 1):
        raise ValueError("Only zero or one retry is supported")
    reads = 0
    actions = []
    for n in range(budget + 1):
        if adapter.visible():
            actions.append("already_open")
            break
        reads += 1
        rows = adapter.read(n)
        if rows is None:
            actions.append("unavailable")
            break
        action = strategies[method](rows, False)
        if action == "restore":
            action = adapter.commit(rows[-1][0], n)
        actions.append(action)
        if action != "stale":
            break
    # Advance scheduled changes even when the comparator did not retry.
    adapter.finish()
    return dict(reads=reads, actions=actions)

