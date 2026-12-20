# Why the empty HTTP response got slower

[Control design and equations](crj-corpus-worker-age.md) ·
[All paired observations](../bench/results/crj-corpus/worker-age/summary.json) ·
[Original mirrored results](crj-corpus-mirror-results.md)

The original HTTP regression on `c2rpqs/124` did not recur at its
original size when both controls had the same worker history. Against
main, the four measured meeting calls were **391.22 ms slower in total**
in the original schedule. They were **48.77 ms faster** when both
workers were fresh and **0.99 ms slower** when both had executed
`/234` three times. Those three primer calls reproduced only a small
part of the original difference between a fresh meeting process and
a continuing control.

## Complete answers and measured exposure

Both jobs on each interface used the same Linux boot, store, binaries,
limits and mirrored launch order as before. All 576 new calls matched
the independent HDT reference. That includes 384 complete empty bags
for `/124` and 192 nine-row bags for `/234`. There were 32 starts per
job, zero restarts, zero OOM kills and zero observed cgroup read bytes.
The last observation leaves process-local caches and CPU work unresolved.

| Design | Interface | Requests | Job s | Typed/s | First target p50 / p95 / p99 ms | Peak MiB | Residual s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fresh | HTTP | 96 | 212 | 0.452830 | 597.5 / 630.6 / 643.2 | 2,031 | 164.671 |
| Fresh | Rust | 96 | 210 | 0.457143 | 583.7 / 638.8 / 642.8 | 1,962 | 163.659 |
| Primed | HTTP | 192 | 239 | 0.803347 | 570.4 / 612.2 / 639.1 | 2,327 | 163.185 |
| Primed | Rust | 192 | 236 | 0.813559 | 568.6 / 602.6 / 620.4 | 2,332 | 160.744 |

The first-target column uses the first `/124` call in each of 32
processes, pooled over eight policies. Nearest-rank p99 is the maximum.
Peak is the largest lifetime worker cgroup high-water mark. The residual
is total job time less the sum of request walls. Whole-second timestamps
introduce up to one second of rounding uncertainty. Readiness and
supervisor costs are in the residual. Rates use all attempts and include
initialization. The primed design has twice as many requests per start,
half of them different queries.

## Each policy against main

All differences below sum four paired first exposures in milliseconds.
Positive means slower. Original uses the fixed ten-query schedule.
Fresh and primed hold the corresponding histories equal on both sides.
Mapped selects the fresh or primed observation according to whether
the original process was serving its first query or a later query.
Residual subtracts mapped from original. The right column counts faster
pairs out of four separately for the two equal-history designs.

| Interface | Arm | Original | Fresh | Primed | Mapped | Residual | Wins fresh / primed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HTTP | disabled | +19.95 | −35.21 | −47.19 | −47.19 | +67.14 | 3 / 3 |
| HTTP | forward | +442.99 | −27.59 | −72.40 | +40.95 | +402.04 | 3 / 3 |
| HTTP | reverse | +392.15 | −97.10 | −171.21 | −28.57 | +420.72 | 3 / 4 |
| HTTP | heuristic | +505.31 | +3.93 | −81.71 | +72.47 | +432.84 | 3 / 3 |
| HTTP | independent | +450.34 | −85.99 | −77.33 | −17.46 | +467.80 | 4 / 3 |
| HTTP | paired | +507.15 | −28.34 | −81.23 | +40.20 | +466.96 | 2 / 4 |
| HTTP | meeting | +391.22 | −48.77 | +0.99 | +19.77 | +371.45 | 3 / 1 |
| Rust | disabled | −57.70 | −41.16 | +0.21 | +0.21 | −57.91 | 3 / 2 |
| Rust | forward | −272.08 | −184.18 | −146.94 | −146.94 | −125.14 | 4 / 4 |
| Rust | reverse | −202.07 | −192.53 | −184.98 | −184.98 | −17.09 | 4 / 4 |
| Rust | heuristic | −245.77 | −196.68 | −95.60 | −95.60 | −150.17 | 3 / 4 |
| Rust | independent | −169.53 | −71.45 | −86.81 | −86.81 | −82.72 | 3 / 4 |
| Rust | paired | −266.46 | −123.94 | −75.30 | −75.30 | −191.16 | 3 / 3 |
| Rust | meeting | −210.01 | −221.97 | −61.88 | −61.88 | −148.13 | 4 / 2 |

The mapped residual was positive on all 24 enabled HTTP policy-pass
pairs and negative on 22 of 24 embedded pairs. They share controls.
These counts are descriptive and cannot be treated as independent trials.

Disabled uses the same build as meeting. Meeting lost 371.26 ms over
the original four HTTP calls against disabled. With both fresh it saved
13.56 ms in total despite losing three passes. With both primed it lost
48.18 ms. In embedded Rust it saved 152.30, 180.81 and 62.09 ms in the
three designs respectively. The sign and absolute size of a small
difference can depend on a single observation or the choice of control.

## First exposure versus exact repetition

Each entry is the mean in milliseconds over four launches. The original
job contains just one target call per launch. The groups of three are
successive `/124` calls within one process.

| Interface | Arm | Original | Fresh 1 / 2 / 3 | Primed 1 / 2 / 3 |
| --- | --- | ---: | ---: | ---: |
| HTTP | main | 465.70 | 607.66 / 455.71 / 447.86 | 590.52 / 458.79 / 449.43 |
| HTTP | disabled | 470.69 | 598.85 / 453.62 / 441.63 | 578.72 / 443.97 / 427.61 |
| HTTP | meeting | 563.51 | 595.46 / 451.71 / 433.20 | 590.77 / 441.35 / 443.01 |
| Rust | main | 470.80 | 620.71 / 449.95 / 447.53 | 590.53 / 446.29 / 430.72 |
| Rust | disabled | 456.37 | 610.42 / 445.92 / 451.78 | 590.58 / 437.17 / 430.94 |
| Rust | meeting | 418.30 | 565.22 / 414.31 / 413.04 | 575.06 / 416.70 / 413.11 |

Every second and third target call was faster than the first across
all 128 new processes. Three other-query primers reduced first-target
time by 23.73 ms on average over all 32 HTTP pairs and by 18.29 ms on
Rust. Repeating `/124` itself in the fresh design saved 151.17 ms on
HTTP and 156.67 ms on Rust for the second call.

An important asymmetry remains. The original surviving control had
processed five other queries and a timeout, while the primed control
had processed three copies of a short query. The original HTTP main
mean of 465.70 ms was much closer to repeated target latency than to
the primed first exposure. A future experiment could replay the
original predecessor prefix and randomly replace or retain the worker
before `/124` while keeping the prefix and policy fixed. This study
cannot isolate which predecessor, cached state or job-level drift
explains the residual. It provides no basis for changing the default
kernel or the worker recycling protocol.
