# Wave 34 · Discard redundant join witnesses before probing the next edge

On [BSBM with 100,000,748 input lines](perf-vldb-wave27.md), two
similarity searches account for almost all the benefit. The sum of
warm HTTP medians fell from 78.92 to 40.07 ms. The sum for decoded
Rust results fell from 65.34 to 29.54 ms, although 16 of 20 queries
took longer in that mode. The geometric mean of the per-query Rust
ratios was 0.996. The weighted cost of these two searches and the
typical effect across templates lead to different conclusions.

## Why this works

```mermaid
flowchart TD
  subgraph Before
    A[Join on a shared variable] --> B[Probe all remaining edges for every match]
    B --> C[Order every row]
    C --> D[Project, deduplicate and slice]
  end
  subgraph After
    E[Join on a shared variable] --> F[Count remaining uses after filters]
    F --> G[Keep the first witness for each live binding when proven safe]
    G --> H[Probe in index runs or use sorted probes]
    H --> I[Deduplicate eligible projected keys before ranking]
    I --> J[Eliminate strictly losing literal prefixes]
    J --> K[Compare survivors, project, deduplicate and slice]
  end
```

Imagine a product sharing five features with a reference product.
Each feature proves the link. If no later operation observes the
feature and the result is distinct, those five proofs require only
one set of price and label probes.

* **Last use.** Count occurrences in remaining triple patterns plus
  permanent uses in projection, filters and ordering. Every extension
  preserves its input bindings. Descendants of a singleton agree on
  every column already bound at that point. When a variable has its
  last use, ignore these constant columns and retain the first row per
  remaining live binding. The implementation handles zero or one
  varying live column, between 64 and 262,144 input rows. It requires
  an unbound start, an enclosing DISTINCT and a deterministic path to
  the same basic graph pattern. Slices break the proof. Late filters
  keep all their columns. A declared memory budget disables the rewrite.
* **Access order.** A sequence of posting lists may be almost sorted.
  Count backward steps while checking for uniformly bound endpoints.
  At most one restart per 64 rows on average lets the existing cursor
  or functional column run before a sort and gather. Both paths
  preserve the order and multiplicity of compatible solutions.
* **Distinct prefix.** For one or two projected columns, a projected
  tuple fixes every ORDER BY key when all the keys are those columns.
  Its first occurrence wins stable ties. Deduplicate before ranking
  under that condition, with OFFSET included in the requested prefix.
  The final DISTINCT stays in place. The cutoff is at most 512 and
  at most one eighth of the input, with at most 262,144 input rows.
* **Literal bound.** For a small ascending prefix, take provisional
  witnesses from a dictionary interval starting with lowercase ASCII.
  Such literals are outside the accepted numeric lexical forms.
  Resolve the witnesses and take the greatest actual lexical value.
  Advance its initial lowercase prefix at a character boundary. Any
  spelling in the skipped interval must differ at a larger byte, since
  neither a closing quote nor a backslash is greater than a lowercase
  letter. Other term classes, uncertain prefixes and all possible ties
  remain for the ordinary SPARQL comparator. This proof is independent
  of the language tag and datatype used to break a lexical tie.

The ranking changes also decline budgeted requests. Tests cover filters,
inner slices, ordering dependencies, aliases, direction, equal keys,
unbound terms, escaping, mixed datatypes, numeric precedence and
nonmonotone cursor probes. No query text or previous answer is cached.

## Same-boot comparisons

Warm measurements compare `596cd760` and `dce625de`. Each pair ran
on one GCP n2-highmem-4 boot with four vCPUs on two cores, 31 GiB RAM,
Ubuntu 24.04, Rust 1.100.0 release, four Rayon threads, statistics
enabled and a 6,144 MiB cache. Generated inputs used a 150 GB SSD.
The synthetic control used the same binaries on a second host with a
50 GB SSD. Each comparison stayed on its own host.

Each mode used fresh ABBA starts, two warm-ups and nine timed samples
per query and start for generated inputs. The synthetic control used
seven. First take the median within a start, then the mean over the two
starts for that version. Times are in milliseconds. HTTP covers the
complete response through the last byte. Owned Rust materializes RDF
terms through `Database::query`. The ID API returns IDs through
`Database::read().query_ids`. Destruction is reported separately.
The [raw results](../bench/results/vldb-wave34/) retain all starts.

| Input | Mode | Sum before → after | Queries faster | Geometric mean of before / after |
|---|---|---:|---:|---:|
| 100M | HTTP | 78.915 → 40.065 | 17/20 | 1.189 |
| 100M | Rust owned | 65.336 → 29.535 | 4/20 | 0.996 |
| 100M | Rust IDs | 65.800 → 26.097 | 10/20 | 1.076 |
| 10M | HTTP | 23.631 → 21.727 | 13/20 | 1.062 |
| 10M | Rust owned | 10.890 → 9.519 | 12/20 | 1.004 |
| 10M | Rust IDs | 11.449 → 8.297 | 10/20 | 1.059 |

Excluding Q010 and Q013, the remaining 18 queries on 100M took
17.914 → 16.350 ms via HTTP, 5.583 → 5.995 ms through owned Rust and
5.069 → 5.097 ms through IDs. Two starts per build provide limited
evidence for the small individual changes. All 40 generated answers
match the prior typed receipts, including row order where specified,
from [Wave 22](perf-vldb-wave22.md) and [Wave 27](perf-vldb-wave27.md).
The ablations also agree on query bytes, manifest and answers.
The two query sets use scale-specific constants.

### Generated 100M queries

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| q001 | 10 | 0.747 → 0.685 | 0.106 → 0.150 | 0.105 → 0.103 |
| q002 | 13 | 0.861 → 0.947 | 0.252 → 0.274 | 0.224 → 0.229 |
| q003 | 22 | 0.949 → 0.939 | 0.346 → 0.374 | 0.295 → 0.293 |
| q004 | 5 | 0.991 → 1.022 | 0.300 → 0.328 | 0.291 → 0.290 |
| q005 | 13 | 0.966 → 0.837 | 0.255 → 0.274 | 0.222 → 0.232 |
| q006 | 20 | 1.001 → 0.929 | 0.340 → 0.356 | 0.308 → 0.286 |
| q007 | 10 | 1.183 → 1.403 | 0.522 → 0.547 | 0.539 → 0.486 |
| q008 | 17 | 0.887 → 0.852 | 0.298 → 0.311 | 0.269 → 0.253 |
| q009 | 28 | 1.119 → 1.011 | 0.432 → 0.465 | 0.373 → 0.360 |
| q010 | 5 | 42.748 → 15.584 | 42.327 → 15.789 | 43.000 → 14.164 |
| q011 | 11 | 1.087 → 0.861 | 0.270 → 0.267 | 0.198 → 0.199 |
| q012 | 11 | 1.024 → 0.814 | 0.260 → 0.273 | 0.189 → 0.188 |
| q013 | 5 | 18.253 → 8.130 | 17.426 → 7.751 | 17.731 → 6.837 |
| q014 | 9 | 0.848 → 0.796 | 0.177 → 0.211 | 0.156 → 0.182 |
| q015 | 4 | 0.812 → 0.734 | 0.137 → 0.167 | 0.131 → 0.159 |
| q016 | 1 | 1.085 → 0.857 | 0.342 → 0.363 | 0.323 → 0.333 |
| q019 | 7 | 1.208 → 1.090 | 0.540 → 0.549 | 0.474 → 0.497 |
| q022 | 1 | 1.077 → 0.930 | 0.442 → 0.441 | 0.412 → 0.431 |
| q023 | 5 | 1.504 → 1.125 | 0.544 → 0.616 | 0.546 → 0.552 |
| q024 | 10 | 0.563 → 0.516 | 0.020 → 0.030 | 0.016 → 0.022 |
| Sum | | 78.915 → 40.065 | 65.336 → 29.535 | 65.800 → 26.097 |

### Incremental changes

Each row is an independent ABBA comparison against the immediately
preceding version. The first version is `596cd760`. The endpoint
comparison above was collected separately. The synthetic control
has different query shapes and shows mixed effects.

| Change | Commit | 100M HTTP sum | 100M Rust owned sum | 100M Rust IDs sum | Synthetic HTTP sum |
|---|---|---:|---:|---:|---:|
| Last use | `d7350469` | 79.075 → 60.637 | 65.108 → 46.044 | 65.805 → 47.430 | 15.383 → 16.401 |
| Ordered runs | `1bbd7799` | 59.050 → 44.845 | 46.846 → 31.160 | 46.958 → 29.720 | 16.722 → 15.569 |
| Distinct prefix | `c8587886` | 45.133 → 44.651 | 31.473 → 30.000 | 30.796 → 29.381 | 15.186 → 15.548 |
| Literal bound | `dce625de` | 47.975 → 41.668 | 30.898 → 27.132 | 30.308 → 26.765 | 15.977 → 15.945 |

## Reproduction

Build each measured commit with
`cargo build --locked --release --features server --bin triplelight --example embedded_bench`.
Save the two executables under separate release directories, retaining
the `examples/` subdirectory. Follow the [mode protocol](../bench/vldb/README.md#compare-http-and-embedded-rust)
with the immutable Wave 27 store. Validate the saved chain with the
current checkout.

```sh
export RAYON_NUM_THREADS=4
python3 bench/vldb/modes.py bench/bsbm100q "$base100" bsbm100m.json \
  --baseline "$A" --release "$B" --runs 9
d=bench/results/vldb-wave34/generated
python3 bench/vldb/mode_summary.py bench/bsbm100q \
  "$d/witness.json" "$d/monotone.json" "$d/distinct.json" "$d/topk.json" \
  --reference bench/results/vldb-wave27/modes-bsbm100m.json
python3 bench/vldb/mode_summary.py bench/bsbm "$d/bsbm10m.json" \
  --reference bench/results/vldb-wave22/modes-bsbm-pc28500.json
```

For the synthetic control, use `synthetic:bsbm` and the synthetic
[Wave 11](perf-vldb-wave11.md) store with seven samples. For 10M,
use `bench/bsbm` and the Wave 22 pc28500 store with nine samples.
