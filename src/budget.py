"""Keeper cost of a replicated insert.

The part commit is one round trip. ClickHouse builds every operation for the
part into a single batch and sends it with one multi() call, annotated
"1 RTT" in ReplicatedMergeTreeSink. Counting the operations inside that batch
overstates the load, because the leader commits the batch once.

What grows in Keeper is the dedup record. Each destination keeps one hash per
insert, and the cleanup thread drops the oldest once the count passes
replicated_deduplication_window or the age passes
replicated_deduplication_window_seconds. The window is counted per partition,
so a table written across many partitions keeps that many windows at once.

The defaults were read from the ClickHouse source on 2026-12-04.
replicated_deduplication_window moved from 1000 to 10000 in 25.9.
deduplicate_insert and deduplicate_blocks_in_dependent_materialized_views both
default to on since 26.2.
"""

WINDOW_OLD = 1000
WINDOW_NEW = 10000


def destinations(tables, views, dedup_on_views):
    """How many replicated tables receive a hash for one insert."""
    if tables < 1:
        raise ValueError("tables must be at least 1")
    if views < 0:
        raise ValueError("views cannot be negative")
    if dedup_on_views:
        return tables + tables * views
    return tables


def kept_entries(tables, views, dedup_on_views, window, partitions=1):
    """Dedup hashes held at steady state.

    One hash per insert per destination, capped at `window` per partition.
    Dedup off for views means those views hold no hashes.
    """
    if window < 0:
        raise ValueError("window cannot be negative")
    if partitions < 1:
        raise ValueError("partitions must be at least 1")
    return destinations(tables, views, dedup_on_views) * window * partitions


def steady(case, dedup_on_views, window):
    tables = case["tables"]
    views = case["views"]
    partitions = case.get("partitions", 1)
    return {
        "name": case["name"],
        "destinations": destinations(tables, views, dedup_on_views),
        "partitions": partitions,
        "kept_entries": kept_entries(tables, views, dedup_on_views, window, partitions),
    }


def compare(case):
    """Old defaults against current defaults, for one case."""
    before = steady(case, dedup_on_views=False, window=WINDOW_OLD)
    after = steady(case, dedup_on_views=True, window=WINDOW_NEW)
    base = before["kept_entries"]
    return {
        "before": before,
        "after": after,
        "kept_ratio": None if base == 0 else round(after["kept_entries"] / base, 2),
    }
