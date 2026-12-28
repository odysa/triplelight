# Opt-in replication of the grouped WAL query study

With the same candidate binary, enabling bounded successor search took **0.003669 times** the default query time on upper-1024 by median paired warm ratio. On lower-1024, with identical answers, the corresponding ratio was **0.958931**. This replicates a selected synthetic workload. It does not establish a generally safe default.

A is the original executable from the grouped study. O is the new executable with the switch unset. B is that same executable with `TL_WAL_SEEK=bounded`. All measurements here are fresh. B/O isolates the switch, B/A compares the enabled build to the original, and O/A checks the unset build. Ratios divide the named numerator by its matched denominator. Lower is faster.

## Matched results

Each of 12 blocks used three fresh single-worker processes. Every permutation occurred twice. Each process opened the same 30 read-only snapshots in matched order, ran the four SELECTs once per opening, then repeated them twice. Times below cover the native query call. Sum within arm and block, divide, then summarize the 12 ratios. GM denotes the geometric mean.

| Warm selection | Calls per arm per block | B/O | B/A | O/A |
|---|---:|---:|---:|---:|
| Primary upper-1024 objects, median | 6 | 0.003669 | 0.003682 | 1.004031 |
| Primary faster blocks out of 12 | 6 | 12 | 12 | 2 |
| All cases, median | 240 | 0.015057 | 0.015080 | 1.004313 |
| Excluding upper-1024, GM | 232 | 0.022870 | 0.022871 | 1.000061 |
| Subject controls, GM | 60 | 0.677744 | 0.652114 | 0.962183 |
| Pristine, GM | 24 | 1.010453 | 0.958419 | 0.948505 |
| Unrelated, GM | 24 | 0.988563 | 0.960153 | 0.971262 |
| Pristine-128 all queries, GM | 8 | 1.004338 | 0.958640 | 0.954499 |
| Pristine-128 objects, GM | 6 | 1.004839 | 0.958889 | 0.954272 |

Median primary sums were 1,502.633 ms for A, 1,511.715 ms for O and 5.536 ms for B. Whole-process wall medians were 5.70, 5.71 and 0.185 seconds respectively. Including serialization gave primary warm median B/O 0.003804.

The plan required exact answers, primary median ≤ 0.5 and at least 11 wins for both enabled contrasts. Pooled GM ceilings of 1.05 applied separately outside upper-1024 and on subject controls for those contrasts, and separately on pristine and unrelated for all three. All passed. Pristine-128 alone had no gate. Its object median B/O was 1.007690 with seven slower blocks.

## Tails and losses

Slower counts compare matched query calls. Percentiles use nearest rank within arm and block and show the median paired percentile ratio across all queries. First uses 120 calls per block and warm uses 240. The primary warm p95 and p99 both select the maximum of six.

| Contrast and pass | Slower / paired calls | Ties | Slower subject controls | p50 | p95 | p99 |
|---|---:|---:|---:|---:|---:|---:|
| B/O first | 223 / 1440 | 0 | 85 / 360 | 0.527085 | 0.008037 | 0.004853 |
| B/O warm | 409 / 2880 | 7 | 143 / 720 | 0.509604 | 0.007577 | 0.004615 |
| B/A first | 183 / 1440 | 1 | 89 / 360 | 0.511779 | 0.007951 | 0.004825 |
| B/A warm | 238 / 2880 | 10 | 118 / 720 | 0.489716 | 0.007511 | 0.004685 |
| O/A first | 627 / 1440 | 2 | 164 / 360 | 0.977576 | 1.002786 | 1.009185 |
| O/A warm | 1124 / 2880 | 12 | 294 / 720 | 0.955333 | 1.004702 | 1.004372 |

The largest first-call losses occurred on subject controls. On tie-257, B took 4.833 ms versus 0.173 for O and 0.154 for A. On pristine-1024, O took 8.156 ms versus 0.207 for A. The largest warm B/O increase was 100,125 ns on pristine-257 bag. The largest relative increase was 4.063× on upper-128 full, from 14,542 to 59,083 ns. Warm case–query GMs exceeded one in 16, 4 and 38 of 120 cells for B/O, B/A and O/A respectively. The worst were 1.050905, 1.041569 and 1.105736. The largest warm O/A loss by duration was 11.068 ms on upper-1024 bag. Both absolute and relative maxima for every contrast are in `report.json`.

Upper, zip and tie consumed 99.09% of O's warm time. Excluding all three post hoc gave median B/O 0.914904. Equal weighting of cases gave GM 0.190722 and median case GM 0.835982. Calls and contrasts share inputs. The histories were already known and first pass does not imply cold storage.

## Replay

Keep the original study in sibling directory `../grouped/`. Run here with Python 3.12 and the standard library.

    shasum -a 256 -c SHA256SUMS
    python3.12 -IBS confirm.py
    python3.12 -IBS test_confirm.py

The replay verifies shared code, queries and reference files by digest. It checks the same rotated order, 120 Jena references and 24 exact answer classes as the grouped study. Ordered and bag group by object, set counts distinct objects and full groups by subject. Every native length and digest matched the modeled ordered typed result. Three separate qualification processes contributed 1,080 checks excluded from estimates. The 36 measured processes contributed 1,080 openings and 12,960 calls. Pair counts reuse these calls. No observations were dropped from either stage.

`calls.tsv.gz` retains both stages and all durations. Admission repeats on 12 rows and is counted once per opening. `sessions.tsv` gives elapsed centiseconds and peak resident bytes. `--show report` and `--show breakdown` reproduce the JSON and uncompressed table. The latter covers all selections for query alone and query plus encoding. Duration columns use ns. Num and den identify the ratio arms. Order splits compare their relative process positions. Other definitions follow the sibling study. Acquisition and fixture construction are separate.
