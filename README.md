# keeper-budget

How many ClickHouse Keeper writes one replicated insert actually costs, and what the two default changes since 25.9 did to that number.

Keeper is a Raft log. Every write is appended on the leader and fsynced before it commits, so the leader's single core and single disk are the ceiling. Adding Keeper nodes adds fault tolerance, not throughput. The only ways through that ceiling are fewer writes per insert, or a second Keeper ensemble for the workload that is not replication.

## The model

A replicated insert does three Keeper writes for the part (allocate a block number, commit the part, advance the replication log), plus one dedup entry when dedup is on. A chained materialized view is a second destination, and it pays the same four writes when dedup is on for views.

```text
destinations   = tables                          (view dedup off)
               = tables + tables * views         (view dedup on)
writes/insert  = destinations * 4
kept entries   = destinations * dedup window
```

The constants are the current ClickHouse defaults, read from source on 2026-12-04:

| Setting | Was | Is | Since |
| --- | ---: | ---: | --- |
| `replicated_deduplication_window` | 1,000 | 10,000 | 25.9 |
| `deduplicate_insert` | `backward_compatible_choice` | `enable` | 26.2 |
| `deduplicate_blocks_in_dependent_materialized_views` | off | on | 26.2 |

`deduplicate_insert = enable` overrides `insert_deduplicate`. Setting `insert_deduplicate` to 0 does nothing while the new setting stays at its default.

## One insert, six views

| | Before 25.9 | Current default |
| --- | ---: | ---: |
| Destinations deduped | 1 | 7 |
| Keeper writes per insert | 4 | 28 |
| Dedup entries kept | 1,000 | 70,000 |

That is 7x the writes and 70x the entries kept. It matches the incident published in April 2026, where a 25.4 to 26.2 upgrade took a three-node cluster from stable to a Keeper with 1.1 million znodes and 2.8 second max latency, and the fix was `deduplicate_insert = backward_compatible_choice`, view dedup off, and the window back to 1,000.

## Run

```sh
python3 -m unittest discover -s tests
python3 src/report.py
```

No ClickHouse binary is needed. The model is arithmetic over the published defaults.

## What this does not do

It does not measure a running Keeper. The four writes per destination are the replicated insert path (block number, part commit, log entry, dedup hash), not a trace of one server. It does not model merges, mutations, or fetches, which add their own Keeper writes on top. It does not size a Keeper node.
