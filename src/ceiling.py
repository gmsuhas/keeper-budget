"""When the entries kept for dedup outgrow one Keeper.

The commit of a part is one round trip, so the write rate barely moves.
What accumulates is the dedup record: one hash per insert per destination,
kept up to one window per partition. That is the number which, in the April
2026 incident, reached 1.1 million and brought max latency to 2.8 seconds.

There is no published entry count at which Keeper tips over. The threshold
below is stated, the way the write budget is stated, and it lives in the
fixture so it can be changed.
"""


def total_entries(workloads):
    return sum(item["kept_entries"] for item in workloads)


def pressure(workloads, entry_limit):
    if entry_limit <= 0:
        raise ValueError("entry_limit must be positive")
    held = total_entries(workloads)
    return {
        "limit": entry_limit,
        "held": held,
        "over": held > entry_limit,
    }


def split_entries(workloads, limits):
    """Pack workloads onto ensembles by entries held, largest first.

    A workload stays whole. Its dedup hashes are part of its replication
    record, so they move with it or not at all.
    """
    if not limits or any(limit <= 0 for limit in limits):
        raise ValueError("every limit must be positive")
    remaining = list(limits)
    placed = [[] for _ in limits]
    overflow = []
    ordered = sorted(workloads, key=lambda item: item["kept_entries"], reverse=True)
    for item in ordered:
        home = next((i for i, free in enumerate(remaining) if free >= item["kept_entries"]), None)
        if home is None:
            overflow.append(item["name"])
            continue
        remaining[home] -= item["kept_entries"]
        placed[home].append(item["name"])
    return {
        "ensembles": [
            {"names": names, "held": limits[i] - remaining[i], "limit": limits[i]}
            for i, names in enumerate(placed)
        ],
        "overflow": overflow,
    }


def ensembles_needed(workloads, entry_limit):
    """How many ensembles it takes before nothing overflows."""
    if entry_limit <= 0:
        raise ValueError("entry_limit must be positive")
    widest = max((item["kept_entries"] for item in workloads), default=0)
    if widest > entry_limit:
        raise ValueError("a workload wider than one ensemble cannot be placed")
    count = 1
    while split_entries(workloads, [entry_limit] * count)["overflow"]:
        count += 1
        if count > len(workloads):
            break
    return count
