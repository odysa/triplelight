# Active-age pruning on a selected WDBench target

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

A direct match requires both a positive activation event and a correct API result. Each enabled target in the pilot, diagnostic and confirmation met that requirement. Timed requests had tracing disabled. The 1 GiB diagnostic and controls support timing attribution. Confirmation used the separate 1 MiB diagnostic and the same controls. No confirmation result influenced the timing gate.

| Enabled cell | 1 MiB unit | 1 GiB unit | Fresh launches | Direct matches | Confirmation units |
|---|---:|---:|---:|---:|---:|
| Embedded Rust · Paged | 1 | 30 | 12 | 12 | 1, 8, 10, 15, 17, 24, 26, 31, 33, 40, 42, 47 |
| Embedded Rust · Age minima | 2 | 32 | 12 | 12 | 2, 7, 9, 16, 18, 23, 25, 32, 34, 39, 41, 48 |
| Loopback HTTP · Paged | 8 | 27 | 12 | 12 | 4, 5, 11, 14, 20, 21, 27, 30, 36, 37, 43, 46 |
| Loopback HTTP · Age minima | 7 | 25 | 12 | 12 | 3, 6, 12, 13, 19, 22, 28, 29, 35, 38, 44, 45 |

## Where the bytes went

The traced searches used a common compressed column of 179,616 ranks. Each of the eight rows below represents one diagnostic per interface. Both interfaces reported the same charges. The pilot and confirmations reproduced the corresponding 1 MiB charges. Capacities are inferred from paid bytes. An interval lists every capacity consistent with the evidence.

| Allowance · strategy | Slot capacity | Paid slots | Fixed | Stack | Search | Component peak | Peak saved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 MiB · Paged | 70,081–70,144 | 512 | 56,860 | 25,224 | 82,084 | 491,508 | — |
| 1 MiB · Age minima | 70,081–70,144 | 512 | 56,860 | 25,224 | 82,084 | 491,508 | 0.00% |
| 2 MiB · Paged | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | — |
| 2 MiB · Age minima | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 0.00% |
| 4 MiB · Paged | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | — |
| 4 MiB · Age minima | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 0.00% |
| 1,024 MiB · Paged | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | — |
| 1,024 MiB · Age minima | 179,585–179,616 | 512 | 56,860 | 58,152 | 115,012 | 524,436 | 0.00% |

Search bytes combine fixed and stack charges. The ID column retained 409,424 bytes after a 410,448-byte construction peak. Materialization retained that column, one 22,816-byte bitmap hierarchy and 7,520 bytes of output, totaling 439,760 bytes. The peak is the largest of construction, retained IDs plus search, and materialization. Search determined every peak.

The 56,860-byte fixed charge includes two 22,816-byte hierarchies and 2,807 four-byte bucket pointers. Both designs paid for one 512-entry page. A higher allowance increased the capacity of the stack and the size of its metadata even though occupancy remained the same. None of the 34 pairs saved component bytes.

### Traversal counters

| Strategy | Traces | Count | Fill | Edge | Order | All seeks | Active peak | Depth | Bucket steps |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Paged | 34 | 0 | 570,131 | 717,598 | 235 | 1,287,964 | 75 | 27 | 4 |
| Age minima | 34 | 0 | 570,131 | 717,224 | 235 | 1,287,590 | 75 | 27 | 4 |

Age minima saved exactly **374 edge seeks** per traced pair, or **0.0521%** of Paged edge seeks and **0.0290%** of all its seeks. The other three seek counts matched. These are calls to ordered storage probes. No counter tallies the ranks skipped, physical disk reads or time spent inside a probe.

The maximum recorded bucket walk took four steps on either strategy. For P edge seeks over n candidates, Paged examines at most P chains. Age minima may inspect up to two boundary chains when advancing, with at most P advances followed by a seek and n final advances. A seek overshoot can require an additional single-chain lookup. The conservative bound is therefore 3P + 2n chains. Multiplying by four bounds linked entries examined by **2,870,392** for Paged and **10,043,616** for Age minima. These are upper bounds. They omit hierarchy maintenance and cannot establish an increase in actual comparisons.

For scale, if every edge seek cost the same and removing 374 seeks were the only change, even assigning all elapsed time to those seeks would save at most 0.0521%. This conditional calculation cannot predict latency. Skipped probes may differ in cost, the index adds other work, and timing services had tracing disabled.

## Process and cgroup peaks

Each timed worker supplied two requests and one process peak. The table uses one measurement per worker. The ordinary arms remain in the table even though they reached the query memory limit. Values are empirical nearest-rank medians and maxima across eight workers.

| 1 GiB cell | RSS p50 KiB | RSS max KiB | Cgroup p50 bytes | Cgroup max bytes |
|---|---:|---:|---:|---:|
| Loopback HTTP · Age minima | 1,817,556 | 1,817,792 | 3,192,188,928 | 3,193,024,512 |
| Loopback HTTP · Age off | 3,832,776 | 4,294,588 | 5,102,186,496 | 5,572,743,168 |
| Loopback HTTP · Paged | 1,817,644 | 1,817,948 | 3,192,475,648 | 3,193,253,888 |
| Loopback HTTP · Paged off | 3,832,700 | 4,178,204 | 5,099,925,504 | 5,451,464,704 |
| Embedded Rust · Age minima | 1,811,676 | 1,811,804 | 3,187,601,408 | 3,189,067,776 |
| Embedded Rust · Age off | 3,810,096 | 3,810,104 | 5,078,237,184 | 5,079,896,064 |
| Embedded Rust · Paged | 1,811,576 | 1,812,072 | 3,188,080,640 | 3,189,170,176 |
| Embedded Rust · Paged off | 3,809,984 | 3,810,368 | 5,077,811,200 | 5,081,260,032 |

The next table takes **Age minima minus Paged** in each matched block before aggregating. Paired medians can differ from a difference of arm medians. The signed changes include allocator, process and kernel effects beyond the operator charges.

| Cohort | Pairs | Lower RSS | RSS p50 Δ KiB | RSS max Δ KiB | Lower cgroup | Cgroup p50 Δ bytes | Cgroup max Δ bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| timed · Embedded Rust | 8 | 5 | -144 | +1,620 | 5 | -401,408 | +995,328 |
| timed · Loopback HTTP | 8 | 7 | -184 | +248 | 6 | -446,464 | +2,129,920 |
| confirm · Embedded Rust | 12 | 9 | -280 | +912 | 7 | -163,840 | +1,642,496 |
| confirm · Loopback HTTP | 12 | 5 | +8 | +828 | 4 | +77,824 | +1,683,456 |

In 40 of 40 timed and confirmation pairs, the two services recorded identical filesystem input counts, major page faults and source pages resident after use. The measurements span entire worker lifetimes. Minor faults and CPU time vary, and the counters do not identify which allocations explain the RSS differences.

### Service CPU time

This retrospective check uses signed per-worker CPU deltas in microseconds. Each worker includes startup and readiness, its entire response sequence and shutdown. A timed worker covers both passes. A confirmation worker includes trace collection. These measurements cannot assign CPU time to the new index.

| Cohort | Pairs | Higher user | Higher total | User p50 Δ | System p50 Δ | Total p50 Δ |
|---|---:|---:|---:|---:|---:|---:|
| timed · Embedded Rust | 8 | 5 | 5 | +32,844 | -10,613 | +22,231 |
| timed · Loopback HTTP | 8 | 6 | 5 | +33,754 | -22,582 | +7,671 |
| confirm · Embedded Rust | 12 | 11 | 10 | +35,954 | +10,460 | +57,152 |
| confirm · Loopback HTTP | 12 | 10 | 7 | +21,311 | -17,755 | +19,162 |

The [service ledger](service-pairs.tsv) includes the pilot and diagnostic. Both pilot RSS values increased with Age minima, while cgroup peaks moved in opposite directions across interfaces. No pilot observation contributes to the timing or confirmation results.

## Latency at 1 GiB

All enabled cells completed eight of eight assignments. The serial rate divides eight correct requests by the sum of their elapsed seconds. For n = 8, empirical nearest-rank p50 is the fourth ordered value and p95 and p99 are both the maximum. A first request follows readiness and a repeat uses that same process. Passes and clocks stay separate.

### Embedded Rust

| Clock · pass · arm | p50 ms | p95 = p99 ms | Serial requests/s |
|---|---:|---:|---:|
| native · first · Paged | 2,173.6 | 2,292.8 | 0.4557 |
| native · first · Age minima | 2,191.5 | 2,236.3 | 0.4562 |
| native · repeat · Paged | 449.8 | 465.3 | 2.2069 |
| native · repeat · Age minima | 458.6 | 500.5 | 2.1299 |
| wall · first · Paged | 2,211.3 | 2,336.8 | 0.4476 |
| wall · first · Age minima | 2,236.5 | 2,274.0 | 0.4478 |
| wall · repeat · Paged | 451.0 | 466.3 | 2.2015 |
| wall · repeat · Age minima | 459.8 | 501.5 | 2.1249 |

Each ratio divides Age minima time by Paged time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.

| Clock · pass | GM | Sum | Faster | Tied | Slower | Slower blocks | Worst (block) |
|---|---:|---:|---:|---:|---:|---:|---:|
| native · first | 0.99894 | 0.99890 | 5 | 0 | 3 | 1, 3, 8 | 1.03853 (3) |
| wall · first | 0.99952 | 0.99947 | 5 | 0 | 3 | 1, 3, 8 | 1.03923 (3) |
| native · repeat | 1.03563 | 1.03613 | 2 | 0 | 6 | 1, 2, 3, 4, 5, 6 | 1.11444 (1) |
| wall · repeat | 1.03556 | 1.03606 | 2 | 0 | 6 | 1, 2, 3, 4, 5, 6 | 1.11427 (1) |

### Loopback HTTP

| Clock · pass · arm | p50 ms | p95 = p99 ms | Serial requests/s |
|---|---:|---:|---:|
| native · first · Paged | 2,240.0 | 2,317.7 | 0.4450 |
| native · first · Age minima | 2,245.0 | 2,467.3 | 0.4353 |
| native · repeat · Paged | 462.5 | 508.9 | 2.1395 |
| native · repeat · Age minima | 458.8 | 499.0 | 2.1237 |
| wall · first · Paged | 2,240.1 | 2,317.9 | 0.4450 |
| wall · first · Age minima | 2,245.1 | 2,467.4 | 0.4352 |
| wall · repeat · Paged | 462.7 | 509.0 | 2.1388 |
| wall · repeat · Age minima | 459.0 | 499.1 | 2.1230 |

Each ratio divides Age minima time by Paged time in the same block, interface and pass. Values above one are slower. GM is the geometric mean of time ratios. Sum divides total elapsed times.

| Clock · pass | GM | Sum | Faster | Tied | Slower | Slower blocks | Worst (block) |
|---|---:|---:|---:|---:|---:|---:|---:|
| native · first | 1.02185 | 1.02246 | 2 | 0 | 6 | 1, 2, 3, 4, 6, 7 | 1.10148 (6) |
| wall · first | 1.02183 | 1.02244 | 2 | 0 | 6 | 1, 2, 3, 4, 6, 7 | 1.10147 (6) |
| native · repeat | 1.00752 | 1.00740 | 2 | 0 | 6 | 1, 2, 3, 4, 6, 8 | 1.06694 (8) |
| wall · repeat | 1.00753 | 1.00741 | 2 | 0 | 6 | 1, 2, 3, 4, 6, 8 | 1.06680 (8) |

### Sensitivity to block and order

These descriptive checks were added during replay. The first range drops one block at a time. The second drops a row and its reverse together, omitting blocks 1 and 2, 3 and 4, 5 and 6, or 7 and 8. This retains three blocks of each relative arm order, with fewer observations. The order split uses four blocks with Age minima earlier in the row and four with it later. The subsets also differ in sequence and predecessors. They cannot isolate a causal order effect.

| Interface · pass · clock | Omit one GM | Omit mirrors GM | Earlier GM | Later GM |
|---|---:|---:|---:|---:|
| Embedded Rust · first · native | 0.99341–1.00235 | 0.99405–1.00406 | 1.00538 | 0.99253 |
| Embedded Rust · first · wall | 0.99398–1.00335 | 0.99471–1.00488 | 1.00703 | 0.99207 |
| Embedded Rust · repeat · native | 1.02483–1.04306 | 1.02122–1.05139 | 1.03393 | 1.03733 |
| Embedded Rust · repeat · wall | 1.02478–1.04297 | 1.02116–1.05127 | 1.03387 | 1.03725 |
| Loopback HTTP · first · native | 1.01095–1.03166 | 1.01008–1.03201 | 1.05005 | 0.99440 |
| Loopback HTTP · first · wall | 1.01093–1.03164 | 1.01006–1.03199 | 1.05004 | 0.99438 |
| Loopback HTTP · repeat · native | 0.99931–1.02494 | 1.00074–1.02223 | 1.01973 | 0.99546 |
| Loopback HTTP · repeat · wall | 0.99934–1.02493 | 1.00079–1.02223 | 1.01970 | 0.99551 |

Rust first and HTTP repeat change direction under single-block omission. Rust repeat and HTTP first stay slower under every such omission. When dropping a row and its reverse, only Rust first changes direction. The worst native Rust repeat took 11.44% longer in block 1. On HTTP repeat, block 5 favored Age minima by 10.64%, but six other blocks favored Paged. See [all block ratios](pairs.tsv) and [negative pairs](losses.tsv).

### Time to memory limit

Both selector-off controls failed all eight trials per interface and pass. Native refusal durations are reported independently of correct-answer latency. [The full failure table](time-to-limit.tsv) includes the wall clock.

| Interface · pass · control | Failures | Min ms | p50 ms | Max ms |
|---|---:|---:|---:|---:|
| Embedded Rust · first · Paged off | 8 | 1,687.6 | 1,740.0 | 1,820.1 |
| Embedded Rust · first · Age off | 8 | 1,716.4 | 1,749.2 | 1,790.6 |
| Embedded Rust · repeat · Paged off | 8 | 1,434.8 | 1,445.2 | 1,515.9 |
| Embedded Rust · repeat · Age off | 8 | 1,404.9 | 1,453.0 | 1,520.8 |
| Loopback HTTP · first · Paged off | 8 | 1,729.5 | 1,753.4 | 1,817.3 |
| Loopback HTTP · first · Age off | 8 | 1,751.9 | 1,814.4 | 1,956.5 |
| Loopback HTTP · repeat · Paged off | 8 | 1,474.9 | 1,487.6 | 1,694.0 |
| Loopback HTTP · repeat · Age off | 8 | 1,489.6 | 1,533.7 | 1,712.6 |

The sample covers a single selected query on one graph and boot. The revised search reduced probe calls slightly without lowering the measured component peak. They do not establish a population tail, a general speedup or a latency comparison to a successful ordinary plan.
