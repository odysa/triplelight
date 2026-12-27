# WDBench direction rotations

196 fresh sessions. 1932 of 1960 attempts matched V3. 0 typed mismatches. 28 incomplete attempts.

Seven blocks of ten specialist queries per arm. Each new worker starts from a zero-page observation or follows its preceding cold session without eviction. No process stays alive across the two sessions. Verified queries per second use the sum of full monotonic session brackets, including worker restarts.

Latency percentiles cover each arm’s V3 matches. IDS measures the embedded Rust ID visitor. HTTP measures a fresh loopback POST through body read. Worker peaks are cgroup high-water marks. They include charged file pages.

Each speedup divides control time by candidate time over the listed common queries. All 49 policy-block observations for a query must match V3 in that stratum. The omission range drops one of the seven blocks at a time. It is descriptive. The last two columns list strict 1.5× regressions among pairwise matches. The JSON report includes wins over 1.5× and tags membership in the common cohort. A dash denotes an empty set or an undefined statistic.

## IDS cold

Common queries include c2rpqs/123, c2rpqs/124, c2rpqs/125, c2rpqs/126, c2rpqs/127, c2rpqs/129, c2rpqs/132, c2rpqs/133, c2rpqs/234.

| Policy | Matched / 70 | Timeouts¹ | Restarts | Verified/s | p50 ms | p95 ms | p99 ms | Max worker MiB |
|---|---|---|---|---|---|---|---|---|
| baseline | 63 | 7 | 0 | 0.085 | 1310.691 | 10326.106 | 10570.818 | 4225.957 |
| forward | 70 | 0 | 0 | 0.429 | 735.037 | 2232.437 | 2321.724 | 6990.969 |
| heuristic | 70 | 0 | 0 | 0.434 | 718.415 | 2234.474 | 2375.277 | 7025.992 |
| meeting | 70 | 0 | 0 | 0.431 | 660.025 | 2335.739 | 2412.473 | 7061.414 |
| reverse | 70 | 0 | 0 | 0.376 | 874.681 | 3245.254 | 3814.708 | 7076.484 |
| paired | 70 | 0 | 0 | 0.434 | 661.719 | 2317.166 | 2361.637 | 7018.340 |
| independent | 70 | 0 | 0 | 0.375 | 709.952 | 5626.465 | 6028.778 | 6990.789 |

¹ Includes engine and supervisor deadlines.

| Candidate vs control | Speedups by block 0–6 | Geometric mean | Median | W/T/L | Omit-one geometric mean | Slower in paired sum | Slower in any block |
|---|---|---|---|---|---|---|---|
| forward vs baseline | 6.899, 7.148, 7.493, 6.891, 7.034, 7.220, 7.337 | 7.143 | 7.148 | 7/0/0 | 7.086–7.186 | — | — |
| heuristic vs baseline | 6.866, 7.234, 7.062, 7.032, 7.664, 7.240, 7.240 | 7.188 | 7.234 | 7/0/0 | 7.111–7.243 | — | — |
| meeting vs baseline | 7.182, 7.163, 7.240, 7.406, 7.364, 7.149, 6.937 | 7.204 | 7.182 | 7/0/0 | 7.171–7.250 | — | — |
| reverse vs baseline | 5.202, 5.176, 5.450, 5.152, 5.299, 4.568, 5.439 | 5.176 | 5.202 | 7/0/0 | 5.132–5.285 | c2rpqs/234 | c2rpqs/234 |
| paired vs baseline | 7.470, 7.013, 7.673, 7.110, 7.433, 7.278, 7.149 | 7.301 | 7.278 | 7/0/0 | 7.240–7.350 | — | — |
| independent vs baseline | 6.880, 6.991, 6.815, 7.179, 7.142, 7.403, 6.789 | 7.025 | 6.991 | 7/0/0 | 6.964–7.066 | c2rpqs/234 | c2rpqs/234 |
| meeting vs heuristic | 1.046, 0.990, 1.025, 1.053, 0.961, 0.987, 0.958 | 1.002 | 0.990 | 3/0/4 | 0.994–1.010 | — | — |

## IDS repeat

Common queries include c2rpqs/123, c2rpqs/124, c2rpqs/125, c2rpqs/126, c2rpqs/127, c2rpqs/129, c2rpqs/132, c2rpqs/133, c2rpqs/234.

| Policy | Matched / 70 | Timeouts¹ | Restarts | Verified/s | p50 ms | p95 ms | p99 ms | Max worker MiB |
|---|---|---|---|---|---|---|---|---|
| baseline | 63 | 7 | 0 | 0.086 | 1109.690 | 10486.761 | 10611.683 | 3259.961 |
| forward | 70 | 0 | 0 | 0.481 | 662.902 | 2011.282 | 2068.733 | 5631.891 |
| heuristic | 70 | 0 | 0 | 0.470 | 695.513 | 2038.452 | 2166.206 | 5637.047 |
| meeting | 70 | 0 | 0 | 0.479 | 666.979 | 2118.168 | 2233.010 | 5629.621 |
| reverse | 70 | 0 | 0 | 0.415 | 826.253 | 3112.580 | 3183.336 | 5692.145 |
| paired | 70 | 0 | 0 | 0.475 | 709.703 | 2073.185 | 2161.073 | 5665.441 |
| independent | 70 | 0 | 0 | 0.407 | 704.810 | 5487.993 | 5812.400 | 5728.922 |

¹ Includes engine and supervisor deadlines.

| Candidate vs control | Speedups by block 0–6 | Geometric mean | Median | W/T/L | Omit-one geometric mean | Slower in paired sum | Slower in any block |
|---|---|---|---|---|---|---|---|
| forward vs baseline | 7.334, 7.484, 8.080, 7.261, 8.692, 7.968, 7.857 | 7.797 | 7.857 | 7/0/0 | 7.657–7.890 | — | — |
| heuristic vs baseline | 7.084, 7.456, 7.563, 7.362, 7.336, 7.428, 7.450 | 7.381 | 7.428 | 7/0/0 | 7.352–7.432 | — | — |
| meeting vs baseline | 7.963, 7.409, 7.663, 7.448, 7.548, 7.825, 7.612 | 7.636 | 7.612 | 7/0/0 | 7.583–7.675 | — | — |
| reverse vs baseline | 5.437, 5.782, 5.904, 5.775, 5.378, 5.263, 5.799 | 5.615 | 5.775 | 7/0/0 | 5.568–5.676 | c2rpqs/234 | c2rpqs/234 |
| paired vs baseline | 7.602, 7.701, 7.279, 7.523, 7.441, 7.461, 7.528 | 7.504 | 7.523 | 7/0/0 | 7.472–7.542 | — | — |
| independent vs baseline | 6.931, 7.376, 7.265, 7.287, 7.362, 7.335, 7.280 | 7.261 | 7.287 | 7/0/0 | 7.242–7.317 | — | — |
| meeting vs heuristic | 1.124, 0.994, 1.013, 1.012, 1.029, 1.053, 1.022 | 1.035 | 1.022 | 6/0/1 | 1.020–1.041 | — | — |

## HTTP cold

Common queries include c2rpqs/123, c2rpqs/124, c2rpqs/125, c2rpqs/126, c2rpqs/127, c2rpqs/129, c2rpqs/132, c2rpqs/133, c2rpqs/234.

| Policy | Matched / 70 | Timeouts¹ | Restarts | Verified/s | p50 ms | p95 ms | p99 ms | Max worker MiB |
|---|---|---|---|---|---|---|---|---|
| baseline | 63 | 7 | 0 | 0.085 | 1607.232 | 10290.108 | 10681.551 | 4228.918 |
| forward | 70 | 0 | 0 | 0.443 | 774.369 | 3514.336 | 3712.141 | 7159.617 |
| heuristic | 70 | 0 | 0 | 0.442 | 682.838 | 3634.550 | 3846.754 | 7057.117 |
| meeting | 70 | 0 | 0 | 0.436 | 651.869 | 3716.928 | 3863.191 | 7044.504 |
| reverse | 70 | 0 | 0 | 0.392 | 869.108 | 4416.371 | 4714.167 | 7143.121 |
| paired | 70 | 0 | 0 | 0.439 | 663.534 | 3666.847 | 3865.311 | 7074.445 |
| independent | 70 | 0 | 0 | 0.381 | 743.828 | 6906.039 | 7235.601 | 7028.004 |

¹ Includes engine and supervisor deadlines.

| Candidate vs control | Speedups by block 0–6 | Geometric mean | Median | W/T/L | Omit-one geometric mean | Slower in paired sum | Slower in any block |
|---|---|---|---|---|---|---|---|
| forward vs baseline | 7.423, 6.819, 7.074, 6.866, 7.187, 7.122, 6.889 | 7.051 | 7.074 | 7/0/0 | 6.991–7.091 | — | — |
| heuristic vs baseline | 6.807, 7.171, 6.993, 6.916, 7.444, 7.053, 7.145 | 7.073 | 7.053 | 7/0/0 | 7.013–7.118 | — | — |
| meeting vs baseline | 6.495, 6.866, 6.587, 6.674, 7.035, 7.321, 7.010 | 6.850 | 6.866 | 7/0/0 | 6.775–6.911 | — | — |
| reverse vs baseline | 5.673, 5.126, 5.368, 4.939, 5.250, 5.177, 5.269 | 5.253 | 5.250 | 7/0/0 | 5.186–5.308 | c2rpqs/234 | c2rpqs/234 |
| paired vs baseline | 7.178, 7.050, 6.538, 6.700, 7.190, 7.287, 7.123 | 7.005 | 7.123 | 7/0/0 | 6.959–7.086 | — | — |
| independent vs baseline | 7.192, 6.956, 6.709, 6.272, 7.146, 6.945, 6.512 | 6.812 | 6.945 | 7/0/0 | 6.750–6.906 | c2rpqs/234 | c2rpqs/234 |
| meeting vs heuristic | 0.954, 0.957, 0.942, 0.965, 0.945, 1.038, 0.981 | 0.968 | 0.957 | 1/0/6 | 0.957–0.973 | — | — |

## HTTP repeat

Common queries include c2rpqs/123, c2rpqs/124, c2rpqs/125, c2rpqs/126, c2rpqs/127, c2rpqs/129, c2rpqs/132, c2rpqs/133, c2rpqs/234.

| Policy | Matched / 70 | Timeouts¹ | Restarts | Verified/s | p50 ms | p95 ms | p99 ms | Max worker MiB |
|---|---|---|---|---|---|---|---|---|
| baseline | 63 | 7 | 0 | 0.086 | 1232.469 | 10208.555 | 10267.275 | 3289.215 |
| forward | 70 | 0 | 0 | 0.488 | 711.131 | 2962.530 | 3129.091 | 5688.707 |
| heuristic | 70 | 0 | 0 | 0.481 | 665.876 | 3060.009 | 3285.970 | 5726.203 |
| meeting | 70 | 0 | 0 | 0.487 | 697.358 | 3058.385 | 3321.223 | 5688.738 |
| reverse | 70 | 0 | 0 | 0.415 | 894.384 | 4153.371 | 4350.391 | 5769.562 |
| paired | 70 | 0 | 0 | 0.489 | 655.729 | 2979.231 | 3232.103 | 5765.867 |
| independent | 70 | 0 | 0 | 0.417 | 677.036 | 6186.680 | 6617.503 | 5711.852 |

¹ Includes engine and supervisor deadlines.

| Candidate vs control | Speedups by block 0–6 | Geometric mean | Median | W/T/L | Omit-one geometric mean | Slower in paired sum | Slower in any block |
|---|---|---|---|---|---|---|---|
| forward vs baseline | 7.493, 7.171, 7.634, 7.744, 7.387, 7.488, 7.591 | 7.499 | 7.493 | 7/0/0 | 7.459–7.555 | — | — |
| heuristic vs baseline | 7.531, 7.698, 7.499, 7.721, 7.023, 6.874, 7.873 | 7.452 | 7.531 | 7/0/0 | 7.384–7.553 | — | — |
| meeting vs baseline | 7.477, 7.817, 7.494, 7.671, 7.430, 7.024, 7.692 | 7.511 | 7.494 | 7/0/0 | 7.462–7.596 | — | — |
| reverse vs baseline | 5.359, 5.500, 5.614, 5.527, 5.592, 5.146, 5.124 | 5.406 | 5.500 | 7/0/0 | 5.372–5.454 | c2rpqs/234 | c2rpqs/234 |
| paired vs baseline | 8.063, 7.336, 7.831, 7.394, 7.530, 7.416, 7.595 | 7.591 | 7.530 | 7/0/0 | 7.515–7.635 | — | — |
| independent vs baseline | 7.090, 8.157, 7.372, 7.652, 7.512, 7.042, 7.166 | 7.419 | 7.372 | 7/0/0 | 7.302–7.483 | — | — |
| meeting vs heuristic | 0.993, 1.016, 0.999, 0.994, 1.058, 1.022, 0.977 | 1.008 | 0.999 | 3/0/4 | 1.000–1.013 | — | — |

## Paired completion and typed agreement

Each row has 70 pairs. Left and right refer to the stated order. A typed comparison requires two complete answers. Two equal wrong answers can agree while both fail V3.

| Left / right | Fixed | Policy | Both verified | Left only | Right only | Neither | Agree | Disagree | Incomplete |
|---|---|---|---|---|---|---|---|---|---|
| cold / repeat | ids | baseline | 63 | 0 | 0 | 7 | 63 | 0 | 7 |
| cold / repeat | ids | forward | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | ids | heuristic | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | ids | meeting | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | ids | reverse | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | ids | paired | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | ids | independent | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | baseline | 63 | 0 | 0 | 7 | 63 | 0 | 7 |
| cold / repeat | http | forward | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | heuristic | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | meeting | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | reverse | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | paired | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| cold / repeat | http | independent | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | baseline | 63 | 0 | 0 | 7 | 63 | 0 | 7 |
| ids / http | cold | forward | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | heuristic | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | meeting | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | reverse | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | paired | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | cold | independent | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | baseline | 63 | 0 | 0 | 7 | 63 | 0 | 7 |
| ids / http | repeat | forward | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | heuristic | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | meeting | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | reverse | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | paired | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
| ids / http | repeat | independent | 70 | 0 | 0 | 0 | 70 | 0 | 0 |
