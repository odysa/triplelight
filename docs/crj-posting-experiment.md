# When does sharing reachability reads pay off?

Across 54 held-out inputs, reusing a neighbor lookup reduced the number
of seeks in meeting search from **149,682 to 11,022**. The implementation
still spent time delivering each repeated event to its individual root.
The geometric mean speed relative to meeting search was **0.981× in Rust**
and **0.995× by HTTP**. Twelve targeted cases exposed where scheduling
can help and where the extra directory is especially costly.
All four policies remain experimental.

[Cost model and proof](crj-posting-oracle.md) ·
[Raw trials and per-query losses](../bench/results/crj-posting-union/) ·
[Aggregation and solver cross-checks](../bench/vldb/crj/posting_effects.py)

## Design

```mermaid
flowchart LR
  subgraph Before
    P[Pair] --> A[Advance both roots]
    A --> S[Two ordered probes] --> D[Private discoveries]
  end
  subgraph After
    Q[Pair] --> C[Inspect both next cells]
    C -->|Cached| V[Deliver to the requesting root]
    C -->|Both missing| B[Buy both cells]
    B --> T[Store neighbors or list ends] --> V
    V --> X{Proof?}
    X -->|No| C
    X -->|Yes| R[Replay original witnesses]
  end
```

A cell records the next neighbor after a given predecessor, including
a distinct end mark. Each direction has its own directory local to one
graph, predicate and speculative batch. Each root keeps its own visited
set and queue. A root resuming later must see exactly the same next item
as a fresh ordered seek would have returned. Failed reservations discard
the speculative batch before any witnesses are emitted.

We crossed two proof rules (direct arrival or exhaustion, optionally
with an interior meeting) with three access policies.

1. **Eager** reads both sides of each unresolved pivot.
2. **Memo** keeps the eager schedule and memoizes cells. The complete
   logical event sequence must agree with the eager control.
3. **Union** advances any available cached fronts before charging a round.
   When neither is cached it buys both, including the second purchase if
   the first was decisive. Each charged round has two distinct purchases.

The [independent oracle](crj-posting-oracle.md) proves a factor of two
for distinct cells on the fixed searches. The proof excludes private
delivery cost, bytes, wall time and eviction. One query can be more
expensive under those measures even if it purchases fewer cells.

## Controlled comparison

Build `06910e1b` against `26731d2a` on a single GCP n2-highmem-4 boot.
The integrated source also moves ownership of the unrelated deferred
bitmap into its scheduler. We kept the original traces and executable
digests. Both binaries used four threads, statistics off, a 128 MiB
cache, a 256 MiB query budget and a ten second timeout. The reference
built and verified each store. Each interface had an independent worker
for every position in two rotated mirrored blocks. Each position used
one warm-up and three timed repetitions. Diagnostic workers ran separately.
This is a warm serial comparison. It does not measure cold pages, concurrent
client saturation or restart latency.

All **19,104** attempts matched independently generated typed answers across
the tiny, training, held-out and targeted suites. The timed 54 include six
ineligible controls. The 12 targeted cases test shared hubs in each
direction, no reuse and repeated positives at three sizes. They were designed to
separate the policies and remain outside the held-out aggregate.

The table reports milliseconds, serial completed queries per second and
peak worker RSS in MiB. Quantiles and aggregate throughput can move
differently from an equal-weight geometric mean of within-case speed
ratios. In particular, the slower private-list cases dominate the
targeted HTTP throughput.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.341 | 31.931 | 352.407 | 76.8 | 27.0 |
| held | Rust | meeting | 0.222 | 3.930 | 175.399 | 237.9 | 31.4 |
| held | Rust | memo-meeting | 0.224 | 3.898 | 175.093 | 240.9 | 32.2 |
| held | Rust | union-meeting | 0.225 | 3.856 | 174.923 | 239.4 | 32.4 |
| held | HTTP | main | 0.964 | 31.743 | 354.296 | 75.3 | 66.4 |
| held | HTTP | meeting | 0.724 | 5.275 | 188.385 | 200.5 | 85.9 |
| held | HTTP | memo-meeting | 0.727 | 5.349 | 189.317 | 203.2 | 86.6 |
| held | HTTP | union-meeting | 0.735 | 5.524 | 188.770 | 203.7 | 92.4 |
| postings | Rust | main | 0.421 | 9.730 | 10.221 | 394.7 | 21.2 |
| postings | Rust | meeting | 0.579 | 8.573 | 8.780 | 322.9 | 33.4 |
| postings | Rust | memo-meeting | 0.855 | 15.695 | 17.125 | 226.0 | 61.2 |
| postings | Rust | union-meeting | 0.417 | 15.704 | 16.585 | 400.7 | 59.4 |
| postings | HTTP | main | 1.082 | 10.978 | 11.663 | 322.9 | 48.5 |
| postings | HTTP | meeting | 1.087 | 10.833 | 12.837 | 242.9 | 89.0 |
| postings | HTTP | memo-meeting | 1.804 | 16.006 | 17.540 | 188.9 | 117.1 |
| postings | HTTP | union-meeting | 1.092 | 15.966 | 17.807 | 307.7 | 103.0 |

### Mechanism and regressions

| Suite | Policy with meeting | Events | Edges | Seeks | Peak charged bytes | Scheduler ms | Probe ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Held | Eager | 149,682 | 75,678 | 149,682 | 3,194,912 | 14.18 | 10.47 |
| Held | Memo | 149,682 | 75,678 | 11,133 | 3,227,680 | 12.14 | 3.42 |
| Held | Union | 149,679 | 75,678 | 11,022 | 3,227,680 | 12.56 | 3.29 |
| Targeted | Eager | 283,584 | 212,352 | 283,584 | 2,279,472 | 32.95 | 16.46 |
| Targeted | Memo | 283,584 | 212,352 | 179,265 | 5,922,832 | 48.93 | 11.94 |
| Targeted | Union | 179,265 | 108,033 | 74,946 | 5,922,832 | 25.85 | 6.12 |

These are embedded diagnostic sums and maximum charges. Timing a probe
also costs work. Diagnostic time cannot substitute for uninstrumented
end-to-end measurements. The held-out exact meeting optimum was 7,812
cells, giving an aggregate 1.411× ratio. The checker separately enforces
the bound case by case. On the same inputs without interior meetings,
union still delivered 500,127 events and made 153,024 seeks.

For each case we took medians within and across blocks. The geometric
means include every loss. Values above one favor union with meeting.

| Comparison | Held Rust | Held HTTP | Targeted Rust | Targeted HTTP |
|---|---:|---:|---:|---:|
| Against meeting | 0.981 | 0.995 | 1.321 | 1.166 |
| Against memo with meeting | 1.005 | 0.995 | 1.740 | 1.507 |
| Against reference | 2.108 | 1.636 | 1.059 | 1.019 |

Union beat eager meeting on just 25/54 held-out cases in Rust and
22/54 by HTTP. The Rust ratio on `geometric-256` was 0.747.
On `private-sinks-128` the directory had **zero hits**. Rust and
HTTP speed fell to 0.217× and 0.254× of the reference. The [full
loss lists](../bench/results/crj-posting-union/effects.json) include
both orientations and all policy comparisons. The held-out reference
gains combine dispatch, batching, retained search and meeting. Their
size cannot be attributed to posting reuse alone.

### Selected WDBench requests

The [separate real-data replay](crj-posting-oracle.md) covers ten
eligible requests, six policies and 732,075 rows per policy. With
meeting, eager made 666,578 seeks, memo made 217,989 and union made
70,890. The exact distinct-cell optimum was 38,149. A large fraction
of the work is concentrated in one query. These are selected expanded
requests on the billion-triple graph, with no service speed claim.

## Reproduction

```sh
d=bench/vldb/crj
r=bench/results/crj-posting-union
python3 -B -m unittest discover -s "$d/postings" -t .
python3 -B -m bench.vldb.crj.postings.report | cmp "$r/../crj-posting-oracle/report.json" -
python3 -B "$d/replay_campaign.py" "$r" | cmp "$r/summary.json" -
python3 -B "$d/posting_effects.py" "$r" | cmp "$r/effects.json" -
bash "$d/posting_union.sh" "$base" "$candidate" "$scratch"
```

The last command requires two [pinned binary directories](crj-producers.md#reproduction-and-independent-validation)
and a new scratch path. It records the boot ID and executable digests
locally. The repository carries the binary digests and sanitized trial
records. Reproduce the small-graph proof checks using the
[oracle instructions](crj-posting-oracle.md).
