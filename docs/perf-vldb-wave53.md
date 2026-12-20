# Wave 53 · Skip duplicate join witnesses while scanning

Two solutions can differ in a variable whose last use is the current
triple pattern. If `DISTINCT` will eliminate that distinction, the
executor can sometimes skip copying a row at all. In the 100M BSBM
test this reduced the sum of warm medians by 7.65% for HTTP, 13.22%
for owned Rust and 10.72% for IDs. Most of the benefit came from two
similarity queries. The other 18 owned queries together cost **0.241 ms
more**.

[Isolated measurements](../bench/results/vldb-wave53/isolated/) ·
[Component measurements](../bench/results/vldb-wave53/steps/) ·
[Implementation](../crates/triplelight-exec/src/bgp/witness.rs)

```mermaid
flowchart TD
  subgraph Before
    A[Read each posting list] --> B[Expand all joined rows]
    B --> C[Apply newly bound filters]
    C --> D[Hash live IDs and compact rows]
  end
  subgraph After
    E[Inspect variable uses and bound slots] --> F{One varying live output?}
    F -->|Yes on eligible edge| G[Keep first occurrence while scanning each posting list]
    G --> H[Apply filters once per retained row]
    F -->|No| I[Ordinary extension and filters]
    I --> J[Compact eligible rows after the join]
    G -.-> K[Exact bitmap pages with overflow set]
    J -.-> K
  end
```

## Eligibility and ordering

A hidden join variable can witness several solutions that lead to the
same projected result. [Wave 34](perf-vldb-wave34.md) could collapse
some of those rows after the join. The new path scans posting lists in
input order and keeps the first occurrence of each surviving ID. It
does not sort the output. These are sufficient conditions.

* The existing projected `DISTINCT` analysis is active. Variables seen
  by projection, ordering and filters stay live. Explicit memory budgets
  retain the ordinary join.
* A fixed predicate connects two different variables. Exactly one
  endpoint is bound. The free slot must be empty in every input row.
  The bound endpoint is used for the last time here. The free endpoint
  remains live and at least one more join remains.
* Any other live bound slot was established by a single row, so it
  cannot distinguish two occurrences of the same new ID. In particular
  no pending filter can observe a different discarded witness. This
  also explains why moving the comparison ahead of filters is valid.
* The union is tried for 2 through 1,024 input rows. After 262,144
  retained keys, further occurrences pass through to the eventual
  `DISTINCT`. This bounds the extra set, leaving result cardinality
  unrestricted.

An ID page has 4,096 bits. The first page in a bucket owns it for the
life of the set. Conflicting pages use full IDs in a hash set. No page
replacement or approximate membership is involved. The ordinary
post-join compaction also uses these pages. [Tests](../tests/query/distinct.rs)
exercise filters, projection, slicing and order. A unit test checks page
boundaries, collisions and high ID bits against a reference set.

## Isolated comparison

A `3a7f6b65` and B `302c3885` ran on the same GCP `n2-highmem-4`
boot, four vCPUs, 31 GiB RAM, 150 GB SSD. Each mode uses two fresh
processes per arm, ABBA, statistics on, a 6,144 MiB index cache and
four Rayon threads. Per process and request there are two warm-ups
and eleven measurements. Each query time is the mean of the two
process medians. Times below sum those means in milliseconds. The last
column gives the geometric mean of per-query A/B ratios. Wins count
strictly lower B times. These are short regression runs.

| BSBM | Mode | All 20 (ms) | Excluding q010 and q013 (ms) | Wins | Geometric A/B |
|---|---|---:|---:|---:|---:|
| 10M | HTTP | 20.159 → 20.027 | 12.346 → 12.644 | 9 | 0.990 |
| 10M | Owned | 8.542 → 7.761 | 3.046 → 2.994 | 16 | 1.024 |
| 10M | IDs | 8.251 → 7.324 | 2.865 → 2.523 | 16 | 1.185 |
| 100M | HTTP | 34.284 → 31.660 | 14.558 → 14.372 | 13 | 1.026 |
| 100M | Owned | 23.739 → 20.601 | 4.785 → 5.026 | 8 | 0.956 |
| 100M | IDs | 22.764 → 20.325 | 4.389 → 4.338 | 12 | 1.025 |

At 100M, [q010](../bench/bsbm100q/q010.rq) and
[q013](../bench/bsbm100q/q013.rq) find products sharing at least one
feature with a seed. Multiple matching features can produce the same
candidate. Owned q010 fell from 12.564 to 10.118 ms, q013 from 6.390
to 5.457 ms. Several small requests moved the other way. For example,
q011 rose from 0.173 to 0.244 ms. The 100M owned geometric mean and
win count favor A even though its sum is higher.

HTTP includes delivery through the final byte. Owned Rust includes
term materialization and draining the result. IDs omit term decoding.
The [protocol](../bench/vldb/README.md#compare-http-and-embedded-rust)
checks typed answers outside timing. All 40 answers, query hashes and
base manifest hashes matched the corresponding
[Wave 34 controls](../bench/results/vldb-wave34/generated/).

## Component checks

The earlier chain used nine observations per process. `projected`
(`486d811b`) precedes the [filter change](perf-vldb-wave38.md).
`plainf` (`ffaf18b8`) includes the filter change. `bitmap`
(`ba73e487`) adds paged membership. `unionf` (`779d3a10`) combines
extension and witness elimination. Each arrow is a separate ABBA
comparison. The endpoint pair includes the filter change. The isolated
table above measures only the two witness changes, including their
integration with the executor.

| BSBM | Pair | HTTP ms | Owned ms | IDs ms |
|---|---|---:|---:|---:|
| 10M | projected → plainf | 20.436 → 20.560 | 8.672 → 8.157 | 8.624 → 8.049 |
| 10M | plainf → bitmap | 21.371 → 20.698 | 9.053 → 8.951 | 8.086 → 7.973 |
| 10M | bitmap → unionf | 20.331 → 20.173 | 9.404 → 8.121 | 8.552 → 7.943 |
| 10M | projected → unionf | 21.382 → 21.012 | 9.011 → 8.482 | 8.159 → 7.363 |
| 100M | projected → plainf | 39.409 → 35.134 | 25.944 → 24.531 | 24.940 → 23.685 |
| 100M | plainf → bitmap | 33.838 → 35.321 | 22.489 → 22.237 | 22.528 → 22.080 |
| 100M | bitmap → unionf | 35.499 → 33.811 | 22.556 → 21.488 | 22.922 → 21.074 |
| 100M | projected → unionf | 38.008 → 34.489 | 27.350 → 20.966 | 26.562 → 20.803 |

The 100M HTTP bitmap step alone was slower on 19 of 20 queries. The
endpoint comparison won just 4 of 20. The components and separate
starts are sensitive to short-query variance. Ratios from adjacent
pairs should not be multiplied.

## Reproduce

Build each revision with Rust 1.100.0 and
`cargo build --release --locked --features server --bin triplelight --example embedded_bench`.
Use the retained [10M](perf-vldb-wave22.md) and [100M](perf-vldb-wave27.md)
inputs and their own constants. Set `A` and `B` to the corresponding
release directories and `base100` to the 100M immutable base.

```bash
export RAYON_NUM_THREADS=4
python3 bench/vldb/modes.py bench/bsbm100q "$base100" result.json --baseline "$A" --release "$B" --runs 11
r=bench/results/vldb-wave53
ref=bench/results/vldb-wave34/generated/bsbm100m.json
python3 bench/vldb/mode_summary.py bench/bsbm100q "$r/isolated/main-live-bsbm100m.json" --reference "$ref"
python3 bench/vldb/mode_summary.py bench/bsbm100q "$r/steps"/{projected-plainf,plainf-bitmap,bitmap-unionf}-bsbm100m.json --reference "$ref"
python3 bench/vldb/mode_summary.py bench/bsbm100q "$r/steps/projected-unionf-bsbm100m.json" --reference "$ref"
```

For 10M, use `bench/bsbm`, filenames ending in `bsbm-pc28500.json`
and the `bsbm10m.json` reference. The integrated patch on `3a0c94a8`
has the same Git patch ID as the isolated comparison. Later unrelated
changes in that tree were outside these measurements.
