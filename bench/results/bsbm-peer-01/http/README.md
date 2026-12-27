# Loopback HTTP on BSBM Explore and three BI shapes

On Explore, TripleLight had lower warm medians in 40/40 comparisons. Oxigraph had lower first-call latency in 27/40 and lower total latency over all six calls in 15/40. Across the two panels, Oxigraph had lower sampled server RSS in 4/4 process pairs. The separate Shapes panel has one lexical disagreement on 12 calls.

| Panel | Engine | Count checks passed | Query matches | Wrong | Blocked | Other | Timed |
|---|---|---:|---:|---:|---:|---:|---:|
| Explore | TripleLight | 2/2 | 240/240 | 0 | 0 | 0 | 240 |
| Explore | Oxigraph | 2/2 | 240/240 | 0 | 0 | 0 | 240 |
| Shapes | TripleLight | 2/2 | 36/36 | 0 | 0 | 0 | 36 |
| Shapes | Oxigraph | 2/2 | 24/36 | 12 | 0 | 0 | 36 |

Each process starts with a fresh image. For a given panel, pair 1 runs TripleLight then Oxigraph. Pair 2 reverses the order. Both engines run the same captured queries serially. Each pass issues three consecutive calls per label, then moves to the next label. Pass 1 supplies ordinals 0–2 and pass 2 supplies 3–5. Warm combines ordinals 2–5.

**Explore** uses 20 distinct SELECTs from the 25-request BSBM Tools 0.2 driver mix with seed 808080. The capture excludes DESCRIBE and CONSTRUCT. Nine SELECTs request ordering. One sweep has 170 result rows. The 28,500-product graph contains 10,102,032 distinct triples in 2,621,082,809 input bytes. Four starts × two passes × 20 labels × three calls give 480 assignments.

**Shapes** uses three ordered BI-style requests over a separate generated graph of 9,207,080 triples in 1,256,488,391 bytes. One sweep has 30 rows. Four starts × two passes × three labels × three calls give 72 assignments. These are operator examples. Neither panel reports an official BSBM score.

**Q3 stays excluded.** The Oxigraph endpoint returned all 12 answers. Their lexical forms failed strict comparison. Those calls took 456.323 s in total and remain in the full elapsed accounting. The failure removes Q3 for both engines from the common panel.

Each Oxigraph Shapes start retained one mismatch export. Its wire receipt recurred for all six calls in that start. The two files were identical. In each file, all ten product terms matched the reference in order. The ten ratio terms kept the same XML Schema float datatype. Jena used an integral decimal spelling with a trailing decimal point and zero. Oxigraph used the integral spelling alone. All ten pairs represented exactly the same rational numbers and binary32 values. This explains the observed disagreement without changing the grade. Repeated receipts give 120 affected row occurrences and only ten distinct row comparisons.

## Paired comparisons

The registered contrast is the ratio of warm medians for each label within each pair. The numerator is Oxigraph. A value below one means Oxigraph took less time. The median of four calls is the midpoint of the middle two durations. Each label requires all four healthy starts and 24 exact checks. A zero duration stays in the ledger. Ratios require both selected times to be positive.

| Panel | Pair | Eligible labels | First below 1 | Second below 1 | Warm below 1 | Six-call total below 1 | Warm range |
|---|---:|---:|---:|---:|---:|---:|---:|
| Explore | 1 | 20/20 | 14/20 | 0/20 | 0/20 | 7/20 | 1.90–40.30 |
| Explore | 2 | 20/20 | 13/20 | 0/20 | 0/20 | 8/20 | 1.53–44.94 |
| Shapes | 1 | 2/3 | 0/2 | 0/2 | 0/2 | 0/2 | 454.72–654.66 |
| Shapes | 2 | 2/3 | 0/2 | 0/2 | 0/2 | 0/2 | 632.45–652.30 |

**Sensitivity to the query mix.** Two labels selected after inspection, q010 and q013, contributed 86.65% of Oxigraph’s Explore warm time and 33.27% of TripleLight’s. Each label had equal weight in the schedule. These shares use sums of durations for both starts. Both labels remain in all primary results.

First and second refer to ordinals 0 and 1 per label in each start. They, the pass medians and the sum of all six query durations are descriptive checks. The count gate can warm pages. Labels share a process and the OS cache was left in place. Even the first call cannot establish cold-cache latency. Two process pairs and repeated queries give little information about run-to-run variation.

![Warm medians in milliseconds and per-pair ratios](latency.svg)

![Direction of each paired result on first and repeated calls](repeats.svg)

## Strict common latency

Nearest-rank percentiles pool matched calls within each panel, phase and engine after whole-label qualification. The included count is shown against every scheduled call in the same phase. Small p95 and p99 samples can both select the maximum.

| Panel | Ordinal | Engine | Included / assigned | p50 ms | p95 ms | p99 ms |
|---|---|---|---:|---:|---:|---:|
| Explore | first | TripleLight | 40/40 | 6.340 | 31.781 | 57.538 |
| Explore | first | Oxigraph | 40/40 | 2.117 | 108.741 | 143.186 |
| Explore | second | TripleLight | 40/40 | 0.750 | 3.474 | 5.469 |
| Explore | second | Oxigraph | 40/40 | 1.711 | 84.042 | 116.447 |
| Explore | warm | TripleLight | 160/160 | 0.645 | 2.616 | 4.398 |
| Explore | warm | Oxigraph | 160/160 | 1.703 | 111.487 | 136.946 |
| Shapes | first | TripleLight | 4/6 | 15.041 | 44.846 | 44.846 |
| Shapes | first | Oxigraph | 4/6 | 2587.283 | 2687.903 | 2687.903 |
| Shapes | second | TripleLight | 4/6 | 25.816 | 54.010 | 54.010 |
| Shapes | second | Oxigraph | 4/6 | 2548.399 | 2710.025 | 2710.025 |
| Shapes | warm | TripleLight | 16/24 | 4.473 | 6.904 | 6.904 |
| Shapes | warm | Oxigraph | 16/24 | 2767.711 | 3048.577 | 3048.577 |

## Measurement boundaries

All starts shared one Linux boot and the same four-CPU allocation, four Rayon threads, 12 GiB service memory ceiling and zero swap. TripleLight used the default four-order external build with a 4,096 MiB target, separate verification and 6,144 MiB query cache. Oxigraph 0.5.14 used strict load, optimize, read-only queries and its native cache defaults. Cache budgets and physical access paths differ.

Each endpoint answers one exact graph-count probe before timed requests. Readiness follows the individual server's readiness check. The query clock covers a loopback form POST through the complete JSON response and response close. Answer checking follows the clock. Repeated bytes save checking work only. The client has a 180 s socket inactivity timeout. Oxigraph also has a server timeout parameter. The experiment lacks a symmetric per-request wall deadline.

The strict reference is a saved Jena ARQ 5.4.0 result per label. Comparison preserves variable names, unbound slots, duplicate rows and RDF term objects. Only unordered queries allow row permutation. Different legitimate lexical choices or tied orderings can fail this check. Equal graph counts and matching selected answers cannot establish graph isomorphism.

![Store size, preparation rate and memory by process start](resources.svg)

The preparation rate divides input graph cardinality by TripleLight build time or Oxigraph load plus optimize time. Verification is reported separately. File lengths include store metadata. Stage peaks use child process resource accounting. The preparation sampler walks the image directory then waits 50 ms. Its visible and dot-path maxima count file lengths and the subset with a hidden path component. Short-lived files, external scratch and filesystem allocation can escape this measure. A zero hidden-file observation does not imply zero scratch space.

Server RSS is the largest observation immediately after a three-call group. It can miss peaks during query evaluation. Comparing this sample to a loader peak or treating it as peak query memory would conflate different measurements.

## Offline replay

Use Python 3.11 or later in this directory.

~~~sh
python3 -IB ../replay.py http
python3 -IB ../test_replay.py
~~~

* `sessions.json` records all starts, resource stages and graph gates. Stage process CPU time is rounded to microseconds. Durations use nanoseconds and file sizes use bytes.
* `attempts.csv` records every assignment in schedule order. Empty fields mean unavailable or inapplicable. `completed` requires an exact reference match.
* `pairs.csv` includes paired warm medians, first and second calls and both per-pass medians along with warm and six-call sums. Blank paired times preserve exclusions.
* `phases.csv` reports assignment and completion denominators before and after selection. The pass and warm subsets overlap.
* `lifecycle.csv` separates preparation, count gates and workload. `matched_per_serial_query_s` divides exact answers by summed query durations including mismatches for complete starts. `session_matches_per_s` uses an enclosing clock including preparation, controls, bookkeeping and teardown. These are descriptive rates for this serial workload. Concurrency and sustainable endpoint throughput remain unmeasured.

The replay checks schedule, resource arithmetic and pair eligibility, then regenerates all derived CSV files, diagrams and this guide in memory. It accepts `--pin` for an independently retained fingerprint of the numerical inputs. The projection omits engine binaries, graph data, requests, result bodies and private receipts. Public replay checks internal consistency. Independent regrading requires the retained evidence.
