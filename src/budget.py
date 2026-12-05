"""Keeper cost of a replicated insert.

The part commit is one round trip. ClickHouse builds every operation for the
part into a single batch and sends it with one multi() call, annotated
"1 RTT" in ReplicatedMergeTreeSink. Counting the operations inside that batch
overstates the load, because the leader commits the batch once.

What grows in Keeper is the dedup record. Each destination keeps one hash per
insert, in a single deduplication_hashes directory. The cleanup thread lists
that directory and drops the oldest entries once the count passes
replicated_deduplication_window or the age passes
replicated_deduplication_window_seconds. The window is one cap for the whole
directory, not one per partition: writing across more partitions does not
raise the number of hashes kept, it only changes which inserts are remembered.

The defaults were read from the ClickHouse source on 2026-12-04.
replicated_deduplication_window moved from 1000 to 10000 in 25.9.
deduplicate_insert and deduplicate_blocks_in_dependent_materialized_views both
default to on since 26.2.
"""

WINDOW_OLD = 1000
WINDOW_NEW = 10000


def destinations(tables, views, dedup_on_views):
    """How many replicated tables receive a hash for one inserted block.

    A block is one insert statement. The number of rows in it does not matter.
    """
    if tables < 1:
        raise ValueError("tables must be at least 1")
    if views < 0:
        raise ValueError("views cannot be negative")
    if dedup_on_views:
        return tables + tables * views
    return tables


def kept_entries(tables, views, dedup_on_views, window):
    """Dedup hashes held at steady state, once cleanup has run.

    One hash per inserted block per destination, capped at `window` for the
    whole destination. A block is one insert statement, however many rows it
    carries: a thousand rows in one statement leave one hash. The cap is not
    per partition. Dedup off for views means those views hold no hashes.

    The cap is not applied at insert time. Entries accumulate with no ceiling
    until the cleanup thread runs, and only then drop back to the window. The
    thread waits cleanup_delay_period seconds between passes, 30 by default,
    plus up to cleanup_delay_period_random_add (10) of jitter, and it backs
    off toward max_cleanup_delay_period (300) when a pass removes little.
    Those three defaults are from MergeTreeSettings.cpp, read 2026-12-04.
    See peak_entries for the overrun.
    """
    if window < 0:
        raise ValueError("window cannot be negative")
    return destinations(tables, views, dedup_on_views) * window


def peak_entries(tables, views, dedup_on_views, window, inserted):
    """Hashes held before the cleanup thread catches up.

    Each inserted block adds one hash per destination and nothing removes it
    until cleanup runs. A burst past the window is held in full for that long.
    Once cleanup runs the count falls back to kept_entries.
    """
    if inserted < 0:
        raise ValueError("inserted cannot be negative")
    return destinations(tables, views, dedup_on_views) * max(window, inserted)


def steady(case, dedup_on_views, window):
    tables = case["tables"]
    views = case["views"]
    return {
        "name": case["name"],
        "destinations": destinations(tables, views, dedup_on_views),
        "kept_entries": kept_entries(tables, views, dedup_on_views, window),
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
