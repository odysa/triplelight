# Competitive reachability joins on bound rows

**Experimental, disabled by default.** Reusing a partially explored path across
different endpoint pairs reduced traversal work on the training split.
The win depended on direction and workload. Forward search alone lost badly
on a skewed dense case. These are synthetic training results on one host.
The held-out split and real workloads need separate evaluation.

## Execution and correctness

```mermaid
flowchart LR
 subgraph Before
  E[Bound rows] --> F[Existing reachable filter] --> U[Stable output]
  F -->|other paths| X[Expansion]
 end
 subgraph After
  A[Bound rows] --> G{Opt-in and eligible}
  G -->|no| O[Existing filter or expansion]
  G -->|yes| V[Distinct pair verdicts]
  V --> S[Scheduler]
  S --> L[Forward PSO cursors]
  S --> R[Reverse POS cursors]
  L --> C[Arrivals and exhaustion]
  R --> C
  C --> V
  V -->|all settled| B[One bit per input row]
  B --> K[Stable retain]
  V -->|capacity| O
 end
```

The operator is a Boolean filter on **two different, already bound variables**
connected by a single predicate under plus or star, including inverse traversal.
Duplicates retain their input multiplicity, order and hidden columns. Each
distinct pair has one verdict, irrespective of how many walks establish it.
All input remains available until the last verdict succeeds. On reservation
failure the operator discards the speculative state and the old operator
receives the original rows. Cancellation and storage errors propagate.
Unsupported expressions, constant endpoints, same-slot constraints and any
unbound endpoint take the existing path. This first operator consumes rows
already produced by the preceding plan. It cannot eliminate an upstream
Cartesian product.

A cursor keeps a root, a current adjacency list, its last term and an index
into a linked discovery queue. Arrivals double as visited entries and queue
nodes. The two directions have separate root and arrival tables. A root is
expanded once. A subsequent arrival back at it remains evidence of a
nonempty cycle. Inverse paths swap PSO and POS. For a star diagonal the
node must occur as subject or object in the active graph, even when the
predicate is absent. A missing predicate settles other pairs negatively.
One traversal event reads the next neighbor or establishes a list end.

Set `TL_CRJ` **before** starting the process. The selection is cached.

| Setting | Work performed |
|---|---|
| unset | Existing path evaluation |
| `observe` | Census using budgeted sorted row ordinals, then existing evaluation |
| `forward`, `reverse` | One direction with shared root state |
| `heuristic` | Prefer the smaller initial degree, forward on ties |
| `independent` | Reset the two search prefixes for each new pair and advance both sides |
| `paired` | Retain prefixes for future demands and advance both sides on unresolved pairs |
| `meeting` | Also test retained intersections, then probe only new arrivals |
| `auto` | Record a hold and run existing evaluation in this revision |

All six search strategies memoize duplicate verdicts. Independent uses
endpoint discovery or exhaustion. Meeting can also concatenate two
nonempty prefixes at an interior vertex. It scans the shorter retained
arrival list on first inspection of a new unresolved pair. This can be
expensive when many pairs have long disjoint prefixes. Both paired rules
always finish both steps of a started round. The
[proof and exact oracle](crj-theory.md) compare a rule with its own offline
prefix optimum. They give no elapsed-time bound. The argument is a
specialization of online covering.

The query budget is charged for input capacities, record and slot arrays,
the replay bitset and optional trace buffers. Growth reserves space while
old buffers can still be live. Index width, allocation or budget failure
can abandon the entire attempt. This accounting excludes allocator overhead
and shared storage caches. `TL_CRJ_LOG` appends aggregate JSON. Only set
`TL_CRJ_TRACE` for private fixtures, since it writes graph IDs. A missing
or truncated trace cannot establish an oracle ratio. The timed runs use
neither file.

## Same-boot training experiment

One GCP n2-highmem-4 host, four Rayon threads, a 6,144 MiB cache and
1,024 MiB query budget, statistics off. The graph has 19,479 triples.
The controls use the same build of the graph and the same 54 requests,
including ineligible cases. Each of three rotated, mirrored blocks starts
each policy twice in a fresh process. Each query gets two warmups and
seven recorded repetitions per start. There is no page-cache eviction.
All 46,656 warmup and timed requests completed. The separate 1,280
diagnostic requests cover 18 tiny, eight rectangular and 54 training
cases in both modes and all eight arms. The runner checked typed bags
and sequence digests against the generator on every request. The
[replay](../bench/vldb/crj/replay_campaign.py) regenerates the inputs,
checks every stored typed bag, validates hashes, schedule, controls and
diagnostic logs, and reconstructs the
[summary and per-query medians](../bench/results/crj-training/summary.json).
Wire bodies were discarded, so order checks occurred at collection time.

The three nearest-rank percentiles pool the 2,268 timed observations per
row. Sum adds the 54 case medians, taking a median across starts and
repetitions within each block first. ID time spans Rust query execution
and a row drain before serialization. HTTP time includes the full response.
QPS divides completed timed calls by their summed client wall time,
including typed response transport for IDs. It excludes idle time between
calls, offline checking and startup. HWM is maximum observed worker
VmHWM in MiB. Wins compare case medians to main. GM is the geometric
mean of main divided by candidate latency over paired case-block medians.
These starts share a machine and queries, so repeated observations are
dependent.

| Mode | Policy | p50 ms | p95 ms | p99 ms | Sum ms | Serial QPS | HWM | Wins | GM |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ids | main | 0.184 | 7.774 | 48.295 | 114.907 | 438.2 | 20.2 | — | 1.000 |
| ids | disabled | 0.190 | 7.680 | 48.463 | 115.265 | 432.9 | 19.7 | 16 | 0.971 |
| ids | forward | 0.126 | 3.255 | 143.537 | 192.748 | 269.2 | 27.4 | 35 | 1.315 |
| ids | reverse | 0.125 | 3.355 | 24.324 | 49.152 | 956.2 | 27.6 | 40 | 1.475 |
| ids | heuristic | 0.128 | 3.222 | 24.110 | 51.853 | 913.0 | 27.5 | 41 | 1.421 |
| ids | independent | 0.131 | 7.379 | 24.348 | 60.794 | 792.3 | 23.6 | 32 | 1.285 |
| ids | paired | 0.131 | 5.140 | 24.306 | 48.807 | 958.7 | 23.4 | 33 | 1.519 |
| ids | meeting | 0.131 | 2.068 | 24.474 | 41.813 | 1097.4 | 27.6 | 33 | 1.619 |
| http | main | 0.616 | 8.498 | 49.368 | 140.928 | 369.2 | 67.3 | — | 1.000 |
| http | disabled | 0.612 | 8.417 | 49.703 | 140.811 | 367.5 | 67.1 | 25 | 1.000 |
| http | forward | 0.529 | 4.000 | 146.065 | 217.594 | 240.3 | 79.9 | 39 | 1.150 |
| http | reverse | 0.529 | 4.020 | 25.284 | 73.608 | 683.2 | 87.1 | 44 | 1.263 |
| http | heuristic | 0.525 | 4.094 | 25.488 | 76.909 | 657.1 | 81.1 | 49 | 1.259 |
| http | independent | 0.537 | 7.962 | 25.323 | 84.752 | 600.1 | 71.0 | 42 | 1.190 |
| http | paired | 0.533 | 6.242 | 25.494 | 73.386 | 676.0 | 99.1 | 41 | 1.291 |
| http | meeting | 0.527 | 2.737 | 25.383 | 65.799 | 764.1 | 73.3 | 41 | 1.362 |

Meeting saved 47.60 ms on `dense-128` alone in embedded execution.
Removing that case after inspection leaves sums of 66.58 and 41.08 ms
for main and meeting, and 91.33 and 64.55 ms over HTTP. This sensitivity
check is exploratory. The largest residual cost, `one-slot-128`, stays
on the existing path. Meeting lost on 21 of 54 embedded medians, including
a 0.035 ms loss on `disjoint-128`. It also used more peak memory than
main in both modes. Even the disabled binary had a 0.971 embedded GM.
Small changes near this scale need further replication.

The embedded diagnostic pass had 48 eligible batches and zero fallbacks
per active policy. Scheduler milliseconds measure time inside resolution
minus timed probes. They include clock overhead and exclude verdict
lookup and stable replay. Keep these instrumented totals separate from
the latency table. An event includes a list end. Edges count successful
neighbor reads only.

| Policy | Events | Edges | Rounds | Scheduler ms | Probe ms |
|---|---:|---:|---:|---:|---:|
| Forward | 2,238,993 | 2,167,071 | 2,238,993 | 156.140 | 101.283 |
| Reverse | 134,202 | 79,917 | 134,202 | 11.732 | 7.927 |
| Heuristic | 168,969 | 97,215 | 168,969 | 13.259 | 10.049 |
| Independent | 410,130 | 230,232 | 205,065 | 21.395 | 20.731 |
| Paired | 127,848 | 90,117 | 63,924 | 10.959 | 7.562 |
| Meeting | 39,978 | 20,406 | 19,989 | 3.586 | 3.187 |

## Reproduce

The measured commits were `8627e703a1f897a7360f9139994cb28000a8c15a`
(main at the freeze), `83c9f768a2339058bbb1a0d44c41803fffdf7194`
(executor on that base) and `d7f3d1eacd5b0b1ad9fd54187b570c81ef4aaf1a`
(driver). The candidate was measured before the unrelated in-memory
distinct-count change. The integration commit includes that newer base.
The [campaign](../bench/results/crj-training/campaign.json) records
binary digests. Use Rust 1.100.0 and separate build directories per
revision. Build both workers in each checkout with the same absolute
`CARGO_TARGET_DIR` for the two commands in that checkout.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
(cd bench/vldb/wdbench && cargo build --release --locked --features spool --bins)
```

In the driver checkout set A and B to the two release directories and
use an empty working directory for each split. The timed step applies
only to train. Repeat the diagnostic step for tiny and rectangle.

```sh
export RAYON_NUM_THREADS=4
d=bench/vldb/crj
python3 -B "$d/workloads/generate.py" train --split train
"$A/triplelight" build-disk train/graph.nt train/store --build-external
"$A/triplelight" verify train/store
for mode in ids http; do
  python3 -B "$d/trials.py" train train/store "train-$mode-diagnostic" \
    --mode "$mode" --main "$A" --release "$B" --diagnostics
  python3 -B "$d/trials.py" train train/store "train-$mode-timed" \
    --mode "$mode" --main "$A" --release "$B" --blocks 3 --warmups 2 --runs 7
done
```

To replay the published evidence from the current repository root run

```sh
python3 -B bench/vldb/crj/replay_campaign.py bench/results/crj-training > replay.json
cmp replay.json bench/results/crj-training/summary.json
```
