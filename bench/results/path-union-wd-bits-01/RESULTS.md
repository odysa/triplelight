# Sparse cycle search on a selected WDBench target

The four phases assigned 236 calls to 172 services. Independent reference checks recorded **156 matches** and **80 query memory limits**. Each interface had 78 matches and 40 limits. All the limits came from ordinary evaluation on one of the two patched builds. All 40 HTTP failures returned status 503.

## Accounting for every request

| Phase | Workers | Calls | Matches | Limits | Acceptances | Blocked | Run exit | Audit exit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pilot | 4 | 4 | 4 | 0 | 4 | 0 | 0 | 0 |
| diagnostic | 56 | 56 | 40 | 16 | 16 | 0 | 0 | 3 |
| timed | 64 | 128 | 64 | 64 | 0 | 0 | 0 | 3 |
| confirm | 48 | 48 | 48 | 0 | 48 | 0 | 0 | 0 |

An audit exit of 3 records the adverse outcomes. No assignment was retried, replaced or excluded. The workers exited normally in Rust and were stopped by SIGTERM after HTTP collection. Each phase had equally many launches of each interface.

Both controls with the selector unset reached the memory limit on the target at every tested allowance. The diagnostic also included three single-relation queries at 1 GiB, each once per build, switch state and interface. All 24 matched their independent 30-, 46- or 204-row answer with no union marker.

A direct match requires both a positive activation event and a correct API result. Each enabled target in the pilot, diagnostic and confirmation met that requirement. Timed requests had tracing disabled. The independent 1 GiB diagnostic supports the timing comparison. Confirmation used the separate 1 MiB diagnostic plus controls.

| 1 MiB cell | Diagnostic unit | Fresh launches | Direct matches | Confirmation units |
|---|---:|---:|---:|---:|
| Embedded Rust · Lowlink | 1 | 12 | 12 | 1, 8, 10, 15, 17, 24, 26, 31, 33, 40, 42, 47 |
| Embedded Rust · Gabow | 2 | 12 | 12 | 2, 7, 9, 16, 18, 23, 25, 32, 34, 39, 41, 48 |
| Loopback HTTP · Lowlink | 8 | 12 | 12 | 4, 5, 11, 14, 20, 21, 27, 30, 36, 37, 43, 46 |
| Loopback HTTP · Gabow | 7 | 12 | 12 | 3, 6, 12, 13, 19, 22, 28, 29, 35, 38, 44, 45 |

## Where the bytes went

The traced searches used a common compressed column of 179,616 ranks. Each of the eight rows below represents one diagnostic per interface. Both interfaces reported the same charges. The pilot and confirmations reproduced the corresponding 1 MiB charges. Capacities are inferred from paid bytes. An interval lists every capacity consistent with the evidence.

| Allowance · strategy | Slot capacity | Paid slots | Fixed | Stack | Search | Component peak | Peak saved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 MiB · Lowlink | 41,976 | 41,976 | 51,246 | 587,664 | 638,910 | 1,048,334 | — |
| 1 MiB · Gabow | 70,081–70,144 | 512 | 56,860 | 25,224 | 82,084 | 491,508 | 53.12% |
| 2 MiB · Lowlink | 65,535 | 65,535 | 51,246 | 917,490 | 968,736 | 1,378,160 | — |
| 2 MiB · Gabow | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 61.95% |
| 4 MiB · Lowlink | 65,535 | 65,535 | 51,246 | 917,490 | 968,736 | 1,378,160 | — |
| 4 MiB · Gabow | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 61.95% |
| 1,024 MiB · Lowlink | 65,535 | 65,535 | 51,246 | 917,490 | 968,736 | 1,378,160 | — |
| 1,024 MiB · Gabow | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 61.95% |

Search bytes combine fixed and stack charges. The ID column retained 409,424 bytes after a 410,448-byte construction peak. Materialization retained that column, one 22,816-byte bitmap hierarchy and 7,520 bytes of output, totaling 439,760 bytes. The peak is the largest of construction, retained IDs plus search, and materialization. Search determined every peak.

At 1 MiB, Gabow spent 5,614 more bytes on bucket heads and 562,440 fewer on the stack. The net difference was **556,826 bytes**. The 2, 4 and 1,024 MiB diagnostics all saved **853,724 bytes**. A larger allowance can increase the workspace reservation even with identical activity.

### Traversal counters

| Strategy | Traces | Count | Fill | Edge | Order | All seeks | Active peak | Depth | Bucket steps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Lowlink | 34 | 0 | 570,131 | 717,598 | 235 | 1,287,964 | 75 | 27 | 4 |
| Gabow | 34 | 0 | 570,131 | 717,598 | 235 | 1,287,964 | 75 | 27 | 4 |

All 34 traced pairs agreed on these counters. A vertex may stay active after its depth-first call returns. At peak, 75 of 179,616 candidates remained active. The traversal measured a maximum depth of 27. The longest bucket walk took four comparisons. Multiplying four by the 717,598 edge seeks bounds comparisons by 2,870,392. The seek counts measure logical probes. They give no physical disk-read count or timing for a single probe.

## Process and cgroup peaks

Each timed worker supplied two requests and one process peak. The table uses one measurement per worker. The ordinary arms remain in the table even though they reached the query memory limit. Values are empirical nearest-rank medians and maxima across eight workers.

| 1 GiB cell | RSS p50 KiB | RSS max KiB | Cgroup p50 bytes | Cgroup max bytes |
|---|---:|---:|---:|---:|
| Loopback HTTP · Gabow | 1,817,840 | 1,817,984 | 3,191,484,416 | 3,192,672,256 |
| Loopback HTTP · Gabow off | 3,833,152 | 4,290,400 | 5,102,575,616 | 5,569,642,496 |
| Loopback HTTP · Lowlink | 1,823,788 | 1,824,300 | 3,197,919,232 | 3,199,373,312 |
| Loopback HTTP · Lowlink off | 3,833,148 | 4,294,452 | 5,100,576,768 | 5,566,369,792 |
| Embedded Rust · Gabow | 1,811,624 | 1,811,944 | 3,187,978,240 | 3,189,387,264 |
| Embedded Rust · Gabow off | 3,809,984 | 3,810,116 | 5,078,941,696 | 5,081,878,528 |
| Embedded Rust · Lowlink | 1,817,756 | 1,817,764 | 3,194,687,488 | 3,195,490,304 |
| Embedded Rust · Lowlink off | 3,809,980 | 3,810,104 | 5,077,204,992 | 5,080,666,112 |

The next table takes **Gabow minus Lowlink** in each matched block before aggregating. Paired medians can differ from a difference of arm medians. The signed changes include allocator, process and kernel effects beyond the operator charges.

| Cohort | Pairs | Lower RSS | RSS p50 Δ KiB | RSS max Δ KiB | Lower cgroup | Cgroup p50 Δ bytes | Cgroup max Δ bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| timed · Embedded Rust | 8 | 8 | -6,064 | -5,816 | 8 | -7,278,592 | -4,112,384 |
| timed · Loopback HTTP | 8 | 8 | -6,048 | -5,532 | 8 | -6,668,288 | -5,738,496 |
| confirm · Embedded Rust | 12 | 12 | -3,820 | -3,484 | 12 | -4,943,872 | -2,826,240 |
| confirm · Loopback HTTP | 12 | 12 | -2,152 | -1,460 | 12 | -1,757,184 | -409,600 |

In 40 of 40 timed and confirmation pairs, the two services recorded identical filesystem input counts, major page faults and source pages resident after use. The measurements span entire worker lifetimes. Minor faults and CPU time vary, and the counters do not identify which allocations explain the RSS differences.

The [service ledger](service-pairs.tsv) also includes the pilot and diagnostic. The Rust pilot recorded a **higher** cgroup peak with Gabow by 8,962,048 bytes, despite a lower operator charge and worker RSS. No pilot measurement contributes to the timed or confirmation tables.

## Latency at 1 GiB

All enabled cells completed eight of eight assignments. The serial rate divides eight correct requests by the sum of their elapsed seconds. For n = 8, empirical nearest-rank p50 is the fourth ordered value and p95 and p99 are both the maximum. A first request follows readiness and a repeat uses that same process. Passes and clocks stay separate.

### Embedded Rust

| Clock · pass · arm | p50 ms | p95 = p99 ms | Serial requests/s |
|---|---:|---:|---:|
| native · first · Lowlink | 2,209.3 | 2,281.6 | 0.4479 |
| native · first · Gabow | 2,185.6 | 2,272.3 | 0.4578 |
| native · repeat · Lowlink | 467.0 | 531.3 | 2.1140 |
| native · repeat · Gabow | 452.1 | 480.9 | 2.1919 |
| wall · first · Lowlink | 2,247.7 | 2,326.9 | 0.4398 |
| wall · first · Gabow | 2,223.7 | 2,310.1 | 0.4494 |
| wall · repeat · Lowlink | 467.9 | 532.4 | 2.1099 |
| wall · repeat · Gabow | 453.3 | 482.1 | 2.1863 |

Each ratio divides Gabow time by Lowlink time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.

| Clock · pass | GM | Sum | Faster | Tied | Slower | Slower blocks | Worst (block) |
|---|---:|---:|---:|---:|---:|---:|---:|
| native · first | 0.97813 | 0.97848 | 6 | 0 | 2 | 4, 8 | 1.03370 (4) |
| wall · first | 0.97847 | 0.97881 | 6 | 0 | 2 | 4, 8 | 1.03187 (4) |
| native · repeat | 0.96514 | 0.96444 | 5 | 0 | 3 | 3, 5, 6 | 1.03212 (6) |
| wall · repeat | 0.96577 | 0.96507 | 5 | 0 | 3 | 3, 5, 6 | 1.03283 (6) |

### Loopback HTTP

| Clock · pass · arm | p50 ms | p95 = p99 ms | Serial requests/s |
|---|---:|---:|---:|
| native · first · Lowlink | 2,241.5 | 2,311.4 | 0.4457 |
| native · first · Gabow | 2,231.1 | 2,398.1 | 0.4441 |
| native · repeat · Lowlink | 468.0 | 501.3 | 2.1220 |
| native · repeat · Gabow | 458.0 | 502.6 | 2.1342 |
| wall · first · Lowlink | 2,241.7 | 2,311.5 | 0.4457 |
| wall · first · Gabow | 2,231.4 | 2,398.3 | 0.4441 |
| wall · repeat · Lowlink | 468.2 | 501.5 | 2.1214 |
| wall · repeat · Gabow | 458.2 | 502.8 | 2.1334 |

Each ratio divides Gabow time by Lowlink time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.

| Clock · pass | GM | Sum | Faster | Tied | Slower | Slower blocks | Worst (block) |
|---|---:|---:|---:|---:|---:|---:|---:|
| native · first | 1.00355 | 1.00360 | 3 | 0 | 5 | 1, 4, 5, 6, 8 | 1.06687 (5) |
| wall · first | 1.00357 | 1.00362 | 3 | 0 | 5 | 1, 4, 5, 6, 8 | 1.06688 (5) |
| native · repeat | 0.99423 | 0.99428 | 5 | 0 | 3 | 2, 5, 6 | 1.11362 (5) |
| wall · repeat | 0.99431 | 0.99437 | 5 | 0 | 3 | 2, 5, 6 | 1.11387 (5) |

### Sensitivity to block and order

These descriptive checks were added during replay. The omission range drops each whole block once. The order split uses four blocks with Gabow earlier in the row and four with it later. The subsets also differ in sequence and predecessors. They cannot isolate a causal order effect.

| Interface · pass · clock | Omit one GM | Earlier GM | Later GM |
|---|---:|---:|---:|
| Embedded Rust · first · native | 0.97044–0.98355 | 0.96520 | 0.99123 |
| Embedded Rust · first · wall | 0.97107–0.98347 | 0.96567 | 0.99144 |
| Embedded Rust · repeat · native | 0.95593–0.98144 | 0.98089 | 0.94964 |
| Embedded Rust · repeat · wall | 0.95655–0.98210 | 0.98152 | 0.95026 |
| Loopback HTTP · first · native | 0.99482–1.01085 | 1.00115 | 1.00595 |
| Loopback HTTP · first · wall | 0.99483–1.01087 | 1.00117 | 1.00596 |
| Loopback HTTP · repeat · native | 0.97825–1.00741 | 0.95463 | 1.03547 |
| Loopback HTTP · repeat · wall | 0.97831–1.00748 | 0.95474 | 1.03552 |

Both HTTP passes change direction under at least one single-block omission. The worst native HTTP repeat cost 11.36% more than Lowlink in block 5. Both Rust geometric means remain below one after any single omission. Every stratum contains losses. See [all block ratios](pairs.tsv) and [negative pairs](losses.tsv).

### Time to memory limit

Both selector-off controls failed all eight trials per interface and pass. Native refusal durations are reported independently of correct-answer latency. [The full failure table](time-to-limit.tsv) includes the wall clock.

| Interface · pass · control | Failures | Min ms | p50 ms | Max ms |
|---|---:|---:|---:|---:|
| Embedded Rust · first · Lowlink off | 8 | 1,710.3 | 1,745.7 | 1,824.3 |
| Embedded Rust · first · Gabow off | 8 | 1,697.9 | 1,766.3 | 1,917.0 |
| Embedded Rust · repeat · Lowlink off | 8 | 1,427.9 | 1,461.2 | 1,540.8 |
| Embedded Rust · repeat · Gabow off | 8 | 1,376.1 | 1,496.7 | 1,571.7 |
| Loopback HTTP · first · Lowlink off | 8 | 1,708.5 | 1,764.6 | 2,050.0 |
| Loopback HTTP · first · Gabow off | 8 | 1,731.3 | 1,750.8 | 1,896.6 |
| Loopback HTTP · repeat · Lowlink off | 8 | 1,479.7 | 1,573.2 | 1,909.8 |
| Loopback HTTP · repeat · Gabow off | 8 | 1,481.0 | 1,500.3 | 1,714.8 |

The sample covers a single selected query on one graph and boot. These data support a charge reduction for this trace. They do not establish a population tail, a general speedup or a latency comparison to a successful ordinary plan.
