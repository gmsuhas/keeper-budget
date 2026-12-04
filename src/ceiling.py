"""Where one Keeper ensemble runs out, and what a second one buys.

A Keeper commits on one leader, so its write budget is a single number no
matter how many nodes the ensemble has. A second ensemble commits on its own
leader, so the two budgets add. They only add if the work can be split: an
insert that has to land in order with another insert must share an ensemble.

The budget itself is an input, not a measurement. Altinity's keeper-bench
comparison in August 2026 put Keeper near 2,800 requests per second before the
26.6 dispatcher overhaul and about twice that after. This model uses the
figure you pass in.
"""


def load(workloads):
    return sum(item["writes_per_second"] for item in workloads)


def headroom(workloads, budget):
    if budget <= 0:
        raise ValueError("budget must be positive")
    used = load(workloads)
    return {
        "budget": budget,
        "used": used,
        "free": budget - used,
        "over": used > budget,
    }


def breakeven(writes_per_insert, budget):
    """The most inserts per second one ensemble can commit for this cost."""
    if writes_per_insert < 1:
        raise ValueError("writes_per_insert must be at least 1")
    if budget <= 0:
        raise ValueError("budget must be positive")
    return budget // writes_per_insert


def split(workloads, budgets):
    """Pack workloads onto ensembles, largest first, without crossing a budget.

    Returns the assignment, or the workloads that fit nowhere. A workload is
    never cut in half: its writes stay on one leader because their order has
    to.
    """
    if not budgets or any(b <= 0 for b in budgets):
        raise ValueError("every budget must be positive")
    remaining = list(budgets)
    placed = [[] for _ in budgets]
    overflow = []
    ordered = sorted(workloads, key=lambda item: item["writes_per_second"], reverse=True)
    for item in ordered:
        home = _first_fit(remaining, item["writes_per_second"])
        if home is None:
            overflow.append(item["name"])
            continue
        remaining[home] -= item["writes_per_second"]
        placed[home].append(item["name"])
    return {
        "ensembles": [
            {"names": names, "used": budgets[index] - remaining[index], "budget": budgets[index]}
            for index, names in enumerate(placed)
        ],
        "overflow": overflow,
    }


def _first_fit(remaining, need):
    for index, free in enumerate(remaining):
        if free >= need:
            return index
    return None


def added_ensembles(workloads, budget):
    """How many extra ensembles it takes before nothing overflows."""
    if budget <= 0:
        raise ValueError("budget must be positive")
    widest = max((item["writes_per_second"] for item in workloads), default=0)
    if widest > budget:
        raise ValueError("a workload wider than one ensemble cannot be placed")
    count = 1
    while split(workloads, [budget] * count)["overflow"]:
        count += 1
        if count > len(workloads):
            break
    return count - 1
