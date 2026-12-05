# keeper-budget

How many dedup entries a replicated insert leaves in ClickHouse Keeper, and what the two default changes since 25.9 did to that number.

Keeper is a Raft log. Every write is appended on the leader and fsynced before it commits, so the leader's single core and single disk are the ceiling. Adding Keeper nodes adds fault tolerance, not throughput. The commit of one part is a single round trip: ClickHouse batches every operation and sends one `multi()`, marked `1 RTT` in `ReplicatedMergeTreeSink`. The write rate is not what grows. The dedup record is.

## The model

Each destination keeps one hash per inserted block, in one `deduplication_hashes` directory. A block is one insert statement, however many rows it carries, so a thousand rows sent together leave one hash. The cleanup thread lists that directory and drops the oldest entries past `replicated_deduplication_window`. The cap is flat: writing across more partitions does not raise it, it only changes which inserts are still remembered. A chained materialized view is another destination when dedup is on for views.

The cap is applied late. Nothing removes a hash at insert time, so a burst holds one entry per block per destination with no ceiling at all until the cleanup thread runs. That thread waits `cleanup_delay_period` between passes, 30 seconds by default, plus up to 10 seconds of jitter, and it backs off toward `max_cleanup_delay_period` (300 seconds) when a pass removes little. The window is the steady state, not the peak, and the peak can outlive the window by minutes.

```text
destinations = tables                       (view dedup off)
             = tables + tables * views      (view dedup on)
kept entries = destinations * window    (one hash per block)
```

The defaults were read from the ClickHouse source on 2026-12-04:

| Setting | Was | Is | Since |
| --- | ---: | ---: | --- |
| `replicated_deduplication_window` | 1,000 | 10,000 | 25.9 |
| `deduplicate_insert` | `backward_compatible_choice` | `enable` | 26.2 |
| `deduplicate_blocks_in_dependent_materialized_views` | off | on | 26.2 |

`deduplicate_insert = enable` overrides `insert_deduplicate`. Setting `insert_deduplicate` to 0 does nothing while the new setting stays at its default.

## One insert, six views

| | Before 25.9 | Current default |
| --- | ---: | ---: |
| Destinations keeping a hash | 1 | 7 |
| Entries kept | 1,000 | 70,000 |

That is 70x the entries. It matches the incident published in April 2026, where a 25.4 to 26.2 upgrade took a three-node cluster to a Keeper with 1.1 million znodes and 2.8 second max latency. The fix was `deduplicate_insert = backward_compatible_choice`, view dedup off, and the window back to 1,000. The entry count only grows past one window by adding destinations, not by adding partitions.

## The ceiling

The part commit costs one round trip either way, so cutting entries does not make the leader faster. It keeps the log small enough that the leader's one fsync stays short. There is no published entry count where Keeper tips over. `fixtures/demand.json` states a cap of 500,000, a round number below the 1.1 million that was unstable in that incident, and the placement moves with it.

## A second ensemble

Two ensembles commit on two leaders, so their caps add, but only for work that can be separated. A workload stays whole, because its dedup hashes belong to its replication record. Given replication holding 420,000 entries, an S3Queue holding 300,000, and Kafka holding 160,000, one ensemble keeps the replication and a second takes the queue and the consumer offsets together.

`src/agent.py` produces that plan. It returns one of three answers: keep, split, or unplaceable. Unplaceable means one workload already holds more entries than a single ensemble can, which no number of ensembles fixes. The agent does not connect to a Keeper and cannot apply the plan. Repointing metadata and cutting over corrupts replication state if it lands wrong, so a person does that part.

## Measured

`measure/run.py` starts one ClickHouse server with an embedded Keeper, inserts one block per statement, and counts the children of every `deduplication_hashes` directory. Run against ClickHouse 26.12.1.1077 on 2026-12-04, with the window set to 20 and 70 inserts, each its own statement, sent over one connection so the burst finishes before the cleanup thread runs:

| Views | Predicted | Held before cleanup | Held after cleanup |
| --- | ---: | ---: | ---: |
| 0 | 20 | 70 | 20 |
| 1 | 40 | 140 | 40 |
| 3 | 80 | 280 | 80 |

The steady state matches the model: one window per destination. Before the cleanup thread ran, the count was one entry per insert, with nothing capping it. The overrun was gone at 45 seconds, and a second run that waited 90 seconds settled at the same numbers. The script waits 90, because the cleanup interval is 30 seconds plus up to 10 of jitter and a shorter wait can lose that race. `results/measured.json` is the 90 second run, written by the script.

```sh
python3 measure/run.py
```

It needs a ClickHouse binary and takes a few minutes, because it waits for the cleanup thread. `CLICKHOUSE=/path/to/clickhouse` overrides the default location.

## Run

```sh
python3 -m unittest discover -s tests
python3 src/report.py
```

Neither needs a ClickHouse binary. The model is arithmetic over the published defaults and the stated cap.

## What this does not do

The measurement covers dedup hashes only, not the replication log, block numbers, or queue offsets, which add entries of their own. It is one replica and one embedded Keeper, so it says nothing about how long cleanup takes when the leader is already busy. The 500,000 cap is stated, not measured. The placement packs workloads; it does not move them.
