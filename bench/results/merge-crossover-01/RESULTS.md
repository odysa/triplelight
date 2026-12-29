# Crossover results

All times here use Rust IDs. Only 256 MiB workers without tracing receive timing credit. There are 16 complete launch blocks. Each has one worker for every panel and policy pair.

## Earlier and current choices

O means off and F requests the fence. The first letter changes the earlier query (A) and the second changes the target and its repeat (B). Each entry gives the geometric mean of 16 within-block time ratios and the number above one in parentheses. A and B average the two corresponding simple effects on a log scale. Interaction is (FF × OO)/(FO × OF). The diagonal FF/OO changes both settings. In a time ratio, larger than one means slower. For the interaction it means one simple ratio exceeds another.

| Panel | Clock | FO/OO | FF/OF | OF/OO | FF/FO | A | B | Interaction | FF/OO |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| active | types4 prior | 0.9630 (0) | 0.9713 (1) | 0.9952 (8) | 1.0038 (10) | 0.9671 (0) | 0.9995 (9) | 1.0086 (10) | 0.9666 (1) |
| active | feature7 target | 1.3790 (16) | 1.3125 (16) | 1.0212 (9) | 0.9720 (9) | 1.3453 (16) | 0.9963 (8) | 0.9518 (7) | 1.3403 (16) |
| active | feature7 repeat | 1.0056 (9) | 1.0311 (12) | 0.9856 (7) | 1.0106 (10) | 1.0183 (12) | 0.9980 (9) | 1.0254 (12) | 1.0162 (11) |
| active | prior + target | 0.9863 (4) | 0.9897 (4) | 0.9967 (8) | 1.0001 (10) | 0.9880 (3) | 0.9984 (7) | 1.0035 (8) | 0.9864 (5) |
| bypass | types3 prior | 0.9919 (7) | 0.9984 (7) | 0.9958 (5) | 1.0023 (9) | 0.9952 (6) | 0.9991 (6) | 1.0066 (10) | 0.9942 (7) |
| bypass | feature7 target | 0.9813 (9) | 0.9889 (8) | 0.9903 (7) | 0.9980 (6) | 0.9851 (9) | 0.9941 (7) | 1.0077 (8) | 0.9793 (7) |
| bypass | feature7 repeat | 1.0237 (11) | 1.0075 (10) | 1.0293 (13) | 1.0130 (10) | 1.0156 (8) | 1.0211 (13) | 0.9841 (7) | 1.0370 (14) |
| bypass | prior + target | 0.9909 (6) | 0.9977 (8) | 0.9954 (6) | 1.0022 (7) | 0.9943 (5) | 0.9988 (6) | 1.0069 (9) | 0.9931 (6) |
| prewarm | feature7 warm | 0.9900 (5) | 1.0234 (11) | 0.9936 (7) | 1.0272 (10) | 1.0066 (9) | 1.0103 (9) | 1.0337 (11) | 1.0169 (10) |
| prewarm | types4 prior | 0.9711 (2) | 0.9715 (1) | 0.9925 (8) | 0.9930 (5) | 0.9713 (0) | 0.9927 (5) | 1.0005 (7) | 0.9642 (0) |
| prewarm | feature7 target | 1.3635 (16) | 1.4172 (16) | 0.9938 (8) | 1.0330 (12) | 1.3901 (16) | 1.0132 (9) | 1.0394 (12) | 1.4084 (16) |
| prewarm | feature7 repeat | 1.0195 (12) | 1.0346 (14) | 1.0094 (11) | 1.0244 (13) | 1.0270 (14) | 1.0169 (13) | 1.0149 (8) | 1.0444 (14) |
| prewarm | prior + target | 0.9900 (5) | 0.9931 (4) | 0.9926 (7) | 0.9957 (7) | 0.9915 (4) | 0.9941 (7) | 1.0032 (7) | 0.9857 (4) |
| fresh | feature7 target | 1.0011 (8) | 1.0100 (8) | 1.0151 (8) | 1.0242 (10) | 1.0056 (8) | 1.0196 (12) | 1.0090 (10) | 1.0253 (10) |
| fresh | feature7 repeat | 1.0234 (12) | 0.9883 (6) | 1.0379 (14) | 1.0023 (7) | 1.0057 (9) | 1.0200 (11) | 0.9657 (2) | 1.0258 (11) |

In fresh, A is a sham label. The first letter changes no request bytes there. In bypass, types3 has no merge. The fixed initial feature7 in prewarm always requests off. Effects of a later choice on an earlier clock measure variation across workers. The repeat has already experienced B once. The sum excludes both the optional warm-up and the repeat. [All block values](pairs.tsv) and [all summaries](contrasts.tsv) retain extremes.

## Absolute changes in the active panel

Each column is the median of the 16 paired differences in milliseconds. Negative values mean time saved. Sums are formed inside each worker before differencing. This view adds absolute scales to the registered ratios.

| Clock | FO − OO | FF − OF | OF − OO | FF − FO |
|---|---:|---:|---:|---:|
| prior | -8.707 | -8.722 | +0.038 | +0.120 |
| target | +5.069 | +6.152 | +0.481 | +0.413 |
| prior + target | -3.681 | -3.472 | -0.617 | +1.039 |
| repeat | +0.058 | +0.503 | -0.231 | +0.507 |

The largest active target FO/OO occurred in block 5 (zero-based). FO took 48.654 ms and OO took 18.108 ms, a ratio of 2.6869. The same block contributes 0.5334 to FF/FO. Both values remain in every full estimate.

## Sensitivity and controls

The pooled column applies the same factorial formula to sums of the four cell clocks across blocks. The omission range drops each successive four-block cycle once. It is a sensitivity check, without a confidence interpretation. The last column divides the active target effect by the effect on that row within each block before taking the geometric mean. The [control ledger](controls.tsv) includes all 16 divisions for each comparison.

| Panel and clock | Effect | Mean ratio | Pooled | Median | Min–max | Omit a cycle | Active / control |
|---|---|---:|---:|---:|---:|---:|---:|
| active target | A | 1.3453 | 1.3609 | 1.3335 | 1.1427–1.9995 | 1.2716–1.3925 | — |
| active target | B | 0.9963 | 0.9868 | 1.0083 | 0.7168–1.1084 | 0.9757–1.0201 | — |
| bypass target | A | 0.9851 | 0.9841 | 1.0188 | 0.8252–1.0620 | 0.9700–1.0151 | 1.3657 |
| bypass target | B | 0.9941 | 0.9967 | 0.9810 | 0.8785–1.3928 | 0.9773–1.0089 | 1.0021 |
| prewarm target | A | 1.3901 | 1.3937 | 1.4003 | 1.2640–1.5355 | 1.3669–1.4103 | 0.9678 |
| prewarm target | B | 1.0132 | 1.0142 | 1.0211 | 0.9432–1.1535 | 1.0021–1.0205 | 0.9833 |
| fresh target | A | 1.0056 | 1.0062 | 1.0010 | 0.9617–1.1943 | 0.9899–1.0143 | 1.3379 |
| fresh target | B | 1.0196 | 1.0205 | 1.0120 | 0.9601–1.0798 | 1.0142–1.0238 | 0.9771 |
| active repeat | A | 1.0183 | 1.0191 | 1.0279 | 0.9292–1.1326 | 1.0134–1.0237 | 1.3212 |
| active repeat | B | 0.9980 | 0.9965 | 1.0179 | 0.8833–1.0631 | 0.9839–1.0067 | 0.9983 |

## Process and target profiles

Nearest-rank p95 and p99 both equal the maximum for 16 observations. Times are milliseconds. Target QPS uses only the 16 target clocks. Worker QPS includes every assigned query, including prewarm where present, with startup, transport and teardown time. RSS is the largest process high-water mark in MiB. CPU sums user and kernel time across the 16 workers, in seconds. See [all clock profiles](profiles.tsv), [process groups](processes.tsv) and [individual workers](workers.tsv).

| Panel | Arm | Target p50 | Target p95/p99 | Target QPS | Open p50 | Open p95/p99 | Worker QPS | Max RSS | CPU s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| active | OO | 17.842 | 20.169 | 56.71 | 73.486 | 75.514 | 6.891 | 205.30 | 6.783 |
| active | OF | 17.756 | 21.640 | 55.48 | 73.381 | 76.412 | 6.932 | 205.33 | 6.738 |
| active | FF | 22.975 | 27.867 | 42.23 | 73.326 | 99.881 | 6.959 | 205.33 | 6.721 |
| active | FO | 22.766 | 48.654 | 40.23 | 73.223 | 78.485 | 7.001 | 206.34 | 6.684 |
| bypass | OO | 25.406 | 29.303 | 40.22 | 73.261 | 75.498 | 7.449 | 211.55 | 6.295 |
| bypass | OF | 23.532 | 32.043 | 40.59 | 73.965 | 77.067 | 7.464 | 210.84 | 6.283 |
| bypass | FF | 23.147 | 35.749 | 41.01 | 73.532 | 77.244 | 7.476 | 211.69 | 6.284 |
| bypass | FO | 23.352 | 28.238 | 41.11 | 73.282 | 76.812 | 7.500 | 211.75 | 6.261 |
| prewarm | OO | 15.708 | 17.370 | 63.21 | 74.160 | 82.360 | 8.794 | 208.88 | 7.097 |
| prewarm | OF | 15.542 | 16.687 | 63.62 | 73.256 | 78.198 | 8.860 | 208.75 | 7.084 |
| prewarm | FF | 21.855 | 26.694 | 44.72 | 73.994 | 77.346 | 8.879 | 208.91 | 7.051 |
| prewarm | FO | 21.497 | 24.785 | 46.29 | 73.267 | 75.073 | 8.882 | 208.88 | 7.063 |
| fresh | OO | 25.777 | 27.284 | 38.89 | 73.829 | 75.624 | 16.473 | 137.69 | 1.859 |
| fresh | OF | 25.737 | 30.241 | 38.29 | 73.462 | 76.577 | 16.334 | 137.27 | 1.872 |
| fresh | FF | 25.835 | 33.085 | 37.87 | 73.115 | 76.588 | 16.378 | 138.78 | 1.863 |
| fresh | FO | 25.465 | 28.048 | 38.84 | 72.552 | 76.117 | 16.548 | 137.78 | 1.855 |

## Separate PSO diagnostics

Both sweeps produced the same four-cell PSO counts for every row. Holding A fixed and changing B left every measured PSO counter unchanged. The table displays OO and FO misses and FO minus OO differences in process-level counters. The [complete ledger](counters.tsv) keeps both sweeps and all cells. A cache hit and a logical block visit count different events. The read and byte counters do not establish physical device traffic.

| MiB | Panel | Clock | OO misses | FO misses | Δ misses | Δ reads | Δ bytes | Δ evictions |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 128 | active | prior | 6,922 | 4,569 | -2,353 | -2,353 | -1,657,163 | -2,353 |
| 128 | active | target | 3,481 | 2,626 | -855 | -855 | -604,589 | -855 |
| 128 | active | prior + target | 10,403 | 7,195 | -3,208 | -3,208 | -2,261,752 | -3,208 |
| 128 | prewarm | target | 3,481 | 2,752 | -729 | -729 | -515,875 | -729 |
| 128 | bypass | target | 2,673 | 2,673 | 0 | 0 | 0 | 0 |
| 128 | fresh | target | 3,485 | 3,485 | 0 | 0 | 0 | 0 |
| 256 | active | prior | 6,921 | 4,568 | -2,353 | -2,353 | -1,657,163 | -1,465 |
| 256 | active | target | 0 | 2,353 | 2,353 | 2,353 | 1,657,163 | 1,465 |
| 256 | active | prior + target | 6,921 | 6,921 | 0 | 0 | 0 | 0 |
| 256 | prewarm | target | 0 | 2,352 | 2,352 | 2,352 | 1,655,632 | 2,352 |
| 256 | bypass | target | 2,417 | 2,417 | 0 | 0 | 0 | 0 |
| 256 | fresh | target | 3,483 | 3,483 | 0 | 0 | 0 | 0 |
| 384 | active | prior | 6,920 | 4,568 | -2,352 | -2,352 | -1,655,632 | 0 |
| 384 | active | target | 0 | 2,352 | 2,352 | 2,352 | 1,655,632 | 0 |
| 384 | active | prior + target | 6,920 | 6,920 | 0 | 0 | 0 | 0 |
| 384 | prewarm | target | 0 | 0 | 0 | 0 | 0 | 0 |
| 384 | bypass | target | 2,416 | 2,416 | 0 | 0 | 0 | 0 |
| 384 | fresh | target | 3,483 | 3,483 | 0 | 0 | 0 | 0 |

The 128 and 384 MiB runs have no credited timing calls. The repeated counter observations cover these process histories only. No diagnostic is a matched trace of a timed request.

## Completeness

| MiB | Workers | Timed | Traced | Exact answers | Timeouts | Other failures | Elapsed s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 256 | 288 | 768 | 96 | 864 | 0 | 0 | 102.465 |
| 128 | 32 | 0 | 96 | 96 | 0 | 0 | 12.063 |
| 384 | 32 | 0 | 96 | 96 | 0 | 0 | 11.433 |

No worker restarted, no assigned call was omitted and no correctness or trace check failed. The [call ledger](calls.tsv) includes raw diagnostic times with no timing credit. Every observed slowdown remains in the estimates.
