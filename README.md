# keeper-budget

How many dedup entries a replicated insert leaves in ClickHouse Keeper, and what the two default changes since 25.9 did to that number.

Keeper is a Raft log. Every write is appended on the leader and fsynced before it commits, so the leader's single core and single disk are the ceiling. Adding Keeper nodes adds fault tolerance, not throughput. The commit of one part is a single round trip: ClickHouse batches every operation and sends one `multi()`, marked `1 RTT` in `ReplicatedMergeTreeSink`. The write rate is not what grows. The dedup record is.

## The model

Each destination keeps one hash per insert. The cleanup thread drops the oldest once the count passes `replicated_deduplication_window`, and it counts that window per partition. A chained materialized view is another destination when dedup is on for views.

```text
destinations = tables                       (view dedup off)
             = tables + tables * views      (view dedup on)
kept entries = destinations * window * partitions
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
| Entries kept, one partition | 1,000 | 70,000 |
| Entries kept, 30 partitions | 30,000 | 2,100,000 |

That is 70x the entries. It matches the incident published in April 2026, where a 25.4 to 26.2 upgrade took a three-node cluster to a Keeper with 1.1 million znodes and 2.8 second max latency. The fix was `deduplicate_insert = backward_compatible_choice`, view dedup off, and the window back to 1,000. The partition term is the one that hides: the same pipeline across 30 daily partitions holds 2.1 million entries, past the point where that cluster was already unstable.

## The ceiling

The part commit costs one round trip either way, so cutting entries does not make the leader faster. It keeps the log small enough that the leader's one fsync stays short. There is no published entry count where Keeper tips over. `fixtures/demand.json` states a cap of 500,000, a round number below the 1.1 million that was unstable in that incident, and the placement moves with it.

## A second ensemble

Two ensembles commit on two leaders, so their caps add, but only for work that can be separated. A workload stays whole, because its dedup hashes belong to its replication record. Given replication holding 420,000 entries, an S3Queue holding 300,000, and Kafka holding 160,000, one ensemble keeps the replication and a second takes the queue and the consumer offsets together.

`src/agent.py` produces that plan. It returns one of three answers: keep, split, or unplaceable. Unplaceable means one workload already holds more entries than a single ensemble can, which no number of ensembles fixes. The agent does not connect to a Keeper and cannot apply the plan. Repointing metadata and cutting over corrupts replication state if it lands wrong, so a person does that part.

## Run

```sh
python3 -m unittest discover -s tests
python3 src/report.py
```

No ClickHouse binary is needed. The model is arithmetic over the published defaults and the stated cap.

## What this does not do

It does not measure a running Keeper. The entry count covers dedup hashes only, not the replication log, block numbers, or queue offsets, which add entries of their own. The 500,000 cap is stated, not measured. The placement packs workloads; it does not move them.
