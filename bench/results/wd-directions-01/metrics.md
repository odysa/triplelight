# Latency, completion and memory

Each sweep attempted all 2,658 cases. The same 1,236 primary matches supply all latency columns.
Each duration is in seconds. Each tail is a nearest-rank percentile in milliseconds.
The rates divide all attempts, completed bodies or primary matches by the full sweep window.
Peak is the largest worker cgroup lifetime high-water mark in GiB, including file pages.
Workers is the number of worker segments. Zero OOM kills were recorded.

## Embedded Rust

| Policy | p50 | p95 | p99 | Sum | Window | Attempts/s | Completed/s | Verified/s | Peak | Workers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 3.023 | 855.943 | 6334.873 | 393.302 | 3025.004 | 0.8787 | 0.4139 | 0.4086 | 12.00 | 1 |
| forward | 2.953 | 705.686 | 3992.810 | 349.192 | 2791.073 | 0.9523 | 0.4486 | 0.4428 | 12.00 | 1 |
| reverse | 2.936 | 709.238 | 4121.086 | 351.350 | 2790.053 | 0.9527 | 0.4487 | 0.4430 | 12.00 | 1 |
| heuristic | 2.948 | 731.286 | 4005.897 | 344.766 | 2778.485 | 0.9566 | 0.4506 | 0.4448 | 12.00 | 1 |
| independent | 2.957 | 694.629 | 3903.352 | 349.283 | 2788.105 | 0.9533 | 0.4491 | 0.4433 | 12.00 | 1 |
| paired | 2.922 | 695.152 | 3945.242 | 345.880 | 2769.570 | 0.9597 | 0.4521 | 0.4463 | 12.00 | 1 |
| meeting | 3.065 | 722.879 | 3895.812 | 345.518 | 2765.959 | 0.9610 | 0.4526 | 0.4469 | 12.00 | 1 |

### Changes from baseline in seconds

| Policy | Earlier four | Other 1,232 | All 1,236 | Eligible nine | Other 1,227 | Over 1.5× |
|---|---:|---:|---:|---:|---:|---:|
| forward | -38.260 | -5.850 | -44.110 | -38.862 | -5.249 | 95 |
| reverse | -37.914 | -4.038 | -41.952 | -36.242 | -5.710 | 95 |
| heuristic | -38.266 | -10.269 | -48.536 | -39.306 | -9.229 | 87 |
| independent | -38.089 | -5.930 | -44.019 | -39.312 | -4.708 | 94 |
| paired | -37.869 | -9.552 | -47.422 | -38.753 | -8.668 | 103 |
| meeting | -38.552 | -9.232 | -47.784 | -39.166 | -8.618 | 119 |

## HTTP server

| Policy | p50 | p95 | p99 | Sum | Window | Attempts/s | Completed/s | Verified/s | Peak | Workers |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 13.771 | 579.306 | 4451.897 | 346.757 | 3233.069 | 0.8221 | 0.3872 | 0.3823 | 10.00 | 531 |
| forward | 13.189 | 593.512 | 2907.935 | 312.053 | 3121.757 | 0.8514 | 0.4011 | 0.3959 | 9.00 | 532 |
| reverse | 14.265 | 581.528 | 2769.426 | 316.510 | 3154.559 | 0.8426 | 0.3969 | 0.3918 | 10.08 | 532 |
| heuristic | 13.859 | 587.741 | 2900.381 | 317.271 | 3168.395 | 0.8389 | 0.3952 | 0.3901 | 10.00 | 532 |
| independent | 13.906 | 579.329 | 2736.806 | 319.782 | 3210.311 | 0.8280 | 0.3900 | 0.3850 | 9.08 | 532 |
| paired | 14.093 | 566.308 | 2888.479 | 315.195 | 3177.024 | 0.8366 | 0.3941 | 0.3890 | 9.00 | 532 |
| meeting | 13.817 | 588.882 | 3190.235 | 320.423 | 3182.399 | 0.8352 | 0.3934 | 0.3884 | 9.23 | 532 |

### Changes from baseline in seconds

| Policy | Earlier four | Other 1,232 | All 1,236 | Eligible nine | Other 1,227 | Over 1.5× |
|---|---:|---:|---:|---:|---:|---:|
| forward | -36.007 | +1.303 | -34.705 | -36.370 | +1.665 | 21 |
| reverse | -35.972 | +5.725 | -30.247 | -34.309 | +4.062 | 37 |
| heuristic | -35.955 | +6.468 | -29.487 | -36.201 | +6.714 | 29 |
| independent | -35.997 | +9.021 | -26.975 | -36.158 | +9.183 | 25 |
| paired | -35.920 | +4.358 | -31.562 | -36.204 | +4.643 | 36 |
| meeting | -35.914 | +9.580 | -26.334 | -35.962 | +9.627 | 35 |

The two splits overlap. Each sums to the all-query difference before rounding.
The earlier four are a subset of the nine historical candidates with matching answers.
Over 1.5× counts strict individual regressions among all 1,236 primary matches.
The [individual IDs](contrast.json) and [complete outcome counts](tables.md) accompany each policy.
