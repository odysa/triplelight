# Sparse COUNT pilot results

TL denotes TripleLight. OX denotes Oxigraph. Each interface and attempt stays separate.

## All assignments

| Attempt | OK starts | Failed | Blocked | Exact gates | Ungraded gates | Exact SELECTs | Ungraded SELECTs |
|---|---|---|---|---|---|---|---|
| Python 1 | 8 | 0 | 0 | 8 | 0 | 240 | 0 |
| HTTP 1 | 0 | 1 | 7 | 0 | 8 | 0 | 240 |
| HTTP 2 | 8 | 0 | 0 | 8 | 0 | 240 | 0 |

HTTP 1 failed during listener verification before its gate. The other seven starts were blocked.
No response differed from the reference. Only complete attempts contribute timings.

## Service duration and derived rate

| Attempt | Sweep | Arm | Calls | p50 µs | p95 µs | p99 µs | Sum ms | Calls per service second |
|---|---|---|---|---|---|---|---|---|
| Python 1 | first | TL | 60 | 98.208 | 176.792 | 285.875 | 6.610 | 9,077.10 |
| Python 1 | first | OX | 60 | 4686.042 | 6050.125 | 6734.875 | 288.666 | 207.85 |
| Python 1 | repeat | TL | 60 | 46.792 | 81.791 | 85.875 | 3.078 | 19,492.92 |
| Python 1 | repeat | OX | 60 | 4501.583 | 5609.333 | 5661.458 | 274.658 | 218.45 |
| HTTP 2 | first | TL | 60 | 1217.250 | 7969.333 | 18638.625 | 143.191 | 419.02 |
| HTTP 2 | first | OX | 60 | 13596.333 | 26548.667 | 29883.500 | 848.594 | 70.71 |
| HTTP 2 | repeat | TL | 60 | 895.625 | 3318.708 | 5313.375 | 80.929 | 741.39 |
| HTTP 2 | repeat | OX | 60 | 14056.333 | 22465.417 | 32106.250 | 874.455 | 68.61 |

Nearest ranks are 30, 57 and 60 of 60. Here p99 equals the largest observation.
Rate divides the call count by summed service time. Setup and time between calls are excluded.

## Paired OX to TL duration ratios

| Attempt | Sweep | Median geometric ratio | Median ratio of sums | TL lower | OX lower | Ties |
|---|---|---|---|---|---|---|
| Python 1 | first | 46.019 | 42.860 | 60 | 0 | 0 |
| Python 1 | repeat | 92.655 | 89.012 | 60 | 0 | 0 |
| HTTP 2 | first | 8.096 | 5.716 | 58 | 2 | 0 |
| HTTP 2 | repeat | 12.372 | 11.140 | 60 | 0 | 0 |

The primary estimate is the median of four block geometric means of 15 paired ratios.
The next column takes the median of four within-block ratios of total duration.
Ratios above one favor TL. The last three columns count matched positions.

## Block geometric ratios in execution order

| Attempt | Sweep | 0 TL first forward | 1 OX first forward | 2 OX first reverse | 3 TL first reverse |
|---|---|---|---|---|---|
| Python 1 | first | 45.637 | 44.844 | 49.327 | 46.400 |
| Python 1 | repeat | 92.429 | 91.015 | 95.832 | 92.881 |
| HTTP 2 | first | 7.914 | 6.744 | 8.672 | 8.278 |
| HTTP 2 | repeat | 12.125 | 12.618 | 13.474 | 9.790 |

## Within-start repeat comparisons

| Attempt | Arm | Repeat lower | Repeat higher | Ties | First sum divided by repeat sum |
|---|---|---|---|---|---|
| Python 1 | TL | 59 | 1 | 0 | 2.147 |
| Python 1 | OX | 48 | 12 | 0 | 1.051 |
| HTTP 2 | TL | 43 | 17 | 0 | 1.769 |
| HTTP 2 | OX | 29 | 31 | 0 | 0.970 |

## All matched positions with lower OX duration

| Attempt | Sweep | Block | Position | Forward index | TL µs | OX µs |
|---|---|---|---|---|---|---|
| HTTP 2 | first | 1 | 11 | 11 | 7969.333 | 7462.625 |
| HTTP 2 | first | 2 | 10 | 6 | 18638.625 | 17536.917 |

Positions and forward indices start at one. Blocks start at zero.
