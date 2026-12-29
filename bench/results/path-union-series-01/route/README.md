# Predicate routing reduced probes. Latency gains remained elusive.

For `?x (:p|:q)+ ?x`, only vertices on a directed cycle can return to themselves. During candidate collection, one predicate cursor may prove that a subject has no outgoing edge with that label. Can the search reuse this fact to skip work?

**Passive routing saved 197 of 3,368 logical seeks on the small panel and 1,505 of 26,545 on the expanded panel.** Its paired time ratio fell below one in all eight ordinary comparisons. The closest was 0.99989, effectively a tie. An extra survey of stale cursors cut aggregate probes further, but added 257 probes per query on fully overlapping labels. Both policies should remain opt-in.

## What the counters say

T searches compressed candidate IDs. R uses those same IDs and directs lookups when existing cursor positions certify a single outgoing predicate. V can pay for an extra seek to resolve an uncertain position. The other controls are stock S, the patched executable with the selector absent U, and the indexed raw-ID search I.

The table counts one diagnostic call per timed query **per API**. Rust IDs and HTTP agreed exactly. The first two panels each have 11 queries. The separate adversary has eight. The registered mechanism comparison is **V minus R**. Negative deltas mean fewer seeks.

| Panel | T total | R total | V total | V−R fill | Survey | V−R edge | V−R total | Cheaper / tied / costlier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Small | 3,368 | 3,171 | 3,116 | −144 | +164 | −75 | −55 | 4 / 6 / 1 |
| Expanded | 26,545 | 25,040 | 24,585 | −1,145 | +1,298 | −608 | −455 | 4 / 6 / 1 |
| Adversary | 13,026 | 11,480 | 11,350 | −428 | +942 | −644 | −130 | 4 / 2 / 2 |

The [adoption counts](adoption.tsv) distinguish three steps. On expanded, R saw 1,513 single-predicate subjects among 3,596 binary candidates. It directed 1,593 lookups. Only 1,505 saved a seek because the original search could already stop on a first-arm hit. Surveying also shifts some future candidate probes into the present. Counting only adjacency savings would overstate its benefit.

Each [adversarial query](evidence/synthetic/adversary.py) returns 258 sorted vertices in 129 two-cycles. Swapping the labels leaves answers unchanged. The following [observed costs](probes.tsv) show why label order and overlap matter.

| Pattern | R directed | R−T | V−R | Swapped R directed | Swapped R−T | Swapped V−R |
|---|---:|---:|---:|---:|---:|---:|
| Alternating | 257 | −257 | −257 | 257 | −257 | −128 |
| Both labels | 0 | 0 | +257 | 0 | 0 | +257 |
| Single label | 514 | −385 | 0 | 514 | −514 | 0 |
| Period three | 89 | −89 | −116 | 44 | −44 | −143 |

## Exploratory timing

The primary latency comparison is **T/R**, the geometric mean of 12 paired ratios of summed native times. Above one favors the second arm. First and repeat are passes in the same fresh process. The OS page cache was uncontrolled. The machine had active background services including `fseventsd` near one full core at the measurement boundaries.

| Panel | API | Pass | T/R | R/V | T/V | I/T | S/U | S/R | R wins vs T |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Small | HTTP | First | 0.96611 | 1.067 | 1.031 | 1.005 | 1.005 | 1.258 | 3/12 |
| Small | HTTP | Repeat | 0.95029 | 1.089 | 1.035 | 0.991 | 1.010 | 1.397 | 3/12 |
| Small | Rust IDs | First | 0.99989 | 1.015 | 1.014 | 0.887 | 0.962 | 3.533 | 6/12 |
| Small | Rust IDs | Repeat | 0.89181 | 1.076 | 0.960 | 0.979 | 1.028 | 4.613 | 4/12 |
| Expanded | HTTP | First | 0.96551 | 1.003 | 0.969 | 0.961 | 0.971 | 2.621 | 5/12 |
| Expanded | HTTP | Repeat | 0.93278 | 1.011 | 0.943 | 0.946 | 1.017 | 2.775 | 3/12 |
| Expanded | Rust IDs | First | 0.98579 | 0.994 | 0.979 | 0.844 | 0.992 | 6.691 | 4/12 |
| Expanded | Rust IDs | Repeat | 0.99826 | 1.023 | 1.021 | 0.815 | 0.995 | 7.832 | 6/12 |
| Adversary | HTTP | First | 0.99079 | 0.988 | 0.979 | 1.019 | 1.005 | 1.292 | 5/12 |
| Adversary | HTTP | Repeat | 1.04164 | 1.022 | 1.065 | 0.975 | 1.072 | 1.394 | 8/12 |
| Adversary | Rust IDs | First | 0.98853 | 1.026 | 1.014 | 0.968 | 0.999 | 1.767 | 4/12 |
| Adversary | Rust IDs | Repeat | 0.98091 | 0.994 | 0.975 | 0.980 | 0.985 | 1.927 | 5/12 |

R lost to T in 68 of 88 ordinary query, API and pass comparisons. Its worst T/R was 0.77426 on expanded Rust first, query `swapped`. V beat R in seven of eight ordinary aggregate comparisons but beat T in four. The raw-ID control I beat both routes in every expanded Rust block on both passes. On expanded Rust repeats, R was 7.832 times faster than stock yet delivered 7,896 serial queries/s at p99 535 µs, against I's 9,712 at p99 399 µs. The stock advantage alone cannot establish a routing benefit.

## What completed

[All 11,160 calls](coverage.tsv) ran in 564 workers. The main study had 8,688 verified answers and 72 memory refusals. The adversary had 2,400 verified answers. There were no wrong answers, timeouts or blocked calls. On the [336 budget challenges](pressure.tsv), I, T, R and V each answered 56 of 56. S and U each answered 20 and refused 36. Routing added no completions over T or I.

[Replay instructions and limitations](REPLAY.md) describe the clocks, retained raw observations, independent graph checks and reference coverage. [All 15 timing contrasts](contrasts.tsv), [every observed slowdown](regressions.tsv), [probe totals](mechanism.tsv) and [signed components](deltas.tsv) include the controls and adverse outcomes. These are synthetic experiments. They establish no cold-cache or billion-scale speedup.

Use a trusted copy of the root manifest. Run the offline verifier with CPython 3.12 or 3.14 and the standard library.

```sh
sh verify.sh python3.12
```
