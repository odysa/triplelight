# Sparse membership on one positive-return query

## Complete request accounting

| Phase | Workers | Calls | Matches | Limits | Accepted | Declined | Blocked | Audit exit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pilot | 2 | 2 | 2 | 0 | 2 | 0 | 0 | 0 |
| diagnostic | 56 | 56 | 42 | 14 | 18 | 6 | 0 | 3 |
| timed | 128 | 256 | 192 | 64 | 0 | 0 | 0 | 3 |
| confirm | 24 | 24 | 24 | 0 | 24 | 0 | 0 | 0 |

All 210 launches and 338 requests were accounted for. There were 260 typed matches and 78 query memory limits, including 39 HTTP 503 responses. The diagnostic included 24 single-relation controls. All matched, and none produced a union probe. The 14 diagnostic refusals were eight Off, four Raw and two Dense. All 64 timed refusals were Off. No mismatches, missing bodies for successful responses, timeouts, blocked slots or missing services were observed. Exit 3 records an adverse but auditable phase. All four acquisition exits were zero.

Acceptance and decline count internal events only. No trace was requested during timing. Among 50 traced enabled target calls, 44 were accepted and matched and six declined and ended in memory limits. The 24 fresh Sparse confirmations used the 1 MiB setting. They were admitted independently by interface using the successful low-budget diagnosis, all three corresponding controls and consistent probe counts. Each API had 12 direct matches out of 12 assigned. Neither the pilot nor diagnosis counts toward that 12.

## What fits at each allowance?

Both interfaces reported the same internal counters in each paired diagnostic. Raw retains 8-byte identifiers. Dense and Sparse use blocks of up to 129 identifiers. Dense uses direct rank membership, as does Raw. Sparse keeps the inverse for active vertices only.

Below, IDs are retained bytes, SCC is the paid workspace for strongly connected components, and search is their sum when a workspace was charged. A prefix counts candidates visited before refusal. Raw has no measured component peak. An absent subtotal gives no evidence of a free traversal.

| Strategy | MiB | Admission | Domain | Candidates | IDs B | SCC B | Search B | Peak B | Seeks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw | 1 | declined | prefix | 87,379 | 524,288 | 0 | — | — | 281,464 |
| Raw | 2 | declined | prefix | 174,761 | 1,048,576 | 0 | — | — | 554,305 |
| Raw | 4 | accepted | full | 179,616 | 1,436,928 | 743,840 | 2,180,768 | — | 1,287,964 |
| Raw | 1,024 | accepted | full | 179,616 | 1,436,928 | 3,615,136 | 5,052,064 | — | 1,287,964 |
| Dense | 1 | declined | full | 179,616 | 409,424 | 0 | — | 410,448 | 570,131 |
| Dense | 2 | accepted | full | 179,616 | 409,424 | 743,840 | 1,153,264 | 1,153,264 | 1,287,964 |
| Dense | 4 | accepted | full | 179,616 | 409,424 | 3,615,136 | 4,024,560 | 4,024,560 | 1,287,964 |
| Dense | 1,024 | accepted | full | 179,616 | 409,424 | 3,615,136 | 4,024,560 | 4,024,560 | 1,287,964 |
| Sparse | 1 | accepted | full | 179,616 | 409,424 | 638,910 | 1,048,334 | 1,048,334 | 1,287,964 |
| Sparse | 2 | accepted | full | 179,616 | 409,424 | 968,736 | 1,378,160 | 1,378,160 | 1,287,964 |
| Sparse | 4 | accepted | full | 179,616 | 409,424 | 968,736 | 1,378,160 | 1,378,160 | 1,287,964 |
| Sparse | 1,024 | accepted | full | 179,616 | 409,424 | 968,736 | 1,378,160 | 1,378,160 | 1,287,964 |

At 1 MiB Dense finished the column and declined before charging the search. Its 409,424 bytes of IDs plus 718,464 bytes of direct rank state and a 22,816-byte hierarchy would require 1,150,704 bytes before the stack. The reported 410,448-byte peak reflects column construction. Comparing this partial peak with the completed sparse search as a win for Dense would be misleading.

At 2 MiB Dense allocated a 2,560-byte stack. At 4 MiB and above it paid 2,873,856 stack bytes. Sparse paid for all 65,535 slots at 2 MiB and above. Consequently the measured peak for Sparse was **19.50% higher at 2 MiB** and **65.76% lower at 1 GiB** versus Dense. Admission can improve even when reserving extra space costs more at an intermediate allowance.

Every accepted target probe reported 570,131 fill seeks, 717,598 edge seeks and 235 ordering seeks, for 1,287,964 total index seeks. They count calls, including memory hits. They exclude subsequent fallback work after a decline. The [probe ledger](accounting.tsv) separates all four seek categories, including the preliminary counting work seen on the two refused Raw settings.

### Why the 1 MiB search completed

The 179,616 ranks occupy 2,807 groups of 64. Each three-level bitmap costs 8 × (2,807 + 44 + 1) = 22,816 bytes. Two bitmaps and the 2,807 two-byte bucket heads cost 51,246 bytes. Each paid slot adds a four-byte rank with a self-loop flag, a two-byte predecessor and an eight-byte traversal frame. The absent predecessor sentinel leaves 65,535 addressable slots.

| MiB | Paid slots | Active peak | Depth peak | Longest lookup | Unused slots | Stack B | Peak B |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 41,976 | 75 | 27 | 4 | 41,901 | 587,664 | 1,048,334 |
| 2 | 65,535 | 75 | 27 | 4 | 65,460 | 917,490 | 1,378,160 |
| 4 | 65,535 | 75 | 27 | 4 | 65,460 | 917,490 | 1,378,160 |
| 1,024 | 65,535 | 75 | 27 | 4 | 65,460 | 917,490 | 1,378,160 |

At 1 MiB the search paid 51,246 + 14 × 41,976 = 638,910 bytes. With the retained column the subtotal was 1,048,334 bytes. At most 75 active slots were simultaneously occupied. Depth alone would have undercounted unresolved vertices because the traversal can return from a branch while some of its vertices still await component closure.

The 242-byte difference from the allowance includes other outstanding query charges. If the allocator took the largest fitting multiple of 14 under the same ledger, those charges at slot selection were between 229 and 242 bytes. This range says nothing about untracked allocations or process headroom.

The peak equals the maximum of column construction, search and materialization. Only one bitmap survives into materialization, together with 409,424 retained ID bytes and 7,520 output bytes. Summing all three stages would count nonoverlapping reservations together.

The longest observed inverse lookup examined four entries. Four times the edge-seek count bounds the number of bucket comparisons by 2,870,392. The product is an upper bound. No total comparison counter was observed. The [sparse table](sparse.tsv) also gives a sufficient full-run depth equal to paid slots minus 235. Unresolved off-path ranks have a return to an earlier active vertex, so their count cannot exceed the number of positive answers. A prefix of the traversal cannot certify its eventual peak.

## Timed requests at 1 GiB

Milliseconds on the native clocks. With 16 values, nearest-rank p50 selects the eighth sorted observation. Both p95 and p99 select the largest observation. Serial QPS divides 16 by the sum of their durations in seconds. A dash means that at least one required answer was unavailable. The [latency table](latency.tsv) also reports wall times.

### Embedded Rust

![Embedded Rust first and repeat requests with paired changes](rust.svg)

| Strategy | First | p50 | p95 = p99 | QPS | Repeat | p50 | p95 = p99 | QPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Off | 0/16 | — | — | — | 0/16 | — | — | — |
| Raw | 16/16 | 2,174.5 | 2,285.5 | 0.458 | 16/16 | 471.5 | 503.7 | 2.098 |
| Dense | 16/16 | 2,138.6 | 2,301.7 | 0.462 | 16/16 | 464.5 | 521.6 | 2.118 |
| Sparse | 16/16 | 2,182.3 | 2,336.9 | 0.456 | 16/16 | 465.3 | 526.1 | 2.148 |

### Loopback HTTP

![Loopback HTTP first and repeat requests with paired changes](http.svg)

| Strategy | First | p50 | p95 = p99 | QPS | Repeat | p50 | p95 = p99 | QPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Off | 0/16 | — | — | — | 0/16 | — | — | — |
| Raw | 16/16 | 2,229.6 | 2,301.2 | 0.447 | 16/16 | 464.3 | 498.5 | 2.128 |
| Dense | 16/16 | 2,239.9 | 2,348.9 | 0.445 | 16/16 | 466.5 | 533.2 | 2.123 |
| Sparse | 16/16 | 2,243.0 | 2,327.2 | 0.449 | 16/16 | 455.4 | 493.4 | 2.171 |

### Regressions and sensitivity

Each row pairs calls with the same interface, pass and block. Above one means slower. The leave-one-out range gives the smallest and largest geometric means obtained by dropping each block in turn. This is a descriptive influence check. Every original result remains in the registered comparison.

| Relative time | API | Pass | Geometric mean | Ratio of sums | Slower / 16 | Worst (block) | Leave one out |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dense / Raw | Embedded Rust | first | 0.9893 | 0.9894 | 6 | 1.0581 (13) | 0.9849–0.9925 |
| Sparse / Raw | Embedded Rust | first | 1.0028 | 1.0032 | 7 | 1.0996 (7) | 0.9967–1.0074 |
| Sparse / Dense | Embedded Rust | first | 1.0137 | 1.0139 | 11 | 1.1029 (11) | 1.0080–1.0195 |
| Dense / Raw | Embedded Rust | repeat | 0.9906 | 0.9908 | 7 | 1.1121 (10) | 0.9829–0.9987 |
| Sparse / Raw | Embedded Rust | repeat | 0.9760 | 0.9767 | 5 | 1.1247 (7) | 0.9669–0.9842 |
| Sparse / Dense | Embedded Rust | repeat | 0.9854 | 0.9858 | 6 | 1.1593 (7) | 0.9747–0.9922 |
| Dense / Raw | Loopback HTTP | first | 1.0058 | 1.0058 | 7 | 1.0579 (14) | 1.0024–1.0090 |
| Sparse / Raw | Loopback HTTP | first | 0.9973 | 0.9975 | 8 | 1.0523 (14) | 0.9937–1.0018 |
| Sparse / Dense | Loopback HTTP | first | 0.9915 | 0.9917 | 7 | 1.0390 (6) | 0.9885–0.9979 |
| Dense / Raw | Loopback HTTP | repeat | 1.0024 | 1.0025 | 9 | 1.0927 (9) | 0.9966–1.0082 |
| Sparse / Raw | Loopback HTTP | repeat | 0.9803 | 0.9803 | 7 | 1.0875 (16) | 0.9735–0.9869 |
| Sparse / Dense | Loopback HTTP | repeat | 0.9780 | 0.9778 | 5 | 1.0958 (11) | 0.9706–0.9873 |

The most adverse Sparse / Dense repeat on embedded Rust occurred in block 7. Sparse took 526.1 ms and Dense took 453.8 ms. The full-sample geometric mean favored Sparse on this pass. On the first Rust call, Sparse lost in 11 of 16 blocks and had the larger maximum. On HTTP repeats it lost in five blocks, with the worst loss in block 11. With this sample size these maxima do not establish a population tail or distributional shape.

[Every paired ratio](pairs.tsv) · [Every slower observation](losses.tsv) · [All requests](data/calls.tsv)

### Time to memory refusal

All 64 timed Off calls reached the query allowance. These are durations to failure in milliseconds. They are excluded from successful-answer rates, percentiles and paired ratios. No timed comparison to a successful Off request or to an unpatched build exists.

| API | Pass | Refusals | Minimum | p50 | Maximum |
|---|---:|---:|---:|---:|---:|
| Embedded Rust | first | 16 | 3,086.2 | 3,143.4 | 3,309.1 |
| Embedded Rust | repeat | 16 | 2,852.5 | 2,967.3 | 3,073.9 |
| Loopback HTTP | first | 16 | 3,089.5 | 3,221.4 | 3,566.8 |
| Loopback HTTP | repeat | 16 | 2,658.6 | 2,774.5 | 4,339.2 |

[Time to refusal on both clocks](time-to-limit.tsv)

## Process and group memory

Worker peak RSS includes startup and both timed queries. The cgroup peak additionally covers the collector and charged file cache. Values below are in MiB, shown as nearest-rank p50 and maximum across workers. Per arm and API there are 16 timed workers or 12 fresh confirmation workers. The latter made one traced call each.

| Phase | Strategy | Rust RSS | Rust group | HTTP RSS | HTTP group |
|---|---:|---:|---:|---:|---:|
| timed | Off | 3,548.87 / 3,562.65 | 4,532.30 / 4,540.73 | 3,535.44 / 3,596.20 | 4,520.13 / 4,568.93 |
| timed | Raw | 1,773.47 / 1,773.61 | 3,044.71 / 3,046.54 | 1,783.51 / 1,787.79 | 3,052.83 / 3,057.18 |
| timed | Dense | 1,769.36 / 1,769.73 | 3,040.53 / 3,041.97 | 1,774.77 / 1,775.26 | 3,043.55 / 3,045.29 |
| timed | Sparse | 1,775.16 / 1,775.43 | 3,045.46 / 3,047.13 | 1,780.82 / 1,781.84 | 3,049.12 / 3,050.69 |
| confirm | Sparse | 1,769.28 / 1,769.53 | 3,040.23 / 3,040.81 | 1,772.92 / 1,773.46 | 3,041.50 / 3,042.52 |

In matched timed blocks, peak RSS was higher for Sparse than Dense in all 16 Rust pairs and all 16 HTTP pairs. The nearest-rank p50 of the **paired** differences was 5.79 MiB in Rust and 6.05 MiB in HTTP. The lower high-budget component charge did not translate into lower process peaks. These counters do not identify the reason.

[All worker observations](data/workers.tsv) · [Grouped resource summaries](resources.tsv)
