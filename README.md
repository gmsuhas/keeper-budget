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

## The ceiling

Fewer writes raise the rate one ensemble can carry. They do not remove the ceiling, because a Keeper commits on one leader. At a stated 5,000 writes per second, which sits between Altinity's August 2026 measurement of roughly 2,800 before the 26.6 dispatcher overhaul and about twice that after, the insert rate each shape can sustain is:

| Shape | Writes per insert | Inserts per second, one ensemble |
| --- | ---: | ---: |
| One table, dedup on | 4 | 1,250 |
| One table, six views | 28 | 178 |
| Fifty-five tables | 220 | 22 |

The 5,000 is an input in `fixtures/demand.json`, not a measurement of a cluster. Change it and the limits move with it.

## A second ensemble

Two ensembles commit on two leaders, so the budgets add, but only for work that can be separated. An insert that must stay ordered with another insert has to share an ensemble, so a workload is never split in half. Given replication at 4,200 writes per second, an S3Queue at 3,000, and Kafka at 1,600, one ensemble holds only the replication. The queue and the consumer offsets move together onto a second one, at 4,600 of its 5,000.

`src/agent.py` is what produces that plan. It reads the demand and returns one of three answers: keep, split, or unplaceable. Unplaceable means a single workload already exceeds one leader, which no number of ensembles fixes. The agent does not connect to a Keeper and cannot apply the plan. Repointing metadata and cutting over can corrupt replication state if it lands wrong, so a person does that part.

## Run

```sh
python3 -m unittest discover -s tests
python3 src/report.py
```

No ClickHouse binary is needed. The model is arithmetic over the published defaults and the stated budget.

## What this does not do

It does not measure a running Keeper. The four writes per destination are the replicated insert path (block number, part commit, log entry, dedup hash), not a trace of one server. It does not model merges, mutations, or fetches, which add their own Keeper writes on top. The 5,000 writes per second is a stated budget, not a benchmark. The placement packs workloads; it does not move them.
