# Skewed PSO joins had lower Rust ID times in every block with fence filtering enabled

On skewed data, the same build with `TL_MERGE_SIP=fence` took **28.15% less Rust ID time on the first pass and 34.77% less on repeat**. The HTTP totals were 10.01% and 0.59% lower. The repeat HTTP difference changed sign under small changes to the comparison. The repeat HTTP p95 and maximum both rose.

The panel used three synthetic degree distributions. All 108 timed workers completed their eight requests. All **864 responses** matched the expected typed answer bags, with 40,960 rows and 3,645,492 response bytes per call. For each layout and phase, the response digest was identical across workers and interfaces. The retained commitments permit checking those agreements. The launcher also checked the 12 expected bags against Apache Jena ARQ receipts before acquisition. A fresh review of individual terms requires the original responses or a new run.

## Four comparisons on skewed data

The `off` and `fence` arms used the same candidate binary for each API. Only `fence` requested the filter. Each row pairs requests by block, phase and position within the pass. The percentage is 100 × (fence total / off total − 1). A positive value means more time with the filter enabled. The grade's `speedup` field uses the reciprocal time ratio. A block loss means that its four calls took longer in total. The last column omits each block in turn and recomputes the change on the other five. It measures sensitivity to the recorded blocks.

| API | Pass | Off total ms | Fence total ms | Change | Slower calls | Slower blocks | Omit one block |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| IDs | first | 35.680419 | 25.637290 | −28.15% | 2/24 | 0/6 | −28.82% to −26.66% |
| IDs | repeat | 23.505581 | 15.332918 | −34.77% | 0/24 | 0/6 | −35.42% to −33.23% |
| HTTP | first | 163.819373 | 147.418042 | −10.01% | 6/24 | 0/6 | −11.30% to −6.81% |
| HTTP | repeat | 99.464163 | 98.874374 | −0.59% | 7/24 | 2/6 | −3.74% to +0.73% |

**Repeat HTTP warrants caution.** The difference was 0.590 ms across 24 calls. Its p95 rose from 4.565 to 4.880 ms and its p99 rose from 4.633 to 6.308 ms. When the fence worker preceded the off worker the total was 2.05% higher. When it followed, the total was 3.18% lower. Each split has only three blocks. Omitting the first call of every repeat pass left the fence total 0.63% higher. The analogous omission on first-pass IDs reduced the observed saving from 28.15% to 16.31%.

## What the activation checks established

Each graph has 32,768 subjects and 163,840 rows of the target predicate. Each drive selects 8,192 subjects. Dense subjects have degree five. In each skewed stripe of 512 subjects, one has degree 2,049 and the rest have degree one. The mixture alternates groups of four dense and four skewed stripes. Every phase returns the same number of rows. Changing the distribution also changes which subject ranges occupy the predicate–subject–object (PSO) blocks.

Before timing, 18 separate workers completed 72 qualification calls. A separate set of 36 disk EXPLAIN runs covered every combination of layout, arm and phase. Each passed the check for a merge with 8,192 input and 40,960 output rows. Only `fence` reported a merge-SIP decision.

* All four skew phases accepted one morsel. Phase 0 reported 641 blocks considered and 257 loaded. Each other phase reported 640 and 256. Every phase reported 384 skipped blocks and 160 fence hits.
* Dense and mixture each reported one decline per phase. Zero block totals on a decline reflect the scope of the counters. The ordinary merge can still read blocks. Neither `main` nor `off` emitted a request line.

Those decisions come from the separate EXPLAIN runs. The timed workers recorded no per-call activation or storage-read counters. The skipped counts describe the candidate scan and cannot establish physical device reads avoided, activation on every timed call or the cause of a timing difference.

## All arms and controls

`main` is the baseline build. Both `main` and `off` ran with the switch unset. Comparing these two captures differences between builds and runs. Comparing `main` with `fence` includes both the build change and the request. For each arrow below the percentage compares the right total to the left. Parentheses count slower right-arm calls out of 24 on the indicated API clock. These three contrasts reuse the same calls.

| API | Layout | Pass | Off → fence | Main → off | Main → fence |
| --- | --- | --- | ---: | ---: | ---: |
| IDs | dense | first | +0.08% (15) | −2.26% (13) | −2.18% (11) |
| IDs | dense | repeat | +3.12% (17) | +0.77% (12) | +3.92% (15) |
| IDs | skew | first | −28.15% (2) | +0.41% (13) | −27.85% (2) |
| IDs | skew | repeat | −34.77% (0) | −1.15% (13) | −35.52% (0) |
| IDs | mixture | first | −3.13% (13) | +3.45% (10) | +0.22% (14) |
| IDs | mixture | repeat | +4.46% (15) | +3.62% (15) | +8.24% (21) |
| HTTP | dense | first | +3.63% (17) | −4.81% (10) | −1.35% (14) |
| HTTP | dense | repeat | +2.61% (13) | −0.38% (12) | +2.22% (10) |
| HTTP | skew | first | −10.01% (6) | −0.03% (7) | −10.04% (4) |
| HTTP | skew | repeat | −0.59% (7) | −4.61% (6) | −5.17% (6) |
| HTTP | mixture | first | +2.34% (13) | −2.11% (8) | +0.19% (12) |
| HTTP | mixture | repeat | −1.11% (10) | −0.01% (13) | −1.12% (9) |

Six of the eight dense and mixture totals rose from `off` to `fence`. Both decreases changed sign for at least one single-block omission. The largest increase on those controls was 4.46% for repeat mixture IDs. The same cell rose 8.24% from `main` to `fence`, including a 3.62% difference between the two arms with the switch unset. For repeat skew HTTP, the 5.17% decrease from `main` to `fence` includes a 4.61% decrease from `main` to `off`.

## Request clocks and tails

Rust IDs uses the worker's `ids_ns` through ID return, before typed export. HTTP uses `http_ns` from sending a local POST through receipt of the complete body on a new connection. Active queries per second divide 24 by the sum of the corresponding request durations in seconds. Percentiles use nearest ranks 12, 23 and 24. Here p99 is the observed maximum. Times are milliseconds.

| API | Layout | Arm | First total | First p50 / p95 / p99 | First q/s | Repeat total | Repeat p50 / p95 / p99 | Repeat q/s |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| IDs | dense | main | 37.589 | 1.110 / 2.757 / 3.627 | 638.5 | 23.914 | 0.949 / 1.163 / 1.191 | 1003.6 |
| IDs | dense | off | 36.738 | 1.097 / 2.861 / 3.768 | 653.3 | 24.099 | 0.963 / 1.157 / 1.212 | 995.9 |
| IDs | dense | fence | 36.768 | 1.115 / 2.731 / 2.876 | 652.7 | 24.852 | 0.989 / 1.248 / 1.305 | 965.7 |
| IDs | skew | main | 35.535 | 1.104 / 2.543 / 2.602 | 675.4 | 23.778 | 0.944 / 1.196 / 1.281 | 1009.3 |
| IDs | skew | off | 35.680 | 1.119 / 2.530 / 2.633 | 672.6 | 23.506 | 0.945 / 1.097 / 1.156 | 1021.0 |
| IDs | skew | fence | 25.637 | 1.019 / 1.413 / 1.480 | 936.1 | 15.333 | 0.638 / 0.769 / 0.817 | 1565.3 |
| IDs | mixture | main | 35.584 | 1.069 / 2.629 / 2.648 | 674.5 | 23.094 | 0.931 / 1.113 / 1.169 | 1039.2 |
| IDs | mixture | off | 36.812 | 1.167 / 2.563 / 2.599 | 652.0 | 23.930 | 0.944 / 1.204 / 1.211 | 1002.9 |
| IDs | mixture | fence | 35.662 | 1.130 / 2.605 / 2.654 | 673.0 | 24.997 | 0.975 / 1.279 / 1.512 | 960.1 |
| HTTP | dense | main | 169.141 | 5.257 / 12.434 / 14.036 | 141.9 | 105.049 | 4.307 / 5.149 / 5.190 | 228.5 |
| HTTP | dense | off | 161.009 | 5.041 / 12.404 / 12.531 | 149.1 | 104.654 | 4.295 / 5.132 / 5.308 | 229.3 |
| HTTP | dense | fence | 166.854 | 5.388 / 12.664 / 13.154 | 143.8 | 107.385 | 4.256 / 5.739 / 5.990 | 223.5 |
| HTTP | skew | main | 163.870 | 5.851 / 9.765 / 9.837 | 146.5 | 104.266 | 4.205 / 5.411 / 5.458 | 230.2 |
| HTTP | skew | off | 163.819 | 5.455 / 9.607 / 13.525 | 146.5 | 99.464 | 4.099 / 4.565 / 4.633 | 241.3 |
| HTTP | skew | fence | 147.418 | 5.425 / 8.674 / 8.711 | 162.8 | 98.874 | 3.903 / 4.880 / 6.308 | 242.7 |
| HTTP | mixture | main | 161.809 | 5.414 / 11.147 / 11.210 | 148.3 | 105.176 | 4.259 / 4.711 / 5.179 | 228.2 |
| HTTP | mixture | off | 158.398 | 5.115 / 11.056 / 11.089 | 151.5 | 105.168 | 4.296 / 4.877 / 5.335 | 228.2 |
| HTTP | mixture | fence | 162.111 | 5.624 / 11.001 / 11.043 | 148.0 | 104.002 | 4.252 / 4.847 / 5.638 | 230.8 |

The harness also recorded `wall_ns` through response collection, including the worker's typed export and pipe transfer for IDs. It excludes saving and hashing the body. On skew, these wall totals fell 5.08% and 6.19% for IDs and 9.90% and 0.53% for HTTP from `off` to `fence`. The grade's detailed loss list includes increases in either clock or in response length. It therefore includes seven first-pass and four repeat ID calls on skew, even though only two and zero respectively were slower on the ID clock.

## Whole workers and memory

Each entry below lists **main / off / fence**. The session time sums six workers and includes startup, both passes, saving and hashing responses, and shutdown. Whole-session throughput divides 48 calls by that sum in seconds. The clock excludes between-worker gaps and subsequent answer grading. Each worker's peak resident set size (RSS) comes from the child process at exit. The median and largest of six peaks span both passes. They do not measure memory attributable to either pass alone.

| API | Layout | Session total ms | Whole-session q/s | Median peak RSS MiB | Largest peak RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| IDs | dense | 516.629 / 537.226 / 491.669 | 92.91 / 89.35 / 97.63 | 30.80 / 30.32 / 30.05 | 31.16 / 31.88 / 31.23 |
| IDs | skew | 483.536 / 483.032 / 472.948 | 99.27 / 99.37 / 101.49 | 29.78 / 31.12 / 30.16 | 32.13 / 32.02 / 32.45 |
| IDs | mixture | 483.991 / 516.980 / 488.378 | 99.18 / 92.85 / 98.28 | 28.88 / 31.16 / 29.80 | 31.89 / 32.02 / 31.92 |
| HTTP | dense | 575.028 / 544.461 / 578.716 | 83.47 / 88.16 / 82.94 | 26.73 / 26.79 / 27.30 | 27.69 / 27.39 / 28.52 |
| HTTP | skew | 550.901 / 545.540 / 529.975 | 87.13 / 87.99 / 90.57 | 27.32 / 27.59 / 27.91 | 28.03 / 28.25 / 28.52 |
| HTTP | mixture | 552.816 / 550.883 / 548.084 | 86.83 / 87.13 / 87.58 | 27.38 / 27.32 / 27.40 | 27.61 / 28.39 / 28.13 |

On skew, whole-session throughput rose 2.13% for IDs and 2.94% for HTTP from `off` to `fence`. The largest RSS rose by 0.44 MiB and 0.27 MiB respectively. Two skew HTTP workers each recorded 18 major page faults, `off` in block 2 and `main` in block 5. The worker counters cannot locate those faults in a particular request. All workers remain in the comparison.

## Limits of this comparison

The sessions ran sequentially on one arm64 macOS host with one Rayon thread, a 256 MiB cache setting and a 1,024 MiB query memory setting. Each worker ran four rotated phases and repeated them in the same order. First denotes the first four calls in a fresh process. OS caches stayed in place and later calls could reuse earlier work.

All six arm orders occurred once per layout and API. Each phase led one or two blocks. The schedule ties phase rotation and arm order to block number. Consecutive calls share a process, and the two passes share cache history. These measurements describe this panel. They cannot isolate a causal mechanism, establish a memory benefit or predict the frequency of useful filtering in real workloads. The panel provides no basis for changing the default.
