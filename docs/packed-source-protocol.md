# Registered comparison of source retention modes

This protocol freezes a new same-binary comparison **before measuring
the two source options**. It reuses a graph and queries examined during
the [earlier study](packed-clipped-evaluation.md). The predictions are
therefore follow-up predictions on previously observed inputs. They
cannot establish transfer to unseen workloads.

## Intervention and risks

The sole varying operator setting is `TL_PACKED_RETAIN_SOURCE`.

```mermaid
flowchart LR
  A[One physical snapshot] --> B[Same original scratch decision]
  B --> C[Off reads directly]
  B --> D[Spare pins before the read]
  B --> E[Commit reserves after validation]
  D --> F[Exact single candidate batch]
  E --> F
  C --> F
  F --> G[Same progressive targets]
  G --> H[Sorted ID count and digest]
```

Off reproduces the earlier combined reader. [Spare](packed-source-owners.md)
pins a mask during the read. [Commit](packed-source-commit.md) uses
the current candidate batch and up to 511 excluded IDs to publish
after a successful scan. Both use the same complete-owner replay rule.
A repeated source may avoid an application read at the expense of
persistent credit. A first pass pays publication costs. Near-empty
intersections may spend more time handling discarded bits than they
save on subsequent calls. Ineligible calls may incur an unsuccessful
lookup. The [earlier two-thread negative](packed-source-commit.md#interference-and-limits)
is kept separate from this serial panel.

## Scope

* Use the same external dictionary, 371,162 generated triples and
  independent sorted-ID oracle as the [physical archive](../bench/results/vldb-packed-clipped/physical.json.gz).
  The old archive, registration and per-file physical checksums must
  match. All queries are fixed two- or three-way POS tail intersections.
* At each of 11 and 64 MiB, run 24 repeated and 24 crossed sequences.
  Each sequence has a fresh native snapshot. Repeated means A equals B.
  Crossed alternates two different conjunctions, with reciprocal orders.
  A, B, A, B share one snapshot. Logical caches start fresh. The kernel
  page cache is uncontrolled.
* Use [the existing probe](../bench/vldb/packed_study/overlap_probe.rs)
  in one optimized binary from the registration commit. The Rust tree
  must equal `2f28ef37cccb7b67fa433cd17b4e0c2ee633a39f`.
  Retain the worker revision, executable digest, all status records,
  command flags and all checked replies.
* Use one low-priority worker at a time on a shared Darwin arm64 host.
  Require 15 GiB free at setup and every launch. Preserve the 20-second
  per-worker timeout. Do not replace failed jobs with successful retries.

## Schedule and accounting

There are 288 diagnostic processes, each executing four calls on a
fresh snapshot. Verify all 1,152 calls, including all 384 off controls
against the prior raw replies and traced events. Reconstruct scratch
and retained allocations from the trace in order. Validate shape,
single-batch sizing, full-prefix charge, directory capacity, accounting
after each debit or release, attempted owner count, excluded IDs and
staging capacity. Keep the original refusal path. Compare predicted
bytes, reads, cache hits, misses, evictions, grants, masks, frame work,
owner states and source/target credit with observations. Keep every
difference even when later explained.

Processing uses a disjoint set of 576 processes with both trace flags
absent. Each process handles 24 fresh snapshots, issuing either one
call per snapshot or four. There are 24 blocks per cache, panel,
policy and stage. Each sequence takes every position exactly once.
All six arm permutations occur four times in each cell. The eight
cache/panel/stage combinations rotate each block. Verify all 34,560
timed calls against the independent oracle, then compare direct versus
fallback choice, seeks and probes with the matching diagnostic.

Use nearest-rank p50, p95 and p99 of the call interval. The interval
includes exact prefix cardinalities, intersection or scalar fallback,
order checking and final SHA-256. It excludes snapshot open, dictionary
resolution, construction of the response line and process startup.
Divide calls by the sum of their intervals for the measured serial
rate. Each child CPU sample covers the entire process, including
startup, opening all snapshots, term resolution, output and exit. Use
the parent process's isolated child accounting. Do not derive a
per-phase CPU figure by subtracting stages.

Report signed differences for spare minus off, commit minus off and
commit minus spare. Match sequence, block, call position and stage.
Stratify call-level differences by the **forecast** for spare at that
position, covering capture, replay, explicit refusal and bypass. Report
both increases and decreases, ties and extreme differences. Use
paired whole-worker observations for CPU and summed call time.
No call-level independence or significance claim is planned. No
default, VM, SPARQL or HTTP decision follows from this storage study.

## Frozen physical predictions

Both source modes have the same predicted physical totals. Each row
contains 96 calls. Bytes are application POS payloads. The prediction
requires no extra scratch or target displacement. New credit is summed
additional source occupancy over all calls in byte-calls.

| Cache | Panel | Off B | Retained B | Off reads | Retained reads | New credit |
|---|---|---:|---:|---:|---:|---:|
| 11 MiB | Same | 2,447,047 | 2,433,160 | 7,642 | 7,633 | 8,352 |
| 11 MiB | Cross | 1,410,071 | 1,392,687 | 3,960 | 3,948 | 28,336 |
| 64 MiB | Same | 783,774 | 769,887 | 196 | 187 | 8,352 |
| 64 MiB | Cross | 868,990 | 851,606 | 292 | 280 | 28,336 |

Each same panel predicts nine replays and 2,088 additional resident
bytes at completion across 24 snapshots. Each cross panel predicts
12 replays and 8,096 resident bytes. Commit should reconstruct 4,406
rows with zero exclusions on same and 17,626 rows with two exclusions
on cross, at either budget. The low omitted count makes these inputs
a weak stress test for edge handling. The 511-ID control is required
independently.

## Replay the design

```sh
p=bench/vldb/packed_study
python3 -B "$p/source_plan.py" > source-plan.json
shasum -a 256 source-plan.json
python3 -B -m unittest discover -s "$p" -p test_source_plan.py
```

The plan digest is
`da378fd8ef0f8c18b1cc33622924cd07a47085180b5eaac1ad5789723f8e13ea`.
The premeasurement forecast digest is
`c8daa1c4ea5db8db5fa8bffc5b80229336ce9ec15ca820f7c6ffc512c79d2923`.
The registration, diagnostic and processing ledgers and placement
rules are checked independently of the new worker.
