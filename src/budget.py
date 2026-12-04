"""Keeper request budget for replicated inserts.

A replicated insert pays a fixed number of Keeper writes, plus one dedup entry
per destination when dedup is on. A chained materialized view is another
destination. The dedup window is how many of those entries Keeper keeps per
destination, so it is also the steady-state size of that directory.

The constants come from the ClickHouse source on 2026-12-04:
replicated_deduplication_window moved from 1000 to 10000 in 25.9, and
deduplicate_insert and deduplicate_blocks_in_dependent_materialized_views both
default to on since 26.2.
"""

WRITES_PER_DESTINATION = 3
DEDUP_ENTRY_PER_DESTINATION = 1

WINDOW_OLD = 1000
WINDOW_NEW = 10000


def destinations(tables, views, dedup_on_views):
    if tables < 1:
        raise ValueError("tables must be at least 1")
    if views < 0:
        raise ValueError("views cannot be negative")
    if dedup_on_views:
        return tables + tables * views
    return tables


def writes_per_insert(tables, views, dedup_on_views):
    count = destinations(tables, views, dedup_on_views)
    return count * WRITES_PER_DESTINATION + count * DEDUP_ENTRY_PER_DESTINATION


def kept_entries(tables, views, dedup_on_views, window):
    if window < 0:
        raise ValueError("window cannot be negative")
    if not dedup_on_views and views:
        # Dedup off for views means no entries are kept for them.
        return tables * window
    return destinations(tables, views, dedup_on_views) * window


def steady(case, dedup_on_views, window):
    tables = case["tables"]
    views = case["views"]
    rate = case["inserts_per_second"]
    per_insert = writes_per_insert(tables, views, dedup_on_views)
    return {
        "name": case["name"],
        "destinations": destinations(tables, views, dedup_on_views),
        "writes_per_insert": per_insert,
        "writes_per_second": per_insert * rate,
        "kept_entries": kept_entries(tables, views, dedup_on_views, window),
    }


def compare(case):
    """Old defaults against current defaults, for one case."""
    before = steady(case, dedup_on_views=False, window=WINDOW_OLD)
    after = steady(case, dedup_on_views=True, window=WINDOW_NEW)
    return {"before": before, "after": after, "ratio": _ratio(before, after)}


def _ratio(before, after):
    out = {}
    for key in ("writes_per_insert", "writes_per_second", "kept_entries"):
        base = before[key]
        out[key] = None if base == 0 else round(after[key] / base, 2)
    return out
