# Full WDBench matrix

See the [analysis and replay commands](../crj-corpus-matrix.md). These runs share a boot. Each row covers 2,658 queries in the same order. The observer is instrumented.

## Typed latency and restart-inclusive job rates

Nearest ranks in ms over the same 1,211 completed bags. Active seconds sum the nine completed observer cases. Peak GiB is the largest worker cgroup high-water mark including file cache.

| Mode | Policy | Start UTC | p50 | p95 | p99 | Active s | Job s | Attempts/s | Typed/s | Peak GiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ids | base | 12-20 13:10:29 | 2.235 | 669.096 | 5117.980 | 45.927 | 2796 | 0.9506 | 0.4331 | 12.000 |
| ids | observe | 12-20 13:57:52 | 1.653 | 619.017 | 3815.627 | 47.387 | 2572 | 1.0334 | 0.4708 | 12.000 |
| http | base | 12-20 14:40:59 | 13.356 | 774.453 | 3728.806 | 46.326 | 5547 | 0.4792 | 0.2183 | 7.585 |
| http | meeting | 12-20 16:47:13 | 13.688 | 760.201 | 3012.949 | 8.732 | 5440 | 0.4886 | 0.2226 | 7.532 |
| ids | meeting | 12-20 18:18:00 | 1.543 | 606.985 | 3259.173 | 8.558 | 2449 | 1.0853 | 0.4945 | 12.000 |
| ids | paired | 12-21 11:53:51 | 1.872 | 622.414 | 3273.237 | 9.048 | 2492 | 1.0666 | 0.4860 | 12.000 |
| http | paired | 12-21 12:35:31 | 15.224 | 792.371 | 3069.361 | 9.172 | 5581 | 0.4763 | 0.2170 | 7.567 |
| http | forward | 12-21 14:10:21 | 13.522 | 742.754 | 3114.446 | 9.111 | 5525 | 0.4811 | 0.2192 | 7.599 |
| ids | forward | 12-21 15:42:34 | 1.615 | 601.875 | 3184.896 | 9.104 | 2415 | 1.1006 | 0.5014 | 12.000 |
| ids | reverse | 12-21 16:24:39 | 1.560 | 609.278 | 3392.196 | 11.276 | 2400 | 1.1075 | 0.5046 | 12.000 |
| http | reverse | 12-21 17:04:45 | 15.018 | 807.789 | 3088.858 | 11.095 | 5504 | 0.4829 | 0.2200 | 7.512 |
| http | heuristic | 12-21 18:38:19 | 13.872 | 788.954 | 3123.179 | 9.416 | 5555 | 0.4785 | 0.2180 | 7.535 |
| ids | heuristic | 12-21 20:10:59 | 1.413 | 598.303 | 3334.170 | 8.980 | 2382 | 1.1159 | 0.5084 | 12.000 |
| ids | independent | 12-21 20:52:32 | 1.503 | 594.697 | 3292.551 | 9.057 | 2381 | 1.1163 | 0.5086 | 12.000 |
| http | independent | 12-21 21:32:19 | 14.152 | 799.372 | 3193.379 | 9.070 | 5544 | 0.4794 | 0.2184 | 7.528 |

## Attempt clocks including failures

Nearest ranks in ms for all 2,658 request-level wall clocks. The sum excludes time outside those clocks. Worker cgroup counters describe the run. Max events count memory pressure at the limit.

| Mode | Policy | p50 | p95 | p99 | Request s | Max events | Bytes read |
|---|---|---:|---:|---:|---:|---:|---:|
| ids | base | 48.331 | 3675.344 | 18805.488 | 2700.084 | 9949 | 27552772096 |
| ids | observe | 36.428 | 3496.537 | 14439.628 | 2476.131 | 5240 | 13623455744 |
| http | base | 53.063 | 3756.847 | 13947.126 | 2710.783 | 0 | 3756150784 |
| http | meeting | 53.337 | 3710.780 | 13386.118 | 2604.642 | 0 | 7917568 |
| ids | meeting | 32.263 | 3462.865 | 15072.738 | 2350.559 | 2324 | 5632462848 |
| ids | paired | 32.733 | 3512.573 | 15318.033 | 2392.663 | 1540 | 4846010368 |
| http | paired | 57.349 | 3813.338 | 13574.597 | 2701.510 | 0 | 2246803456 |
| http | forward | 54.994 | 3791.868 | 13570.957 | 2656.559 | 0 | 2392064 |
| ids | forward | 29.887 | 3435.038 | 15044.679 | 2316.851 | 1011 | 2940801024 |
| ids | reverse | 28.465 | 3504.065 | 15067.934 | 2300.966 | 576 | 1817731072 |
| http | reverse | 56.838 | 3764.216 | 13533.101 | 2649.460 | 0 | 1748668416 |
| http | heuristic | 54.929 | 3813.018 | 13625.720 | 2666.364 | 0 | 5128192 |
| ids | heuristic | 28.609 | 3461.572 | 15197.413 | 2282.706 | 905 | 1172459520 |
| ids | independent | 28.267 | 3440.944 | 15125.053 | 2282.426 | 1048 | 1377492992 |
| http | independent | 55.065 | 3818.434 | 13531.055 | 2675.993 | 0 | 1484193792 |

## Outcomes on all attempts

| Mode | Policy | Typed | Memory | Rows | Bytes | Blank | Timeout | Restarts | OOM kills |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ids | base | 1211 | 751 | 645 | 1 | 44 | 6 | 0 | 0 |
| ids | observe | 1211 | 751 | 645 | 1 | 44 | 6 | 0 | 0 |
| http | base | 1211 | 752 | 116 | 531 | 44 | 4 | 531 | 0 |
| http | meeting | 1211 | 752 | 116 | 532 | 44 | 3 | 532 | 0 |
| ids | meeting | 1211 | 752 | 646 | 1 | 44 | 4 | 0 | 0 |
| ids | paired | 1211 | 751 | 646 | 1 | 44 | 5 | 0 | 0 |
| http | paired | 1211 | 751 | 116 | 532 | 44 | 4 | 532 | 0 |
| http | forward | 1211 | 751 | 116 | 532 | 44 | 4 | 532 | 0 |
| ids | forward | 1211 | 751 | 646 | 1 | 44 | 5 | 0 | 0 |
| ids | reverse | 1211 | 751 | 647 | 1 | 44 | 4 | 0 | 0 |
| http | reverse | 1211 | 752 | 116 | 532 | 44 | 3 | 532 | 0 |
| http | heuristic | 1211 | 752 | 116 | 532 | 44 | 3 | 532 | 0 |
| ids | heuristic | 1211 | 752 | 646 | 1 | 44 | 4 | 0 | 0 |
| ids | independent | 1211 | 751 | 646 | 1 | 44 | 5 | 0 | 0 |
| http | independent | 1211 | 752 | 116 | 532 | 44 | 3 | 532 | 0 |

## Active clocks and sharp lower bounds on changes outside the cohort

Ratio divides the left active total by the right. Wins and losses refer to the right arm. The full loss count covers all 1,211 pairs. The floor permits all ten active queries to return instantly. Both displacement columns are in ms.

| Mode | Left → right | Ratio | Wins | Losses | All losses | p99 floor | Typed changes | Typed L1 | Attempt changes | Attempt L1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ids | base → forward | 5.045 | 8 | 1 | 556 | 3416.971 | 34 | 528.896 | 110 | 14556.876 |
| ids | base → reverse | 4.073 | 6 | 3 | 566 | 3416.971 | 36 | 34.135 | 127 | 14268.266 |
| ids | base → heuristic | 5.114 | 7 | 2 | 542 | 3416.971 | 49 | 98.059 | 125 | 13371.124 |
| ids | base → independent | 5.071 | 6 | 3 | 521 | 3416.971 | 38 | 162.583 | 127 | 14061.183 |
| ids | base → paired | 5.076 | 6 | 3 | 644 | 3416.971 | 19 | 202.879 | 85 | 11986.989 |
| ids | base → meeting | 5.366 | 7 | 2 | 541 | 3416.971 | 39 | 252.241 | 89 | 13959.586 |
| ids | paired → meeting | 1.057 | 7 | 2 | 431 | 3273.237 | 13 | 15.191 | 11 | 1197.948 |
| ids | independent → meeting | 1.058 | 9 | 0 | 612 | 3292.551 | 9 | 42.513 | 44 | 217.821 |
| http | base → forward | 5.085 | 8 | 1 | 794 | 3061.867 | 1 | 0.166 | 25 | 3646.375 |
| http | base → reverse | 4.176 | 8 | 1 | 810 | 3061.867 | 15 | 31.080 | 31 | 4419.396 |
| http | base → heuristic | 4.920 | 8 | 1 | 824 | 3061.867 | 4 | 0.770 | 21 | 2699.323 |
| http | base → independent | 5.108 | 9 | 0 | 832 | 3061.867 | 7 | 8.439 | 27 | 4443.329 |
| http | base → paired | 5.051 | 8 | 1 | 892 | 3061.867 | 16 | 14.202 | 31 | 3600.310 |
| http | base → meeting | 5.305 | 9 | 0 | 728 | 3061.867 | 3 | 49.274 | 20 | 7336.150 |
| http | paired → meeting | 1.050 | 8 | 1 | 427 | 3069.361 | 10 | 111.760 | 16 | 2263.270 |
| http | independent → meeting | 1.039 | 7 | 2 | 496 | 3193.379 | 2 | 207.294 | 8 | 960.379 |
