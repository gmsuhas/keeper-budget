"""Propose where each workload should sit. Never move one.

The agent reads the same numbers the ceiling model uses and returns a plan:
which workloads stay, which move to a new ensemble, and which fit nowhere
because one workload already exceeds a single leader. It does not connect to
a Keeper, and it has no way to apply the plan. Moving a workload means
repointing its metadata and cutting over, which can corrupt replication state
if it lands wrong, so a person does that part.
"""

from ceiling import added_ensembles, headroom, split


def propose(workloads, budget):
    """A plan for the workloads, given one ensemble's write budget."""
    now = headroom(workloads, budget)
    if not now["over"]:
        return {
            "action": "keep",
            "reason": "within one ensemble",
            "ensembles": 1,
            "overflow": [],
        }
    try:
        extra = added_ensembles(workloads, budget)
    except ValueError:
        return {
            "action": "unplaceable",
            "reason": "one workload exceeds a single ensemble on its own",
            "ensembles": 1,
            "overflow": [item["name"] for item in workloads if item["writes_per_second"] > budget],
        }
    placed = split(workloads, [budget] * (1 + extra))
    return {
        "action": "split",
        "reason": f"needs {extra} more ensemble" + ("" if extra == 1 else "s"),
        "ensembles": 1 + extra,
        "plan": placed["ensembles"],
        "overflow": placed["overflow"],
    }
