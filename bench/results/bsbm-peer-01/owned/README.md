# Embedded Rust on BSBM Explore with owned solutions

| Panel | Engine | Count checks passed | Query matches | Wrong | Blocked | Other | Timed |
|---|---|---:|---:|---:|---:|---:|---:|
| Explore | TripleLight | 4/4 | 240/240 | 0 | 0 | 0 | 240 |
| Explore | Oxigraph | 4/4 | 240/240 | 0 | 0 | 0 | 240 |

Each process starts with a fresh image. For a given panel, pair 1 runs TripleLight then Oxigraph. Pair 2 reverses the order. Both engines run the same captured queries serially. Each pass issues three consecutive calls per label, then moves to the next label. Pass 1 supplies ordinals 0–2 and pass 2 supplies 3–5. Warm combines ordinals 2–5.

**Explore** uses 20 distinct SELECTs from the 25-request BSBM Tools 0.2 driver mix with seed 808080. The capture excludes DESCRIBE and CONSTRUCT. Nine SELECTs request ordering. One sweep has 170 result rows. The 28,500-product graph contains 10,102,032 distinct triples in 2,621,082,809 input bytes. Four starts × two passes × 20 labels × three calls give 480 assignments.

This single capture does not establish an official BSBM score.

## Paired comparisons

The registered contrast is the ratio of warm medians for each label within each pair. The numerator is Oxigraph. A value below one means Oxigraph took less time. The median of four calls is the midpoint of the middle two durations. Each label requires all four healthy starts and 24 exact checks. A zero duration stays in the ledger. Ratios require both selected times to be positive.

| Panel | Pair | Eligible labels | First below 1 | Second below 1 | Warm below 1 | Six-call total below 1 | Warm range |
|---|---:|---:|---:|---:|---:|---:|---:|
| Explore | 1 | 20/20 | 12/20 | 0/20 | 0/20 | 9/20 | 3.00–40.71 |
| Explore | 2 | 20/20 | 12/20 | 0/20 | 0/20 | 9/20 | 3.20–38.25 |

First and second refer to ordinals 0 and 1 per label in each start. They, the pass medians and the sum of all six query durations are descriptive checks. The count gate can warm pages. Labels share a process and the OS cache was left in place. Even the first call cannot establish cold-cache latency. Two process pairs and repeated queries give little information about run-to-run variation.

![Warm medians in milliseconds and per-pair ratios](latency.svg)

![Direction of each paired result on first and repeated calls](repeats.svg)

## Strict common latency

Nearest-rank percentiles pool matched calls within each panel, phase and engine after whole-label qualification. The included count is shown against every scheduled call in the same phase. Small p95 and p99 samples can both select the maximum.

| Panel | Ordinal | Engine | Included / assigned | p50 ms | p95 ms | p99 ms |
|---|---|---|---:|---:|---:|---:|
| Explore | first | TripleLight | 40/40 | 5.311 | 33.174 | 56.102 |
| Explore | first | Oxigraph | 40/40 | 1.125 | 107.921 | 160.257 |
| Explore | second | TripleLight | 40/40 | 0.190 | 3.178 | 4.269 |
| Explore | second | Oxigraph | 40/40 | 0.740 | 101.033 | 113.770 |
| Explore | warm | TripleLight | 160/160 | 0.163 | 2.693 | 3.605 |
| Explore | warm | Oxigraph | 160/160 | 0.742 | 100.901 | 121.674 |

## Measurement boundaries

All starts shared one Linux boot and the same four-CPU allocation, four Rayon threads, 12 GiB service memory ceiling and zero swap. TripleLight used the default four-order external build with a 4,096 MiB target, separate verification and 6,144 MiB query cache. Oxigraph 0.5.14 used strict load, optimize, read-only queries and its native cache defaults. Cache budgets and physical access paths differ.

A separate Rust worker checks the graph count twice. Both exact exports are required before the workload worker opens its store. Each TripleLight worker uses its own copy of the prepared immutable base. Oxigraph opens the compacted image read-only. Both release workers use Rust 1.100.0 and mimalloc. The query timer includes parsing and materializing owned solutions. Every result is serialized and written outside the query timer. Destruction has its own timer. The worker wall interval also includes opening the store, exports and teardown. The probe and workload ceilings are 600 and 1,800 seconds per process. These observations are separate from any HTTP run.

The strict reference is a saved Jena ARQ 5.4.0 result per label. Comparison preserves variable names, unbound slots, duplicate rows and RDF term objects. Only unordered queries allow row permutation. Different legitimate lexical choices or tied orderings can fail this check. Equal graph counts and matching selected answers cannot establish graph isomorphism.

![Store size, preparation rate and memory by process start](resources.svg)

The preparation rate divides input graph cardinality by TripleLight build time or Oxigraph load plus optimize time. Verification is reported separately. File lengths include store metadata. Stage peaks use child process resource accounting. The preparation sampler walks the image directory then waits 50 ms. Its visible and dot-path maxima count file lengths and the subset with a hidden path component. Short-lived files, external scratch and filesystem allocation can escape this measure. A zero hidden-file observation does not imply zero scratch space.

## Offline replay

Use Python 3.11 or later in this directory.

~~~sh
python3 -IB ../replay.py owned
python3 -IB ../test_replay.py
~~~

* `sessions.json` records all starts, resource stages and graph gates. Stage process CPU time is rounded to microseconds. Durations use nanoseconds and file sizes use bytes.
* `attempts.csv` records every assignment in schedule order. Empty fields mean unavailable or inapplicable. `completed` requires an exact reference match.
* `pairs.csv` includes paired warm medians, first and second calls and both per-pass medians along with warm and six-call sums. Blank paired times preserve exclusions.
* `phases.csv` reports assignment and completion denominators before and after selection. The pass and warm subsets overlap.
* `lifecycle.csv` separates preparation, count gates and workload. `matched_per_serial_query_s` divides exact answers by summed query durations including mismatches for complete starts. `session_matches_per_s` uses an enclosing clock including preparation, controls, bookkeeping and teardown. These are descriptive rates for this serial workload. Concurrency and sustainable endpoint throughput remain unmeasured.

The replay checks schedule, resource arithmetic and pair eligibility, then regenerates all derived CSV files, diagrams and this guide in memory. It accepts `--pin` for an independently retained fingerprint of the numerical inputs. The projection omits engine binaries, graph data, requests, result bodies and private receipts. Public replay checks internal consistency. Independent regrading requires the retained evidence.
