# Sparse stack membership buys capacity on some cycle searches

For `?x (:p|:q)+ ?x`, each answer is a vertex with a positive return walk. The direct search reserves a state word for every candidate. The sparse search indexes just the unresolved vertices by rank bucket and keeps compact bitmaps for the full domain.

**At 1 MiB, sparse membership answered four of five challenges on each API. Direct membership with compressed IDs answered two.** The sparse search failed when the traversal needed a 65,536th live slot. On the ordinary timed panels it won four of eight aggregate comparisons against direct membership and lost 52 of 88 query, API and pass comparisons. These results favor keeping it experimental.

## The boundary is simultaneous occupancy

K uses the sparse inverse. T keeps direct membership over the same compressed IDs. Both HTTP and embedded Rust produced the following [diagnostic results](challenge.tsv). Every successful response matched the independent reference. The challenge registration contains no timing estimates.

| Synthetic case | Candidates | Required active | Required depth | K slots reserved | K peak bytes | T result | K result |
|---|---:|---:|---:|---:|---:|---|---|
| cap65535 | 65,536 | 65,535 | 65,535 | 65,535 | 956,674 | Refused | Match |
| cap65536 | 65,536 | 65,536 | 65,536 | 65,535 | 956,674 | Refused | Refused |
| wide64 | 179,616 | 64 | 64 | 65,361 | 1,048,220 | Match | Match |
| wide40960 | 179,616 | 40,960 | 40,960 | 65,361 | 1,048,220 | Refused | Match |
| star64 | 64 | 64 | 2 | 64 | 2,096 | Match | Match |

Redirecting one edge between the cap cases changed the last push while preserving the candidate set and answer. In `cap65536` K exhausted its slots, discarded its private work and the API returned a memory error. It staged zero rows. In `star64` all 63 leaves stayed unresolved until the root closed. Two live DFS frames coexisted with 64 unresolved vertices and a 64-comparison bucket walk.

**Reservation can dominate actual use.** On `wide64` T charged 824,480 component bytes. K reserved 65,361 slots and used just 64. Across the 22 ordinary graph and query pairs, K reduced search arrays on 20 yet lowered the [component peak](tradeoffs.tsv) on just two. Staged output determined many peaks. These numbers measure operator charges, separate from process RSS.

## Exploratory timings

S is stock, U the patched binary with no selector, I indexed raw IDs and V direct compressed membership with predicate surveys. Each entry is a geometric mean of 12 matched ratios of summed native times on 11 ordinary queries. Above one favors the second arm. **T/K** was primary.

| Graph | API | Pass | T/K | I/K | V/K | S/U | S/K | K wins vs T |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Small | HTTP | First | 1.0116 | 1.1321 | 1.1298 | 1.0490 | 1.3993 | 4/12 |
| Small | HTTP | Repeat | 0.9694 | 1.0304 | 1.0719 | 0.9746 | 1.3575 | 6/12 |
| Small | Rust IDs | First | 1.0255 | 0.9654 | 1.0636 | 1.0518 | 3.7757 | 6/12 |
| Small | Rust IDs | Repeat | 0.9690 | 0.9047 | 1.0194 | 0.9313 | 5.0061 | 5/12 |
| Expanded | HTTP | First | 0.9838 | 0.9936 | 0.9775 | 1.0085 | 2.5333 | 6/12 |
| Expanded | HTTP | Repeat | 0.9807 | 0.9366 | 0.9801 | 1.0004 | 2.6965 | 6/12 |
| Expanded | Rust IDs | First | 1.0030 | 0.8613 | 1.0317 | 0.9901 | 6.9220 | 6/12 |
| Expanded | Rust IDs | Repeat | 1.0073 | 0.8298 | 1.0905 | 0.9905 | 8.2489 | 6/12 |

K never won a majority of the 12 blocks against T. Its worst T/K was 0.7474 for expanded Rust repeats on the no-candidates control. On that panel K handled 8,363 serial queries/s at p99 512 µs. I handled 10,046 at p99 404 µs. Comparing K with stock alone would miss this loss.

The [main study](evidence/matrix01/report.json) ran 8,760 calls with 8,688 matches and 72 memory refusals. The [separate stress study](evidence/matrix02/report.json) ran 60 with 22 matches and 38 refusals. No mismatches, timeouts or blocked calls occurred. All 110 refusals count as unanswered. An initial offline replay of each archive failed because the checker lacked a required argument. Both corrected replay modes reproduced the original answer reports.

[Methods and limitations](REPLAY.md) explain the replay incident, memory arithmetic, tracing and active background load. [All timing contrasts](contrasts.tsv), [losses](regressions.tsv), [decisions](decisions.tsv) and [pressure outcomes](pressure.tsv) are included. OS page caches were uncontrolled. These synthetic measurements establish no cold-cache or real-graph speedup.

Compare the root manifest with a trusted copy, then use CPython 3.12 or 3.14 and its standard library.

```sh
sh verify.sh python3.12
```
