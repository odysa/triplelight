# Reverse-list admission and intersection replay

**The extra 29 postings covered no additional direct requests on this packet.**
The intersection variant made 38 directory lookups per proof and never found both operands.
All four succinct readers violated the 1.5× per-operation criterion and timed out in both
broad-scan proofs. This run tests isolated relation operations over opaque IDs.
It gives no SPARQL latency or full-database size result.

## Reproduce

Use Python 3.11+ from the repository root with the [archived 100M oracle](../unified-scale-01/receipts.json.gz) available
to the [official verifier](../../vldb/unified/trial/reverse_study/full_packet.py).
The commands create a fresh directory for the tables and report.

```sh
WORK=$(mktemp -d)
R=bench/results/unified-reverse-01
S=bench/vldb/unified/trial/reverse_study
PIN=36d09de93abdd9fac60347010485ed40a8946393219db34d7c6e729aa14e4be2
python3 -B "$S/full_packet.py" audit "$R/tier.json.gz" --sha256 "$PIN" --tables "$WORK/tables"
python3 -IB "$R/tier_analysis.py" "$WORK/tables" "$WORK/report"
python3 -IB "$R/test_tier_analysis.py" "$WORK/tables" -v
```

The pin covers the uncompressed JSON. The official audit checks the registered
source, jobs, expected answers and image receipts. The [analysis](tier_analysis.py)
uses only its `starts.tsv`, `processes.tsv`, `events.tsv`, `regressions.tsv` and
`summary.json`. It pins these files in that order by hashing the concatenated
binary SHA-256 digests after CRLF normalization. It recomputes paired counts
from the events and checks them against the official regressions. The
[tests](test_tier_analysis.py) cover all seven generated tables, including
the negative outcomes. No images or executable are needed for this replay.

The experiment used a 10-core M1 Max, 64 GiB, Darwin arm64 and worker revision
`62832db04fb8ef9072c4cb6e025af2e3021ad5ee`. The registered executable SHA-256 is
`70afe71d1e1b3faf783968d5d47262d2d478b05dbbd099a3de4a089c870dfa8b`.
The 100,000,000-row subject–predicate–object projection SHA-256 is
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.
The worker revision and hardware description are run provenance. The tables
alone cannot establish the build lineage or reproduce the measurements.

## Orders, denominators and failures

A is the production relation adapter. D-fixed is the compact base. D-lists adds
coarse reverse postings. D-tier adds finer admission, and D-tier-meet enables
direct intersection when both operands hit.

Trial 0 launched A, D-fixed, D-lists, D-tier and D-tier-meet in that order.
Trial 1 reversed the launch order. Each launch built its own image and ran two
packets. The targeted packet retained the original 697 slots in both trials.
The 58 broad requests ran forwards in trial 0 and backwards in trial 1.
Labels always refer to the original zero-based positions.

An ordered proof checks SHA-256, fold, row count and scalar. A successful
packet then runs twice in a separate process, checking fold, row count and
scalar. First and warm share an open image. File residency is unknown. Each
build and target process had 600 s. Each broad process had 180 s.

* All ten builds succeeded. All 6,970 target proof operations, 6,970 first timings and
  6,970 warm timings completed. There were no wrong results or unresolved clocks.
* A completed all 116 broad proof operations and both timed passes. Each D arm completed
  27 forward proof operations, timed out at label 27 (20,134,879 expected rows), then
  blocked 30. In reverse order each timed out immediately at label 57
  (100,000,000 rows), blocking 57. Across all broad proofs that gives
  224 completed, 8 timed out and 348 blocked. Each timed pass had 116
  completed and 464 blocked. The deadline covers a process, so it cannot
  be assigned as an individual query latency.
* Each D versus A comparison has 2,788 resolved targeted pairs and 232
  unavailable broad pairs out of 3,020. A missing result, failed packet or
  zero clock cannot pass a slowdown bound. Complete-window statistics stay
  blank for incomplete windows. `coverage.tsv` keeps every verdict, and
  repeats the shared timed process measurements for first and warm.

## Paired target results

The four entries in each series are trial 0 first, trial 0 warm, trial 1
first and trial 1 warm. Each entry has 697 occurrences. An exceedance means
`2 × D_ns > 3 × A_ns`. The secondary count also requires over 100,000 ns
extra. All occurrences, including duplicates, remain in the primary count.

| Reader | Exceedances by pass | Over 1.5× / 2,788 | Also over 100 µs extra | Labels over in all four / 697 |
|---|---|---:|---:|---:|
| D-fixed | 610 / 620 / 614 / 624 | 2,468 (88.52%) | 111 | 594 |
| D-lists | 569 / 602 / 596 / 606 | 2,373 (85.11%) | 70 | 556 |
| D-tier | 570 / 601 / 591 / 606 | 2,368 (84.94%) | 60 | 557 |
| D-tier-meet | 603 / 602 / 592 / 608 | 2,405 (86.26%) | 76 | 575 |

| Reader | Sum of operation times (ms) | Individual-operation p99 (ms) |
|---|---|---|
| A | 433.01 / 448.62 / 433.84 / 435.20 | 38.29 / 38.63 / 38.34 / 38.59 |
| D-fixed | 45,830.30 / 45,780.38 / 45,586.10 / 45,709.52 | 32.02 / 31.90 / 32.50 / 31.28 |
| D-lists | 352.32 / 352.62 / 359.39 / 352.21 | 17.41 / 17.42 / 18.44 / 17.38 |
| D-tier | 355.07 / 352.45 / 359.07 / 354.84 | 17.49 / 17.46 / 17.97 / 17.46 |
| D-tier-meet | 361.16 / 354.02 / 353.86 / 349.67 | 18.30 / 18.03 / 17.88 / 17.46 |

`frequency.tsv` counts repeated labels. `comparisons.tsv` separates each
trial, packet, pass and control. Speedup divides the control sum by the
candidate sum. The p99 uses nearest rank on each arm's individual times,
so four exceptionally slow operations can fall above it. The A-relative
maximum factor occurred at label 442 in all 16 target comparisons. For
the three list variants the largest absolute lag occurred at 454 or 576.

Labels 430, 478, 540 and 612 are **one** 2,975,397-subject posting, scanned
twice and traversed in reverse-index order twice. D-tier's proof charges
6,219,426 logical bytes per operation versus 19,293,959,304 for D-fixed.
The four together took 67.50–68.23 ms on D-tier versus 156.58–158.56 ms
on A. For the remaining 693 operations, A/D-tier was 0.962 / 1.021 /
0.952 / 0.963. The first-occurrence subset also has 693 operations but
retains one of each repeated shape. Its A/D-tier was 1.108 / 1.165 /
1.097 / 1.113. The two subsets answer different questions.

## Directory behavior and four missed keys

The [admission rule](../../vldb/unified/trial/reverse_study/tiered.md)
preserves coarse admissions and spends remaining space on candidates
ranked by forecast. On each target proof, all three list variants hit
the same 20 of 170 direct prefix requests. Of 102 intersections and
intersection counts, D-tier-meet probed 34. Four saw one hit and none
saw two. The total logical charge across these 102 rose from 100,828,920
to 100,832,568 bytes. The ratio of D-tier to D-tier-meet time sums was
0.983 / 0.996 / 1.015 / 1.015. Both the direct intersection benefit and
its cost on actual two-hit requests remain unmeasured here.

`probes.tsv` counts proof lookups. `draws.tsv` links the 17 registered scan
and reverse draws to their intersection and count labels. `misses.tsv`
selects every D-tier scan miss at or above the fine stride of 1,526 by
degree, independently of timings. Each row below summarizes eight paired
observations for D-tier versus A, across two labels, two trials and two
passes. All 32 exceeded both thresholds.

| Scan / reverse | Subjects | Logical bytes per D-tier traversal | Extra time vs A (ms) |
|---|---:|---:|---:|
| 412 / 513 | 3,661 | 24,121,232 | 17.27–17.95 |
| 424 / 531 | 5,160 | 33,583,472 | 24.75–25.31 |
| 442 / 558 | 1,992 | 12,691,424 | 9.85–10.31 |
| 454 / 576 | 12,138 | 79,975,096 | 47.26–47.70 |

Degree alone does not establish sample eligibility, forecast rank or
the reason an individual candidate was omitted. Logical charges include
repeated accesses and cannot be interpreted as filesystem or device I/O.

## Storage, build and memory

Values separated by a slash give trials 0 and 1. `builds.tsv` includes
component charges, build phase times, wall time and sampled temporary space.
RSS is the peak of the corresponding process. The timed RSS here covers both
target passes. Build and query peaks occur in separate processes.

| Reader | Image bytes | Extra vs D-fixed | Build wall (s) | Build RSS (GiB) | Target timed RSS (GiB) |
|---|---:|---:|---:|---:|---:|
| A | 2,075,879,068 | — | 51.60 / 51.15 | 2.391 / 2.390 | 2.208 / 2.208 |
| D-fixed | 591,775,560 | 0 | 53.14 / 59.84 | 6.916 / 6.918 | 1.107 / 1.107 |
| D-lists | 599,876,474 | 8,100,914 | 61.19 / 61.60 | 6.623 / 6.933 | 1.123 / 1.123 |
| D-tier | 615,444,384 | 23,668,824 | 61.90 / 64.45 | 6.939 / 6.939 | 1.152 / 1.152 |
| D-tier-meet | 615,444,384 | 23,668,824 | 59.19 / 58.26 | 6.945 / 6.940 | 1.152 / 1.152 |

Each reader reproduced its image digest across launches. Both tier readers
shared digest `32f883d5b597f31afd091ff1eead2f0d333837614113079889251d4003577962`.
Going from two to 31 postings spent an additional 15,567,910 bytes, leaving
2,198 bytes under the 23,671,022-byte cap (floor of D-fixed / 25). This cap
covers the persistent relation index. The denominator excludes dictionaries,
statistics, input, construction scratch and resident memory. Temporary sampling
can miss short peaks. The two opposite launch orders are descriptive controls
on one projection. The tier design followed the initial observations, and the
registration here remains separate from `initial.json.gz`.
