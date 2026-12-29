# Exact Gram synopsis results

Both cutoffs shortened every cold build and increased every cold and reopened batch time relative to E0. The lower cutoff saved the most build work and incurred the largest storage and read costs. Each arm returned identical counts.

## Elapsed time

| Phase | Arm | Trace s | Outer s | Ratio | Change | Paired Δ s | Rate/s |
|---|---|---|---|---|---|---|---|
| Build | E0 | 178.109325 | 178.170436 | 1.00000 | reference | 0.000000 | 7,038,192.98 |
| Build | H16 | 145.002778 | 145.074758 | 0.81277 | -18.72% | -32.982787 | 8,645,129.50 |
| Build | T64 | 159.308268 | 159.370731 | 0.89494 | -10.51% | -18.638810 | 7,868,818.20 |
| Cold | E0 | 2.381860 | 2.408051 | 1.00000 | reference | 0.000000 | 129.31 |
| Cold | H16 | 6.718047 | 6.745678 | 2.79977 | +179.98% | 4.337877 | 45.85 |
| Cold | T64 | 2.564363 | 2.591526 | 1.07667 | +7.67% | 0.175470 | 120.11 |
| Reopen | E0 | 1.391474 | 1.423459 | 1.00000 | reference | 0.000000 | 221.35 |
| Reopen | H16 | 5.735311 | 5.762220 | 4.06927 | +306.93% | 4.343291 | 53.70 |
| Reopen | T64 | 1.557039 | 1.587352 | 1.11656 | +11.66% | 0.170402 | 197.81 |

Trace and outer columns are medians of six observations. The ratio is the geometric mean of within-block trace time divided by E0 time. Change uses that ratio. Δ is the median of the six paired differences in seconds. Rates divide the input triple count for builds or the 308-fragment batch size for reads by the median trace total. Each read includes a fresh process opening the snapshot and loading the sidecar.

## All primary totals in seconds

| Block | Build order | Read order | Build E0 | Build H16 | Build T64 | Cold E0 | Cold H16 | Cold T64 | Reopen E0 | Reopen H16 | Reopen T64 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | E0 H16 T64 | T64 H16 E0 | 180.373852 | 144.660100 | 161.699162 | 2.395441 | 6.611366 | 2.556983 | 1.424506 | 5.474405 | 1.550499 |
| 1 | H16 T64 E0 | E0 T64 H16 | 177.079126 | 146.581020 | 159.175056 | 2.360885 | 6.819827 | 2.690080 | 1.385034 | 5.728322 | 1.572266 |
| 2 | T64 E0 H16 | H16 E0 T64 | 178.174239 | 145.345456 | 158.131552 | 2.342224 | 6.819195 | 2.550071 | 1.367726 | 5.711020 | 1.557444 |
| 3 | T64 H16 E0 | E0 H16 T64 | 178.044410 | 145.631687 | 159.441480 | 2.488255 | 6.616900 | 2.571050 | 1.359179 | 5.746320 | 1.541265 |
| 4 | H16 E0 T64 | T64 E0 H16 | 178.818893 | 143.085975 | 160.069428 | 2.368279 | 6.598985 | 2.557677 | 1.460455 | 5.753291 | 1.592930 |
| 5 | E0 T64 H16 | H16 T64 E0 | 177.487991 | 144.351199 | 159.060823 | 2.468949 | 6.913997 | 2.602728 | 1.397914 | 5.742300 | 1.556633 |

All builds ran first, in block order 0 through 5. Read services ran in block order 5 through 0. Each service ran cold first and reopened second.

## Paired elapsed time divided by E0

| Phase | Arm | 0 | 1 | 2 | 3 | 4 | 5 | Geometric mean |
|---|---|---|---|---|---|---|---|---|
| Build | H16 | 0.802002 | 0.827771 | 0.815749 | 0.817951 | 0.800173 | 0.813301 | 0.812770 |
| Build | T64 | 0.896467 | 0.898892 | 0.887511 | 0.895515 | 0.895148 | 0.896178 | 0.894945 |
| Cold | H16 | 2.759978 | 2.888674 | 2.911418 | 2.659253 | 2.786405 | 2.800381 | 2.799765 |
| Cold | T64 | 1.067437 | 1.139437 | 1.088739 | 1.033274 | 1.079973 | 1.054185 | 1.076673 |
| Reopen | H16 | 3.843019 | 4.135872 | 4.175558 | 4.227787 | 3.939383 | 4.107763 | 4.069273 |
| Reopen | T64 | 1.088447 | 1.135183 | 1.138710 | 1.133967 | 1.090708 | 1.113540 | 1.116564 |

## Median trace intervals in seconds

| Phase | Arm | Open | Census | Load | Gram | Publish or batch | Finish |
|---|---|---|---|---|---|---|---|
| Build | E0 | 2.164533 | 0.678607 | — | 174.479561 | 0.782691 | 0.002727 |
| Build | H16 | 2.179501 | 0.673039 | — | 141.252756 | 0.874411 | 0.002925 |
| Build | T64 | 2.202783 | 0.667987 | — | 155.772160 | 0.680489 | 0.002841 |
| Cold | E0 | 2.181455 | — | 0.201675 | — | 0.003034 | 0.001417 |
| Cold | H16 | 2.160097 | — | 2.441322 | — | 2.074804 | 0.001497 |
| Cold | T64 | 2.165891 | — | 0.349747 | — | 0.049694 | 0.001542 |
| Reopen | E0 | 1.202362 | — | 0.189718 | — | 0.001300 | 0.001429 |
| Reopen | H16 | 1.168777 | — | 2.432056 | — | 2.129763 | 0.001528 |
| Reopen | T64 | 1.181157 | — | 0.318293 | — | 0.049083 | 0.001502 |

Intervals use successive clock differences. Component medians need not add to the median total. Publish includes file sync. The batch includes input parsing, term resolution, count evaluation and output flush. Finish covers remaining checks, reporting and cleanup up to the last trace mark.

## Load and batch time divided by E0

| Phase | Interval | Arm | 0 | 1 | 2 | 3 | 4 | 5 | Geometric mean |
|---|---|---|---|---|---|---|---|---|---|
| Cold | Load | H16 | 11.795 | 12.495 | 12.712 | 11.828 | 12.523 | 13.156 | 12.409 |
| Cold | Load | T64 | 1.691 | 2.111 | 1.779 | 1.735 | 1.817 | 1.771 | 1.812 |
| Cold | Batch | H16 | 692.863 | 705.245 | 687.686 | 653.597 | 732.801 | 684.207 | 692.326 |
| Cold | Batch | T64 | 16.528 | 23.619 | 15.551 | 15.798 | 17.438 | 17.164 | 17.498 |
| Reopen | Load | H16 | 11.033 | 13.317 | 13.216 | 12.822 | 10.350 | 12.835 | 12.206 |
| Reopen | Load | T64 | 1.555 | 1.715 | 1.722 | 1.676 | 1.620 | 1.680 | 1.660 |
| Reopen | Batch | H16 | 1626.092 | 1755.330 | 1538.843 | 1505.087 | 1038.449 | 1735.554 | 1511.288 |
| Reopen | Batch | T64 | 41.711 | 39.672 | 35.887 | 35.010 | 22.504 | 44.702 | 35.761 |

These secondary ratios isolate the sidecar load and the 308-fragment answer interval. E0's median answer interval was about 3 ms cold and 1.3 ms on reopen. This small denominator makes the batch ratios far larger than the full process comparisons. The experiment measured no individual fragment latency.

## Work per build

| Arm | Deferred pivots | Deferred features | Explicit products | Deferred products | Nonzero explicit cells | Deferred share |
|---|---|---|---|---|---|---|
| E0 | 0 | 0 | 5,768,046,435 | 0 | 5,515,083 | 0.00% |
| H16 | 4,037,338 | 104,426,929 | 3,772,818,935 | 1,995,227,500 | 1,012,665 | 34.59% |
| T64 | 101,747 | 10,915,397 | 4,987,785,041 | 780,261,394 | 2,653,447 | 13.53% |

Every build visits 364,795,285 pivots and performs 1,194,975,258 diagonal updates. The 5,768,046,435 off-diagonal products count pivot-level pairs before aggregation. Deferring a product avoids that update at build time. Only requested pairs are evaluated later.

## Core accounting in bytes

| Arm | Allocated tiles | Matrix | Posting capacity and jumps | Row checks | Charged total | Total MiB |
|---|---|---|---|---|---|---|
| E0 | 35,950 | 484,433,240 | 0 | 0 | 486,222,872 | 463.70 |
| H16 | 27,507 | 416,042,328 | 169,267,143 | 8,074,676 | 595,173,779 | 567.60 |
| T64 | 32,946 | 463,887,704 | 16,373,470 | 203,494 | 482,254,300 | 459.91 |

Each total also includes 1,789,632 bytes of common column, diagonal and scratch charges. The limit was 1,600 MiB. Row checks reserve space needed by the loader. Core accounting excludes other process memory.

## Published file size

| Arm | Strict triangle bytes | Encoded posting bytes | File bytes | MiB | File / E0 |
|---|---|---|---|---|---|
| E0 | 12,437,929 | 0 | 12,625,410 | 12.04 | 1.000 |
| H16 | 2,293,279 | 129,162,214 | 131,642,974 | 125.54 | 10.427 |
| T64 | 5,950,095 | 12,278,637 | 18,416,213 | 17.56 | 1.459 |

All files include 187,481 further bytes for the header, predicate census, diagonal, column terminators and footer. All six builds within each arm produced the same byte digest. The 18 published files totaled 976,107,582 logical bytes.

## Observed work in each 308-fragment batch

| Arm | Postings decoded | Matching deferred rows | Fragments needing a correction |
|---|---|---|---|
| E0 | 0 | 0 | 0 |
| H16 | 276,555,600 | 63,707,174 | 276 |
| T64 | 5,826,064 | 1,667,582 | 258 |

Counter values were constant across all twelve batches per arm. A posting may be decoded repeatedly for different requests. Matching rows count equal deferred pivot positions. The correction column compares the stored explicit contribution with the checked count. It measures how often omitting deferred work would undercount.

## CPU, child memory and block counters

| Phase | Arm | User s | System s | Group CPU s | Peak child KiB | Input blocks | Output blocks |
|---|---|---|---|---|---|---|---|
| Build | E0 | 161.320312 | 15.745606 | 178.837581 | 1,655,704 | 26,380,064–26,380,072 | 25,128 |
| Build | H16 | 127.871354 | 15.862545 | 145.275673 | 1,757,332 | 26,380,072–26,380,088 | 257,584 |
| Build | T64 | 142.574477 | 15.700876 | 159.861950 | 1,651,300 | 26,380,064–26,380,256 | 36,440 |
| Cold | E0 | 1.139857 | 0.674402 | 1.906313 | 1,631,780 | 1,674,328 | 80 |
| Cold | H16 | 5.375278 | 0.767547 | 6.366153 | 1,735,056 | 1,906,784 | 80–88 |
| Cold | T64 | 1.305071 | 0.716355 | 2.071578 | 1,625,628 | 1,685,640 | 80 |
| Reopen | E0 | 1.117562 | 0.297490 | 1.474841 | 1,631,780 | 0 | 80 |
| Reopen | H16 | 5.393201 | 0.357971 | 5.982186 | 1,735,676 | 0 | 88–96 |
| Reopen | T64 | 1.288380 | 0.304857 | 1.646668 | 1,625,512 | 0 | 80 |

CPU columns are medians. Child RSS is the maximum of six child peaks. Block counters show their full ranges. Child figures come from wait4. Group CPU also includes supervisor activity within the observation window. Device byte counts are unavailable.

## Memory pressure under a 12 GiB ceiling

| Phase | Arm | Sample max MiB | Group peak MiB | Samples ≥99% / total | Largest gap ms |
|---|---|---|---|---|---|
| Build | E0 | 12,219.24 | 12,220.24 | 1,607 / 21,155 | 52.763 |
| Build | H16 | 12,228.85 | 12,229.85 | 1,534 / 17,198 | 52.527 |
| Build | T64 | 12,225.72 | 12,227.59 | 1,334 / 18,936 | 52.863 |
| Cold | E0 | 2,434.72 | 2,434.72 | 0 / 1,395 | 10.808 |
| Cold | H16 | 2,658.10 | 2,658.10 | 0 / 3,898 | 10.913 |
| Cold | T64 | 2,430.46 | 2,430.46 | 0 / 1,505 | 10.789 |
| Reopen | E0 | 2,434.95 | 2,434.95 | 0 / 818 | 10.916 |
| Reopen | H16 | 2,651.07 | 2,658.10 | 0 / 3,282 | 12.907 |
| Reopen | T64 | 2,430.67 | 2,430.67 | 0 / 911 | 10.863 |

The largest build peak was 12,823,924,736 bytes, 58.15 MiB below the limit. All 18 builds had samples at or above 99% of the limit. Sample counts do not establish duration. Group peaks include setup and charged file cache. Reopen peaks include the preceding cold child. All recorded memory event deltas, swap peaks and CPU throttled times were zero.

## Temporary and published space in bytes

| Arm | Sampled staging max | Logical peak | Allocated peak | Final allocated |
|---|---|---|---|---|
| E0 | 12,541,773–12,625,410 | 12,625,410 | 12,627,968 | 12,627,968 |
| H16 | 131,642,974 | 131,642,974 | 131,645,440–131,649,536 | 131,645,440–131,649,536 |
| T64 | 18,369,048–18,416,213 | 18,416,213 | 18,419,712 | 18,419,712 |

Ranges summarize six builds. Logical and allocated peaks include the final observation. Staging and final paths referring to the same inode count once. All staging paths were gone at completion. Sampling can miss short peaks.

## Completion by arm

| Arm | Build OK | Cold OK | Reopen OK | Timed out | Memory limited | Rejected | Failed | Wrong | Blocked |
|---|---|---|---|---|---|---|---|---|---|
| E0 | 6 | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| H16 | 6 | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| T64 | 6 | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |

Failure columns cover all three phases. Each of 36 batches matched the independent reference on all 308 fragments. That gives 11,088 comparisons against one panel. Repetition adds no independent reference cases.

## Count accuracy and the earlier interval screen

| Population | Prior points | Prior within | Prior above | Open now within | Open now above | Exact within | Exact above |
|---|---|---|---|---|---|---|---|
| Distinct fragments | 30 | 51 | 53 | 51 | 153 | 102 | 206 |
| Whole queries | 2 | 3 | 10 | 4 | 15 | 7 | 25 |

The threshold was 100,000 rows, inclusive for within. Prior points are included in the two prior decision columns. The open columns split old undecided cases by their now-checked counts. All prior intervals contained the reference. The 32 whole cases are a subset of the 308 fragments. Previous controls gave 26 exact lengths and six threshold-only checks. The independent count reference now covers all 32.

The earlier six-flag moment summary used 1,299,113 file bytes and 158,607,360 slot bytes. Its single observed build and screen had trace totals of 111.108174 and 2.663755 s and outer totals of 111.154749 and 2.732909 s. Its shared cgroup reached 12 GiB and recorded 917 max events. It ran without controlled eviction. The measurements provide historical context only. The counts and file sizes are directly comparable.

The moment fold matched 17,208 diagonal slots with sum 1,863,500,287,392,698. The recorded cross-arm checks agreed on outgoing square mass 53,129,542,820, incoming square mass 1,926,820,862,655,748 and joint mass 38,735,181,469. Two weighted comparisons also agreed. Agreement of projections alone cannot prove every cell equal.

## Exploratory reuse calculation

| Arm | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| H16 | 7 | 5 | 6 | 6 | 7 | 6 |
| T64 | 146 | 93 | 104 | 101 | 140 | 115 |

Each entry is the largest integer k for which the arm costs at most E0 in the same block under the sum build + cold + k × reopen. The calculation holds each observed trace duration fixed. Only one reopen was measured for each file. These crossings illustrate sensitivity to reuse and provide no prediction for a long-lived process.
