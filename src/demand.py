"""Turn Keeper request rows into the workloads the placement model reads.

system.zookeeper_log records one row per request, with the query that caused
it and the path it touched. A workload here is the table path at the top of
the tree, and its cost is how many of its requests were the ones that commit:
Multi, Create, Set, Remove. Reads are free relative to the leader's fsync, so
they are counted but they do not decide placement.

The output is the list propose() already accepts. Nothing here connects to a
server. The caller passes the rows.
"""

COMMITS = {"Multi", "Create", "Set", "Remove"}


def workload_of(path):
    """The table a Keeper path belongs to.

    Replicated table metadata lives under /clickhouse/tables/<uuid>/..., and a
    queue under its own prefix. The first two non-empty segments name the
    workload. Anything shorter is shared coordination and stays unassigned.
    """
    parts = [segment for segment in path.split("/") if segment]
    if len(parts) < 2:
        return None
    return "/".join(parts[:2])


def collect(rows):
    """Aggregate request rows into workloads ordered by commit count."""
    grouped = {}
    for row in rows:
        name = workload_of(row.get("path", ""))
        if name is None:
            continue
        entry = grouped.setdefault(name, {"name": name, "requests": 0, "commits": 0})
        entry["requests"] += 1
        if row.get("op") in COMMITS:
            entry["commits"] += 1
    return sorted(grouped.values(), key=lambda item: item["commits"], reverse=True)


def as_workloads(rows):
    """The shape propose() expects: one entry count per workload.

    The commit count stands in for entries held. It is the demand the log can
    actually show; the steady-state entry count needs the cleanup window,
    which the log does not carry.
    """
    return [{"name": item["name"], "kept_entries": item["commits"]} for item in collect(rows)]
