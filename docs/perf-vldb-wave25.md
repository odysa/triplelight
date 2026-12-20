# Wave 25 · Probe high-degree edges after the selective ones

On generated WatDiv SF100, query C3 emits 400,734 rows from just 771
subjects. Taking the product of six edge counts avoids enumerating leaf
bindings. Aligning all six inputs is expensive when two predicates have
many more edges than the others. This experiment tests a third option
between full alignment and a sequence of independent probes.

## A smaller intersection

```mermaid
flowchart LR
  subgraph Before
    A[Independent star leaves] --> B{All columns dense and comparable}
    B -->|Yes| C[Multiply all aligned degrees]
    B -->|No| D[General star join]
  end
  subgraph After
    E[Independent star leaves] --> F[Align small predicates on the subject]
    F --> G[Intersect ranges including unit runs]
    G --> H[Probe remaining predicates for survivors]
    H --> I[Product or existence per subject]
    I --> J[Restore bag and decode projected runs]
    F -->|Insufficient coverage| K[General star join]
  end
```

For a fixed subject, each independent leaf contributes its number of
choices. Repeating a predicate with a fresh variable contributes another
factor of the same degree. A distinct center contributes once whenever
the product is positive. In a star with large fanout differences, require
at least two usable columns within four times the smallest edge count.
Allow holes within a bounded span. Seek the remaining edges only for
surviving subjects. Check for a missing edge before multiplying large
probe results. Degree storage has a 32 MiB cap, separate from output.
Shared leaf variables or unbounded spans can require the general plan.

Consecutive subjects with unit degree need only their interval. Check
every ID with an OR of the differences between expected and observed
bits, including the boundaries between batches. Intersect all ranges
before removing unit factors. An endpoint-only proof could miss a hole
and a repeated ID inside a batch.

The owned Rust result path also samples adjacent IDs for a one-variable
projection. It decodes runs when the full run count is at most half the
batch length. Each run retains its output positions and produces a
separate owned value for every row. Missing a repetition in the sample
just leaves the original batch for the dictionary.

## Same-boot results

Each comparison uses a GCP `n2-highmem-4` with four vCPUs on two cores,
31 GiB RAM, 50 GB SSD, Ubuntu 24.04 and Rust 1.100.0 release builds.
ABBA order gives two fresh process starts per build and mode, statistics
enabled, a 6,144 MiB cache and four Rayon workers. Each entry is the
mean of two medians in milliseconds after two warmups per process.
HTTP includes the entire JSON transfer. Owned Rust constructs all RDF
terms. The ID path visits the internal result bindings. The repeated
measurements are warm and the two starts give limited replication.

Compare `7f84ea8e` to `32fd8c6f` with nine timed executions per query.
On [all 20 WatDiv queries](../bench/results/vldb-wave25/watdiv.json)
the HTTP sum fell from 47.95 to 43.10 ms, owned Rust from 28.30 to
21.60 ms and IDs from 14.30 to 11.47 ms. C3 accounted for 4.55 ms
of the 4.85 ms HTTP reduction. C1 slowed from 2.144 to 2.448 ms.
The graph and typed answers match the
[Wave 22 reference](perf-vldb-wave22.md).

The [five C3 variants](../bench/results/vldb-wave25/skew.json)
have a separate oracle. It intersects subjects and counts unique objects
per predicate directly from the generated N-Triples. The repeated
`likes` pattern raises the count from 400,734 to 3,685,952. All five
typed answers matched the independent calculation.

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| 01-bag | 400,734 | 28.728 → 25.477 | 19.453 → 14.071 | 5.501 → 3.315 |
| 02-distinct | 771 | 5.444 → 3.217 | 4.437 → 2.104 | 3.850 → 1.806 |
| 03-count | 1 | 6.811 → 2.612 | 5.787 → 1.765 | 5.760 → 1.654 |
| 04-count-distinct | 1 | 6.607 → 2.415 | 5.773 → 1.716 | 5.695 → 1.659 |
| 05-repeated | 1 | 6.789 → 2.621 | 5.992 → 1.671 | 6.009 → 1.634 |
| Sum | | 54.379 → 36.343 | 41.443 → 21.327 | 26.815 → 10.069 |

The [dense synthetic control](../bench/results/vldb-wave25/control-base16.json)
uses the same two builds. All seven answers also match the independent
synthetic degree calculation.

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| 01-bag | 833,334 | 85.314 → 84.127 | 42.395 → 42.083 | 12.891 → 10.892 |
| 02-distinct | 500,000 | 56.980 → 54.900 | 29.034 → 28.080 | 11.364 → 9.115 |
| 03-count | 1 | 10.382 → 8.027 | 9.928 → 7.531 | 9.444 → 8.178 |
| 04-count-distinct | 1 | 10.433 → 8.347 | 9.299 → 7.520 | 9.410 → 7.626 |
| 05-repeated | 1 | 10.196 → 8.372 | 9.173 → 7.565 | 9.400 → 7.857 |
| 06-sparse | 1 | 4.418 → 4.171 | 3.178 → 2.320 | 3.664 → 2.701 |
| 07-disjoint | 1 | 0.509 → 0.475 | 0.045 → 0.033 | 0.034 → 0.037 |
| Sum | | 178.232 → 168.419 | 103.053 → 95.133 | 56.206 → 46.406 |

## Development comparisons

| Workload | Revisions | Timed per start | Observation in ms |
|---|---|---:|---|
| [Alignment](../bench/results/vldb-wave25/early-skew.json) | `05de8020` → `e65c8a16` | 9 | C3 count IDs 5.830 → 1.526 |
| [Owned decoding](../bench/results/vldb-wave25/early-owned.json) | `e65c8a16` → `79bb3553` | 9 | C3 owned 17.380 → 13.756 |
| [WatDiv](../bench/results/vldb-wave25/early-watdiv.json) | `05de8020` → `79bb3553` | 7 | HTTP sum 47.547 → 45.040 |
| [LUBM](../bench/results/vldb-wave25/early-lubm.json) | `05de8020` → `79bb3553` | 7 | Owned sum 104.822 → 107.582 |
| [Dense control](../bench/results/vldb-wave25/early-control.json) | `05de8020` → `79bb3553` | 7 | ID sum 51.990 → 55.634 |
| [Dense control revisited](../bench/results/vldb-wave25/control-hybrid.json) | `79bb3553` → `32fd8c6f` | 9 | ID sum 55.375 → 46.231 |

The early dense regression motivated the unit-run representation. The
last row also crosses the column-encoding integration. The matched
baseline above includes that integration. There is no new LUBM result
for the final build in this set.

## Reproduce

Build the paired releases and inputs using the [mode instructions](../bench/vldb/README.md#compare-http-and-embedded-rust).
Use the [generator receipt](../bench/results/vldb-wave22/receipt-watdiv-sf100.json)
for the x86-64 WatDiv input. The synthetic base is built from
`workload.py`'s `watdiv.nt`. Point each variable below to its own path.

```sh
export RAYON_NUM_THREADS=4
v=bench/vldb
python3 "$v/degree.py" "$generated" --watdiv "$nt"
python3 "$v/degree.py" "$synthetic"
python3 "$v/modes.py" "$generated" "$sf100" skew.json --baseline baseline --release candidate --runs 9
python3 "$v/modes.py" bench/watdiv "$sf100" watdiv.json --baseline baseline --release candidate --runs 9
python3 "$v/modes.py" "$synthetic" "$base" control.json --baseline baseline --release candidate --runs 9
python3 "$v/degree.py" "$generated" --watdiv "$nt" --check skew.json
python3 "$v/degree.py" "$synthetic" --check control.json
python3 "$v/mode_summary.py" bench/watdiv watdiv.json --reference bench/results/vldb-wave22/modes-watdiv-sf100.json
```
