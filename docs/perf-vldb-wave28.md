# Wave 28 — Sampling the current bindings before expanding a join

On generated WatDiv SF100, choosing between competing joins using the
same sixteen bindings took C1 from 2.322 to 1.639 ms and C2 from 4.301
to 2.635 ms over HTTP. A second change reuses membership seeks. It took
LUBM100 q8 from 7.040 to 6.477 ms over HTTP and from 1.206 to 0.764 ms
through the ID API. Both comparisons preserved the typed results of
all 34 queries in [Wave 22](perf-vldb-wave22.md).

## Decision and correctness

```mermaid
flowchart LR
  subgraph Before
    A[Greedy cost for each edge] --> B[Expand one edge]
    C[Bound row] --> D[Separate membership test]
  end
  subgraph After
    E[Greedy with competing spokes] --> F[Compare degrees on shared bindings]
    F --> G[Optional exact semijoin]
    G --> H[Expand one edge and retain all other joins]
    I[Bound rows] --> J[Reuse exact seek interval within chunk]
  end
```

**First comparison, `05de8020` → `ce4f3d3a`.** The greedy executor
looks for two to eight candidate edges extending one bound variable
to new variables in either direction. It restricts sampling to plain
top-level projections without filters, DISTINCT, slices or a memory
budget. It charges 20 rows per sample probe and requires the current
bag to cover the cost of 16 probes per edge. Other plans keep their
previous ranking.

Sample the midpoint of each of 16 equal integer strides in the current
bag. A repeated key appears with its current multiplicity. For each edge
sum its sampled degrees. Also consider checking another edge for existence
first, charging one probe for each sampled binding and summing degrees
only where that other edge exists. Pick the smallest score. A high-degree
expansion that falls mostly on keys without a sibling can then be avoided
even when the sibling's mean degree is high.

Only the plan depends on those estimates. Every discarded binding gets
an exact existence check. The guard edge remains in the join to bind its
variables and preserve duplicates. An adversarial test hides the only
surviving key outside the sample and requires all five projected copies.
A second test prunes 600 bindings and checks each surviving multiplicity.
Correlated input order can bias this systematic sample and cause extra work.

**Second comparison, `ce4f3d3a` → `123c0b5d`.** For a triple with
two constants and one already bound subject or object, a seek for x
returning y proves there are no matches in [x, y) and that y exists.
An exhausted cursor proves the whole suffix absent. Each chunk retains
one such interval and seeks again on either side. This works on unsorted
input, preserves row order, and uses borrowed sorted slices when available.
The path follows the existing set-based alternative and requires at least
32 fully bound rows and no memory budget.

## Measurements

[Four raw reports](../bench/results/vldb-wave28/) cover a single
n2-highmem-4 boot on x86-64, four workers, 6144 MiB cache and statistics
enabled. Each column gives milliseconds before → after, averaged over the
two process medians per binary in ABBA order. Each process runs two warmups
and nine timed repetitions per query. HTTP includes the last JSON byte.
Owned materializes Rust terms. IDs retains store-local term IDs and excludes
term decoding. The sum gives equal weight to one execution of every file.
Each pair has its own baseline. The second pair reuses the intermediate
binary and starts new processes. No ratios are chained.

Use the [Wave 22 inputs and answer protocol](perf-vldb-wave22.md) and
[mode driver](../bench/vldb/README.md#compare-http-and-embedded-rust)
with `--runs 9`. Use the release directories for the two indicated
commits as `--baseline` and `--release` respectively. The four reports
match the reference manifests, query bytes and typed answer fingerprints.
Five WatDiv queries are empty. LUBM q1 and q10 repeat one query, as do
q6 and q14. No external engine timings enter these comparisons.

```sh
R=bench/results/vldb-wave28
python3 bench/vldb/mode_summary.py bench/watdiv "$R/watdiv-semis.json" "$R/watdiv-sampled.json" \
    --reference bench/results/vldb-wave22/modes-watdiv-sf100.json
python3 bench/vldb/mode_summary.py bench/lubm "$R/lubm-semis.json" "$R/lubm-sampled.json" \
    --reference bench/results/vldb-wave22/modes-lubm100.json
```

The `semis` tables show the first comparison and `sampled` the second.
On WatDiv the first change reduced all three sums. The second accelerated
the empty S3–S5 queries, while the 400,734-row C3 HTTP response took
2.033 ms longer. That offsets the HTTP savings. LUBM totals move little
in either comparison. Two starts per version give limited information
about variance, particularly for sub-millisecond requests.

### watdiv-semis

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| C1 | 11 | 2.322 → 1.639 | 1.797 → 0.989 | 1.521 → 1.029 |
| C2 | 3 | 4.301 → 2.635 | 2.592 → 1.500 | 2.570 → 1.464 |
| C3 | 400,734 | 27.726 → 27.677 | 19.908 → 19.383 | 5.753 → 5.682 |
| F1 | 0 | 0.667 → 0.649 | 0.149 → 0.114 | 0.143 → 0.114 |
| F2 | 17 | 0.827 → 0.821 | 0.216 → 0.196 | 0.175 → 0.146 |
| F3 | 163 | 1.327 → 1.225 | 0.472 → 0.440 | 0.329 → 0.286 |
| F4 | 8 | 0.712 → 0.655 | 0.158 → 0.131 | 0.142 → 0.118 |
| F5 | 57 | 0.953 → 0.934 | 0.320 → 0.263 | 0.197 → 0.153 |
| L1 | 5 | 0.518 → 0.541 | 0.054 → 0.038 | 0.050 → 0.036 |
| L2 | 16 | 0.834 → 0.817 | 0.261 → 0.228 | 0.253 → 0.223 |
| L3 | 60 | 0.529 → 0.541 | 0.051 → 0.036 | 0.032 → 0.024 |
| L4 | 51 | 0.612 → 0.558 | 0.086 → 0.061 | 0.060 → 0.041 |
| L5 | 32 | 0.608 → 0.562 | 0.095 → 0.068 | 0.071 → 0.050 |
| S1 | 9 | 0.721 → 0.676 | 0.185 → 0.151 | 0.171 → 0.138 |
| S2 | 12 | 0.786 → 0.784 | 0.227 → 0.193 | 0.209 → 0.178 |
| S3 | 0 | 1.090 → 1.232 | 0.492 → 0.457 | 0.488 → 0.464 |
| S4 | 0 | 1.134 → 1.090 | 0.543 → 0.496 | 0.534 → 0.497 |
| S5 | 0 | 0.896 → 0.846 | 0.319 → 0.297 | 0.332 → 0.299 |
| S6 | 21 | 0.712 → 0.685 | 0.215 → 0.174 | 0.180 → 0.161 |
| S7 | 0 | 0.475 → 0.445 | 0.025 → 0.018 | 0.025 → 0.018 |
| Sum | | 47.749 → 45.012 | 28.166 → 25.233 | 13.236 → 11.121 |

### watdiv-sampled

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| C1 | 11 | 1.808 → 1.963 | 1.038 → 1.024 | 1.014 → 1.010 |
| C2 | 3 | 2.650 → 2.455 | 1.501 → 1.558 | 1.506 → 1.484 |
| C3 | 400,734 | 26.840 → 28.873 | 19.497 → 19.409 | 5.642 → 5.560 |
| F1 | 0 | 0.653 → 0.610 | 0.113 → 0.140 | 0.113 → 0.110 |
| F2 | 17 | 0.772 → 0.806 | 0.186 → 0.277 | 0.151 → 0.174 |
| F3 | 163 | 1.205 → 1.069 | 0.438 → 0.534 | 0.298 → 0.329 |
| F4 | 8 | 0.627 → 0.677 | 0.129 → 0.194 | 0.112 → 0.142 |
| F5 | 57 | 0.956 → 0.950 | 0.283 → 0.367 | 0.155 → 0.195 |
| L1 | 5 | 0.509 → 0.555 | 0.040 → 0.073 | 0.035 → 0.052 |
| L2 | 16 | 0.802 → 0.526 | 0.230 → 0.111 | 0.219 → 0.076 |
| L3 | 60 | 0.545 → 0.527 | 0.036 → 0.075 | 0.023 → 0.031 |
| L4 | 51 | 0.576 → 0.577 | 0.059 → 0.116 | 0.038 → 0.058 |
| L5 | 32 | 0.609 → 0.589 | 0.068 → 0.127 | 0.055 → 0.073 |
| S1 | 9 | 0.714 → 0.745 | 0.157 → 0.232 | 0.145 → 0.173 |
| S2 | 12 | 0.765 → 0.608 | 0.199 → 0.179 | 0.203 → 0.129 |
| S3 | 0 | 1.033 → 0.561 | 0.456 → 0.132 | 0.450 → 0.108 |
| S4 | 0 | 1.126 → 0.765 | 0.504 → 0.288 | 0.518 → 0.266 |
| S5 | 0 | 0.843 → 0.503 | 0.291 → 0.095 | 0.293 → 0.073 |
| S6 | 21 | 0.736 → 0.575 | 0.175 → 0.112 | 0.160 → 0.069 |
| S7 | 0 | 0.475 → 0.462 | 0.019 → 0.034 | 0.019 → 0.026 |
| Sum | | 44.245 → 44.398 | 25.418 → 25.076 | 11.152 → 10.138 |

### lubm-semis

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| q1 | 4 | 0.459 → 0.491 | 0.020 → 0.015 | 0.019 → 0.014 |
| q10 | 4 | 0.425 → 0.439 | 0.021 → 0.014 | 0.018 → 0.013 |
| q11 | 10 | 0.449 → 0.424 | 0.022 → 0.015 | 0.018 → 0.014 |
| q12 | 125 | 0.717 → 0.782 | 0.219 → 0.181 | 0.193 → 0.164 |
| q13 | 265 | 0.747 → 0.744 | 0.189 → 0.142 | 0.099 → 0.074 |
| q14 | 795,970 | 106.611 → 106.776 | 35.617 → 33.942 | 5.681 → 5.526 |
| q2 | 264 | 8.199 → 8.424 | 7.363 → 7.620 | 6.629 → 7.075 |
| q3 | 6 | 0.468 → 0.452 | 0.023 → 0.017 | 0.020 → 0.014 |
| q4 | 10 | 0.538 → 0.546 | 0.085 → 0.062 | 0.074 → 0.054 |
| q5 | 532 | 0.558 → 0.571 | 0.099 → 0.076 | 0.067 → 0.046 |
| q6 | 795,970 | 106.348 → 105.353 | 35.987 → 34.480 | 5.955 → 5.924 |
| q7 | 59 | 0.532 → 0.550 | 0.053 → 0.052 | 0.044 → 0.043 |
| q8 | 5,916 | 7.383 → 7.197 | 4.794 → 4.889 | 1.130 → 1.282 |
| q9 | 4,462 | 21.575 → 21.460 | 20.401 → 20.499 | 13.424 → 13.543 |
| Sum | | 255.009 → 254.208 | 104.891 → 102.004 | 33.372 → 33.785 |

### lubm-sampled

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| q1 | 4 | 0.472 → 0.428 | 0.017 → 0.019 | 0.014 → 0.018 |
| q10 | 4 | 0.376 → 0.375 | 0.014 → 0.014 | 0.013 → 0.013 |
| q11 | 10 | 0.435 → 0.415 | 0.014 → 0.015 | 0.013 → 0.013 |
| q12 | 125 | 0.784 → 0.570 | 0.197 → 0.100 | 0.156 → 0.056 |
| q13 | 265 | 0.690 → 0.675 | 0.147 → 0.180 | 0.073 → 0.078 |
| q14 | 795,970 | 106.134 → 106.532 | 33.897 → 34.538 | 5.560 → 5.953 |
| q2 | 264 | 8.305 → 8.085 | 7.528 → 7.553 | 6.867 → 6.633 |
| q3 | 6 | 0.488 → 0.422 | 0.016 → 0.021 | 0.020 → 0.015 |
| q4 | 10 | 0.520 → 0.487 | 0.062 → 0.077 | 0.073 → 0.050 |
| q5 | 532 | 0.559 → 0.553 | 0.073 → 0.099 | 0.067 → 0.047 |
| q6 | 795,970 | 106.643 → 106.327 | 34.851 → 35.235 | 5.874 → 5.793 |
| q7 | 59 | 0.552 → 0.508 | 0.053 → 0.064 | 0.063 → 0.037 |
| q8 | 5,916 | 7.040 → 6.477 | 4.880 → 4.224 | 1.206 → 0.764 |
| q9 | 4,462 | 21.415 → 21.461 | 20.466 → 20.208 | 14.023 → 13.266 |
| Sum | | 254.414 → 253.315 | 102.216 → 102.347 | 34.020 → 32.736 |
