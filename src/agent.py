"""Propose where each workload should sit. Never move one.

The agent reads the entries each workload holds and returns a plan: keep
everything where it is, split across more ensembles, or report that one
workload is too big for any single ensemble. It does not connect to a Keeper
and it cannot apply the plan. Moving a workload means repointing its metadata
and cutting over, which corrupts replication state if it lands wrong, so a
person does that part.
"""

from ceiling import ensembles_needed, pressure, split_entries


def propose(workloads, entry_limit):
    now = pressure(workloads, entry_limit)
    if not now["over"]:
        return {"action": "keep", "reason": "within one ensemble", "ensembles": 1, "overflow": []}
    try:
        count = ensembles_needed(workloads, entry_limit)
    except ValueError:
        return {
            "action": "unplaceable",
            "reason": "one workload holds more entries than one ensemble can",
            "ensembles": 1,
            "overflow": [item["name"] for item in workloads if item["kept_entries"] > entry_limit],
        }
    placed = split_entries(workloads, [entry_limit] * count)
    extra = count - 1
    return {
        "action": "split",
        "reason": f"needs {extra} more ensemble" + ("" if extra == 1 else "s"),
        "ensembles": count,
        "plan": placed["ensembles"],
        "overflow": placed["overflow"],
    }
