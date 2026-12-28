# Rerun of the matched PSO joins

**With fence filtering requested, skewed joins had lower summed times in every block of the rerun.** Rust ID totals fell 27.20% on the first pass and 36.88% on repeat. HTTP totals fell 6.71% and 6.62%. The HTTP maximum on repeat still rose. Six of the eight dense and mixture comparisons changed direction between runs.

This appendix compares the original acquisition in `RESULTS.md` with a separate rerun. *Rerun* means a second acquisition. *Repeat* means the second pass through four queries in one worker. The two grades have identical schedule and expected-answer digests. Each grade records 108 clean workers and 864 of 864 successful answer checks. Each request returned 40,960 rows. No timing from one run enters an estimate for the other.

## The four skew comparisons

The `off` and `fence` arms use the candidate build with the switch unset and with `TL_MERGE_SIP=fence`, respectively. The percentage change is 100 × (fence time / off time − 1), using the sum of 24 request durations in a cell. Positive percentages mean more time. The grade's `speedup` uses the reciprocal time ratio. Each block contains four matched requests in the same phase order. A slower block has a higher four-request sum. The arrows in the count columns run from the original acquisition to the rerun.

| API | Pass | Original | Rerun | Slower calls of 24 | Slower blocks of 6 | Rerun omitting one block |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Rust IDs | first | −28.15% | −27.20% | 2 → 2 | 0 → 0 | −28.08% to −26.52% |
| Rust IDs | repeat | −34.77% | −36.88% | 0 → 0 | 0 → 0 | −38.48% to −35.53% |
| HTTP | first | −10.01% | −6.71% | 6 → 4 | 0 → 0 | −7.60% to −6.16% |
| HTTP | repeat | −0.59% | −6.62% | 7 → 1 | 2 → 0 | −7.45% to −6.18% |

The final column gives the range after omitting each block in turn. Comparing the same 24 scheduled positions across runs, the fence arm was faster in both runs at 21 positions on first-pass IDs and all 24 on repeat IDs. The corresponding HTTP counts were 17 and 16. These counts describe overlap between the two sets of wins.

**Repeat HTTP changed the most.** The original advantage was 0.590 ms across 24 calls. In the rerun it was 6.500 ms. In the original run the fence total was 2.05% higher when the fence worker preceded the off worker and 0.63% higher when the first position of each repeat pass was omitted. Both rerun checks favored the fence arm.

| API | Pass | Rerun totals in ms, off → fence | Fence before off | Fence after off | Omit first position |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust IDs | first | 34.942003 → 25.438333 | −27.27% | −27.13% | −14.13% |
| Rust IDs | repeat | 23.475125 → 14.817457 | −35.17% | −38.45% | −35.25% |
| HTTP | first | 151.907458 → 141.721913 | −6.50% | −6.92% | −3.33% |
| HTTP | repeat | 98.256458 → 91.756415 | −5.26% | −8.02% | −7.05% |

The before and after columns split the six blocks into groups of three. Omitting the first position retains 18 calls per arm. On first-pass IDs this reduced the observed difference from 27.20% to 14.13%. On repeat IDs it changed the difference from 36.88% to 35.25%.

### Omitting a block and a query phase together

As a post hoc sensitivity check, remove one whole block and one phase from the remaining five blocks in both arms. Use the phase label, which rotates through the four positions. This leaves 15 pairs per calculation. The six blocks and four labels give 24 overlapping choices. Recompute the percentage on each retained set. The table gives the range and counts how often the fence total was higher.

| API | Pass | Original range | Rerun range | Higher in original | Higher in rerun |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust IDs | first | −30.97% to −21.79% | −30.67% to −22.61% | 0/24 | 0/24 |
| Rust IDs | repeat | −36.50% to −32.37% | −40.25% to −33.75% | 0/24 | 0/24 |
| HTTP | first | −13.93% to −3.99% | −9.16% to −4.97% | 0/24 | 0/24 |
| HTTP | repeat | −6.05% to +2.96% | −7.97% to −5.67% | 11/24 | 0/24 |

In the original repeat HTTP comparison, 11 choices reversed the direction. In the rerun, every retained set favored the fence arm across all four comparisons. The ranges reflect the specific measured cases and schedule.

## Tails and controls

There were 24 calls per arm in each cell, so nearest-rank p99 equals the maximum. On repeat skew HTTP this statistic rose 36.17% in the original run and **0.52% in the rerun**. In the rerun, 23 of 24 matched calls were faster. The sole slower call was phase 1 in block 4, at 4.394250 ms with the switch compared with 4.271625 ms without it. The off arm's maximum came from phase 2 in that block at 4.371416 ms. The 0.52% increase compares these two maxima. The matched phase 1 increase was 2.87%.

The baseline `main` and the candidate `off` both leave the switch unset. The difference between them includes the build change. In the rerun, the skew repeat ID totals differed by only 0.08% between these arms, while the maximum rose 40.37% from `main` to `off`. Against `off` the fence maximum fell 49.41%. Against `main` it fell 28.98%.

For each arm comparison the right arm is measured against the left. Parentheses give the number of slower right-arm calls out of 24 on the API clock. The final column compares the two maxima. All columns except the one marked original refer to the rerun.

| API | Layout | Pass | Original off → fence | Off → fence | Main → off | Main → fence | Off → fence p99 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Rust IDs | skew | first | −28.15% | −27.20% (2) | −0.34% (12) | −27.44% (2) | −43.61% |
| Rust IDs | skew | repeat | −34.77% | −36.88% (0) | −0.08% (6) | −36.93% (0) | −49.41% |
| Rust IDs | dense | first | +0.08% | −2.29% (10) | +3.63% (18) | +1.26% (15) | −17.77% |
| Rust IDs | dense | repeat | +3.12% | +4.23% (16) | −2.36% (16) | +1.78% (19) | +4.95% |
| Rust IDs | mixture | first | −3.13% | +2.67% (16) | −0.95% (14) | +1.69% (18) | +0.50% |
| Rust IDs | mixture | repeat | +4.46% | −0.38% (14) | +3.72% (20) | +3.32% (20) | −9.22% |
| HTTP | skew | first | −10.01% | −6.71% (4) | −2.22% (8) | −8.78% (2) | −10.03% |
| HTTP | skew | repeat | −0.59% | −6.62% (1) | −2.06% (5) | −8.54% (3) | +0.52% |
| HTTP | dense | first | +3.63% | −0.86% (12) | +1.23% (12) | +0.36% (13) | −1.87% |
| HTTP | dense | repeat | +2.61% | +1.92% (11) | −1.43% (6) | +0.46% (7) | +32.02% |
| HTTP | mixture | first | +2.34% | −3.49% (9) | +2.19% (12) | −1.37% (8) | −6.37% |
| HTTP | mixture | repeat | −1.11% | +1.90% (15) | −2.08% (11) | −0.22% (16) | −4.26% |

The two dense repeat cells had higher fence totals in both runs. The other six controls changed sign. On mixture repeat HTTP, the rerun fence total was 1.90% higher than `off` and 0.22% lower than `main`.

**Dense repeat HTTP had the rerun's largest off-to-fence increase in p99.** It went from 4.660375 to 6.152750 ms. The slowest fence response occurred in block 5, phase 0. The matched pair contributed 1.824250 ms of the 1.965079 ms total increase. Omitting just that pair would leave a 0.14% higher total and a 0.51% lower maximum. The reported estimates retain the pair.

## Rerun request times and throughput

The Rust ID clock stops at ID return, before typed output. HTTP measures the local POST through receipt of the complete response body. Each pass in the table comprises six workers × four requests. Each arm returned 87,491,808 bytes per cell. The active rate is 24 divided by the total on that API's clock in seconds. The percentiles use ranks 12, 23 and 24. All durations below are milliseconds.

| API | Layout | Arm | First total | First p50 / p95 / p99 | First q/s | Repeat total | Repeat p50 / p95 / p99 | Repeat q/s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust IDs | skew | main | 35.061 | 1.118 / 2.591 / 2.618 | 684.5 | 23.494 | 0.972 / 1.104 / 1.143 | 1021.5 |
| Rust IDs | skew | off | 34.942 | 1.089 / 2.599 / 2.622 | 686.9 | 23.475 | 0.927 / 1.260 / 1.605 | 1022.4 |
| Rust IDs | skew | fence | 25.438 | 0.915 / 1.467 / 1.479 | 943.5 | 14.817 | 0.605 / 0.774 / 0.812 | 1619.7 |
| Rust IDs | dense | main | 36.409 | 1.062 / 2.770 / 3.375 | 659.2 | 24.079 | 0.939 / 1.369 / 1.568 | 996.7 |
| Rust IDs | dense | off | 37.731 | 1.106 / 2.860 / 3.450 | 636.1 | 23.511 | 0.975 / 1.056 / 1.237 | 1020.8 |
| Rust IDs | dense | fence | 36.867 | 1.109 / 2.799 / 2.837 | 651.0 | 24.507 | 0.993 / 1.215 / 1.298 | 979.3 |
| Rust IDs | mixture | main | 36.305 | 1.104 / 2.666 / 2.770 | 661.1 | 23.169 | 0.924 / 1.189 / 1.253 | 1035.9 |
| Rust IDs | mixture | off | 35.959 | 1.084 / 2.662 / 2.674 | 667.4 | 24.031 | 0.972 / 1.102 / 1.314 | 998.7 |
| Rust IDs | mixture | fence | 36.918 | 1.148 / 2.680 / 2.688 | 650.1 | 23.939 | 0.963 / 1.158 / 1.193 | 1002.6 |
| HTTP | skew | main | 155.362 | 5.416 / 9.785 / 9.905 | 154.5 | 100.322 | 4.161 / 4.391 / 4.572 | 239.2 |
| HTTP | skew | off | 151.907 | 5.283 / 9.531 / 9.534 | 158.0 | 98.256 | 4.071 / 4.272 / 4.371 | 244.3 |
| HTTP | skew | fence | 141.722 | 5.127 / 8.401 / 8.578 | 169.3 | 91.756 | 3.798 / 4.124 / 4.394 | 261.6 |
| HTTP | dense | main | 161.824 | 4.956 / 12.456 / 12.500 | 148.3 | 104.100 | 4.331 / 4.599 / 4.865 | 230.5 |
| HTTP | dense | off | 163.812 | 4.999 / 12.374 / 12.771 | 146.5 | 102.609 | 4.250 / 4.564 / 4.660 | 233.9 |
| HTTP | dense | fence | 162.411 | 4.829 / 12.490 / 12.532 | 147.8 | 104.574 | 4.233 / 4.637 / 6.153 | 229.5 |
| HTTP | mixture | main | 158.356 | 5.144 / 11.015 / 11.379 | 151.6 | 105.077 | 4.260 / 4.993 / 5.254 | 228.4 |
| HTTP | mixture | off | 161.826 | 5.247 / 11.132 / 12.098 | 148.3 | 102.892 | 4.186 / 4.582 / 5.380 | 233.3 |
| HTTP | mixture | fence | 156.181 | 5.070 / 10.947 / 11.327 | 153.7 | 104.848 | 4.263 / 5.113 / 5.151 | 228.9 |

The harness also measured time through collection of the response bytes. For Rust IDs this includes typed output and pipe transfer. On skew, these totals were 5.67% lower on the first pass and 7.91% lower on repeat from `off` to `fence`. The corresponding HTTP differences were 6.64% and 6.49% lower.

## Rerun worker lifetimes and memory

Each entry lists **main / off / fence**. Session time sums six workers including startup, both passes, saving and hashing responses, and shutdown. Whole-session throughput divides 48 by that sum in seconds. Peak resident set size (RSS) covers the entire child lifetime. The table gives the median and largest of six worker peaks for each arm.

| API | Layout | Session total ms | Whole-session q/s | Median peak RSS MiB | Largest peak RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust IDs | skew | 484.351 / 475.282 / 462.239 | 99.10 / 100.99 / 103.84 | 29.70 / 28.92 / 30.15 | 33.70 / 31.97 / 32.39 |
| Rust IDs | dense | 495.788 / 490.488 / 497.022 | 96.82 / 97.86 / 96.58 | 29.67 / 31.42 / 31.19 | 32.23 / 32.39 / 32.55 |
| Rust IDs | mixture | 493.765 / 482.045 / 484.572 | 97.21 / 99.58 / 99.06 | 29.57 / 30.19 / 28.96 | 33.56 / 32.45 / 31.30 |
| HTTP | skew | 535.893 / 532.010 / 511.085 | 89.57 / 90.22 / 93.92 | 27.36 / 27.16 / 27.48 | 27.53 / 28.30 / 28.27 |
| HTTP | dense | 545.488 / 543.872 / 552.829 | 87.99 / 88.26 / 86.83 | 26.77 / 26.88 / 26.81 | 28.00 / 28.48 / 28.56 |
| HTTP | mixture | 542.771 / 544.297 / 544.303 | 88.44 / 88.19 / 88.19 | 27.09 / 27.34 / 27.52 | 27.91 / 28.08 / 28.02 |

From `off` to `fence`, skew whole-session throughput increased 2.82% on IDs and 4.09% on HTTP. The largest RSS rose by 0.42 MiB on IDs and fell by 0.03 MiB on HTTP. No skew worker recorded a major page fault in the rerun. In the controls one dense ID worker recorded 16 and two mixture HTTP workers recorded 18 between them. The counters cannot identify a particular request. Every worker remains in the analysis.

## Scope

The schedule uses each of the six arm orders once per layout and API. The same schedule in both runs preserves any association between phase order, worker order and block number. The first four calls share one worker, and the repeat inherits that worker's cache history. A first pass carries no guarantee of cold operating-system caches. The order splits and omissions are descriptive checks.

The timing records do not identify per-call filter acceptance or physical reads. Separate EXPLAIN observations describe their own executions. These synthetic layouts show where the recorded times differed. They cannot isolate the mechanism, predict the prevalence of useful filtering in production, or justify a default change.
