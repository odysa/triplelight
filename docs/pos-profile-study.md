# Pricing a shared index without emitting each candidate

Computing exact encoding lengths before allocation shortened all 24
matched builds of the experimental capped POS layout. Median build
rates improved 1.2–1.7% with byte-identical stores. Median build
rates still trailed the frozen V5 comparison by 3.8–5.5%. No arm
improved storage, build rate and both interface totals at both cache
temperatures. The method remains an experimental construction option.

## Matched construction

This companion to [the read cap study](pos-call-study.md) changes
one build step. In a capped POS build, each frame first receives
a price for at most zero, one and two extra source calls. The
allocator then chooses a global mixture. A second pass materializes
the selected actions. The original first pass encoded its alternatives
to find their exact lengths. The new first pass computes the same costs
and prunes dominated residuals without generating the unused bytes.
Both still pay for allocation, the second OSP scan and emission.

```mermaid
flowchart LR
    subgraph Before
        B[POS frame] --> E[Pack candidate lanes and checksums]
        E --> C[Read lengths and price]
    end
    subgraph After
        A[Same frame] --> L[Count lane widths and restarts]
        L --> T[Bound residuals and price survivors]
    end
    C --> P[Same three action IDs and marginal gains]
    T --> P
    P --> D[Global donor allocation]
    D --> R[Replay OSP and emit selected frames]
    R --> V[Compare all six output files and request costs]
```

See the [exact pricing and pruning rules](https://github.com/odysa/triplelight/blob/815b34863c268b82ed5a101a6ef42b7e2236678d/bench/vldb/pos_budget.md)
for the byte model and its restrictions. The two `cap` arms use the
original profile. The two `profile` arms set `TL_POS_PROFILE=measure`
for construction only. All four use the same `815b3486` executables,
adaptive lanes, one modeled miss per POS frame and either 500 or
1,000 additional source calls per thousand frames. The `main` arm uses
the frozen comparison build `ba0afc6d`. Comparisons to `main` span
different binaries and layouts.

[The capture](../bench/results/shared-layout-v4/capture.json) pins the
[driver](https://github.com/odysa/triplelight/blob/684f030f2485eb82cd162f9484b0d0097503c1db/bench/vldb/layout_trials.py)
and Linux worker identities. The three generated fixtures use the
[previous source files, queries and serial timers](shared-layout-study.md).
A single boot on the same GCP n2-highmem-4 host type covered the
complete panel. For each fixture, a forward and reverse build order
was followed by a rotated order and its reverse. Each query and interface
used a forward and reverse pass, each with a fresh worker. One request
after advisory eviction and verified zero store residency precedes five
warm requests. Startup itself can warm pages. No attempt was made to
control device caches. Query totals sum per-query medians in ms, with
cold then warm. Rust uses embedded ID execution. HTTP drains the response.
Neither warm repeats nor opposite orderings provide independent machine
replicates.

## Construction cost and storage

All 60 builds passed native verification. The independent checks matched
12,582,912 ordered positions, 840 typed responses and 388,004,880 returned rows.
All paired output files,
including the dictionary and manifest, agreed byte for byte between
the two construction algorithms at each cap. The full-miss logical POS
request counts and requested bytes also agreed. An independent reader
checked the ordered positions in 512 two-block windows per permutation
per candidate. The [typed oracle](../bench/vldb/layout_oracle.py)
verified projected terms and duplicate rows for all seven queries across
the three fixtures. There were no exclusions.

The next table shows measured-profile minus full-profile construction
seconds converted to milliseconds in each paired position. Rate change
compares median wall time. The CPU column is the difference between
median CPU seconds.

| Fixture | Cap | Four wall deltas in ms | Rate change | CPU Δ s | Faster |
| --- | ---: | --- | ---: | ---: | ---: |
| WatDiv-like | 500 | -72.6, -22.4, -50.2, -30.5 | +1.3% | -0.031 | 4/4 |
| WatDiv-like | 1000 | -65.8, -7.7, -27.5, -28.1 | +1.2% | -0.033 | 4/4 |
| BSBM-like | 500 | -85.3, -108.2, -138.0, -81.4 | +1.7% | -0.107 | 4/4 |
| BSBM-like | 1000 | -52.4, -82.6, -105.2, -254.3 | +1.3% | -0.076 | 4/4 |
| LUBM-like | 500 | -64.5, -168.6, -91.2, -119.4 | +1.4% | -0.126 | 4/4 |
| LUBM-like | 1000 | -101.5, -110.4, -135.2, -83.8 | +1.4% | -0.086 | 4/4 |

Every CPU median decreased. Peak RSS moved in both directions. The
largest increase was 32.0 MiB on BSBM-like at the 1,000 cap. Relative
to frozen V5, the profiled stores saved 26.3–35.4% in total bytes.
The [replay](../bench/vldb/layout_study.py) also checks that the V5
and both capped stores reproduce every file digest in the previous
panel on the same boot, despite the different build revisions.
This is a check of file identity. The two campaigns remain separate
for timing comparisons.

## Query measurements as a control

Within a fixed cap, build profiling ends before query execution. Each
pair runs the same programs on identical files with identical query
options. Treating different times in these pairs as a reader optimization
would attribute measurement variation to code that never ran.
For instance, two identical LUBM-like layouts at the 1,000 cap differed
by +31.46 ms on one cold HTTP launch of `lubm_agg_dept_score` and by
−20.95 ms on one cold HTTP launch of `lubm_q9_triangle_wcoj`.

The four launches per cap allow a descriptive sensitivity check on the
effect of tightening the cap. For each query and interface temperature,
take the interval from the lowest to the highest launch time under each
cap. A row below requires disjoint intervals and a strict gap exceeding
the wider interval. The same test on per-launch totals is separate.
Directions are relative to 1,000 calls. This post hoc check gives no
significance or confidence guarantee. The [replay](../bench/vldb/layout_study.py)
retains all signed paired differences and all unresolved positions.

| Fixture | Timer | Query | 500 cap | Gap ms | Wider spread ms |
| --- | --- | --- | --- | ---: | ---: |
| BSBM-like | `http_warm` | `bi_q4_expr_not_exists` | faster | 0.384 | 0.277 |

Only one of 28 query and timer combinations cleared this screen.
None of the twelve interface totals did. The [earlier
regression](pos-call-study.md) on the same BSBM-like query was in
the cold measurements. Here neither cold comparison cleared the
screen. This does not establish a stable latency gain or loss.

## Complete panel

Bytes include the manifest, dictionary and all four indexes. Build rates
are in millions of triples per second. RSS and sampled temporary peaks are
in MiB. Sampling can miss short-lived files. See the
[summary](../bench/results/shared-layout-v4/summary.json) for verification
time, allocated bytes, per-request tails, worker memory, throughput and
all outcomes.

| Fixture | Arm | B/triple | M triples/s | CPU s | RSS / temp | Rust ms | HTTP ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| WatDiv-like | `main` | 12.060 | 1.550 | 7.924 | 321.5 / 211.9 | 113.3 / 58.7 | 189.0 / 127.3 |
| WatDiv-like | `cap500` | 8.644 | 1.445 | 7.454 | 297.6 / 211.9 | 106.6 / 60.4 | 182.7 / 128.0 |
| WatDiv-like | `profile500` | 8.644 | 1.464 | 7.423 | 321.3 / 211.9 | 104.6 / 60.4 | 180.1 / 125.6 |
| WatDiv-like | `cap1000` | 8.405 | 1.447 | 7.438 | 304.2 / 211.9 | 106.7 / 60.2 | 180.2 / 126.9 |
| WatDiv-like | `profile1000` | 8.405 | 1.464 | 7.405 | 299.6 / 211.9 | 105.8 / 61.1 | 181.4 / 123.4 |
| BSBM-like | `main` | 13.353 | 1.582 | 17.763 | 302.2 / 526.8 | 503.2 / 181.7 | 484.8 / 184.7 |
| BSBM-like | `cap500` | 9.842 | 1.477 | 16.012 | 301.8 / 421.5 | 367.8 / 181.0 | 372.7 / 187.3 |
| BSBM-like | `profile500` | 9.842 | 1.503 | 15.905 | 313.6 / 421.5 | 363.0 / 181.9 | 364.0 / 184.9 |
| BSBM-like | `cap1000` | 9.682 | 1.480 | 15.997 | 293.2 / 421.5 | 380.3 / 180.0 | 391.8 / 187.7 |
| BSBM-like | `profile1000` | 9.682 | 1.500 | 15.921 | 325.2 / 421.5 | 385.0 / 180.8 | 386.6 / 187.2 |
| LUBM-like | `main` | 14.714 | 1.231 | 22.136 | 444.4 / 556.2 | 392.5 / 218.8 | 864.0 / 629.1 |
| LUBM-like | `cap500` | 9.574 | 1.168 | 20.395 | 441.3 / 527.9 | 376.7 / 221.0 | 870.7 / 615.1 |
| LUBM-like | `profile500` | 9.574 | 1.184 | 20.269 | 428.5 / 527.9 | 379.0 / 219.5 | 868.3 / 629.0 |
| LUBM-like | `cap1000` | 9.509 | 1.165 | 20.386 | 424.1 / 527.9 | 388.0 / 222.9 | 878.9 / 626.0 |
| LUBM-like | `profile1000` | 9.509 | 1.181 | 20.299 | 442.8 / 527.9 | 393.4 / 223.1 | 893.7 / 636.9 |

## Reproduction

```sh
python3 -B -m unittest discover -s bench/vldb -p test_layout_report.py
python3 -B bench/vldb/layout_study.py shared-layout-v4 | cmp bench/results/shared-layout-v4/summary.json -
```

For a new capture use the [build instructions](shared-layout-study.md)
for the two revisions above. In the `684f030f` driver checkout, set
`bin` to their parent directory. This historical driver predates the
explicit fast V5 switch. The replay accepts its older schema only on a
pinned archive with the independent frame audit.

```sh
export RAYON_NUM_THREADS=4
python3 -B bench/vldb/workload.py fixtures
for suite in watdiv bsbm lubm; do
  case "$suite" in
    watdiv) rows=4291667 ;;
    bsbm) rows=9207080 ;;
    lubm) rows=9720000 ;;
  esac
  python3 -B bench/vldb/layout_trials.py "fixtures/$suite.nt" "synthetic:$suite" "$rows" "result-$suite" \
    --main "$bin/ba0afc6d" --cap "$bin/815b3486" --profile "$bin/815b3486" \
    --arms main cap500 profile500 cap1000 profile1000 --frame-windows 512 --blocks 2 --query-blocks 1 --runs 5
done
```
