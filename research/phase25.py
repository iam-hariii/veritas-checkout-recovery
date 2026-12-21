"""Advisory-only recheck for a flexible buyer with one newly held line."""
SECOND = 10**9
CHECKPOINT = 4 * SECOND
WINDOW = 10 * SECOND


def advise(initial, observed, age_ns, *, current=False, preference="ask"):
    """No knowledge of the release schedule, outcome or payment authority."""
    if current is not True or type(age_ns) is not int or not 0 <= age_ns < WINDOW:
        return "refresh"
    if not isinstance(initial, dict) or not isinstance(observed, dict):
        return "refresh"
    if set(initial) != {"A","B"} or set(observed) != set(initial):
        return "refresh"
    for state in (*initial.values(), *observed.values()):
        if (not isinstance(state,(tuple,list)) or len(state) != 3
                or type(state[0]) is not int or state[0] <= 0
                or type(state[1]) is not bool or state[2] is not False):
            return "refresh"
    held = [k for k in initial if not initial[k][1]]
    if len(held) != 1:
        return "choice"
    k, = held
    for other in initial:
        if other != k and tuple(initial[other]) != tuple(observed[other]):
            return "refresh"
    if observed[k][1]:
        return "full" if observed[k][0] == initial[k][0]+1 else "refresh"
    if observed[k][0] != initial[k][0]:
        return "refresh"
    if preference == "together":
        return "wait"
    if preference == "no_wait":
        return "split"
    if preference != "flexible":
        return "choice"
    return "wait" if age_ns < CHECKPOINT else "split"


def cases():
    # Mirror cart ordering and permute exposure without sending scenario labels to advise.
    from random import Random
    rows = [(profile, scenario, held, delay)
            for profile in ("AB","BA")
            for scenario,held,delay in (
                ("open","",0), ("both","AB",0), ("race","A",0),
                ("hold","A",0), ("hold","B",0),
                ("release","A",.5), ("release","B",1.5),
                ("release","A",5.5), ("release","B",7))]
    Random(25001).shuffle(rows)
    return rows
