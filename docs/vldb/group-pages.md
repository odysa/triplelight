# Stopping ordered group scans at complete centers

The [unbounded group measurements](group-overlap.md) showed that output work can dominate a compressed join. Here we change the workload explicitly. How much of an ordered page can the executor prove complete before it reads every group?

## Execution and correctness boundary

```text
Baseline    compressed degrees -> all groups -> order -> slice

Experiment  prove IRI domain and key order -> complete K centers
                                               |
            emit page <- sort retained IRIs <- probe missing prefixes
```

This opt-in prototype accepts a single ascending grouping key, COUNT(*), a positive LIMIT and K = OFFSET + LIMIT at most 256. A mandatory subject pattern supplies an IRI-only proof using PSO or POS bounds. It needs a dictionary ordered by serialized IRIs and a plan that delivers all contributions to a center consecutively. The scan closes a group before stopping. Fixed-center corrections preserve the original side of a linked join. The ordinary path handles unsupported domains, including 638-rev. The operator buffers the page until validation succeeds.

Suppose w is the largest raw IRI among the first K complete groups. Any later v smaller than w must be a proper prefix of w. Otherwise the first differing byte would have placed v earlier in serialized order as well. For such a prefix the closing angle bracket can put v later only when the next byte of w is smaller than that bracket. Probe those prefixes at UTF-8 boundaries and recompute only centers with IDs beyond the scan boundary. Sorting the repaired candidates and slicing gives the requested page. This argument depends on the stated serialization and domain guarantees. The existing IRI sorter already uses the prefix criterion. The change here is to replace the second scan with point evaluation of grouped counts.

* **1647 prefix** reserves space for K groups plus up to 64 repairs, with a 1,024-byte IRI limit. Unsupported cases can decline before delivery.
* **1648 bounded** keeps K rows and charges actual IRI bytes. Probe prefixes of w shortest first. If a new prefix p beats the retained maximum v, then p < v ≤ w. Every string in that interval starts with p, so truncating v reuses its storage. The experiment includes nested Unicode prefix tests.
* **1649 demand** limits speculative reverse collection to the smaller of the existing memory cap and max(1,024, 128 K) keys. Overflow discards the attempt before delivery and restarts from the ordered side. This heuristic was tuned after observing query 253. It gives no latency bound.

## Measurements

Local Apple M1 Max, eight Rayon threads, Wikidata with 1,253,567,798 triples, 128 MiB graph allowance. One resident embedded process per mode, one request at a time, rotated order, no forced cache flush. Base timing ends when the query returns, before JSON serialization. Decode timing includes ID hashing and dictionary consumption. Query accounting includes the 16 KiB harness reservation. The process also holds shared storage and other memory.

| Same-build comparison | Query budget | Completions before → after | Successful requests/s before → after |
|---|---:|---:|---:|
| 1647 off → prefix, first page | 1 MiB | 5 → 29 of 29 | 1.130 → 61.737 |
| 1648 prefix → bounded, first page | 64 KiB | 5 → 29 of 29 | 2.074 → 82.803 |
| 1648 prefix → bounded, first page | 1 MiB | 29 → 29 of 29 | 56.792 → 53.060 |
| 1648 prefix → bounded, skip 125 take 100 | 128 KiB | 5 → 29 of 29 | 1.775 → 12.867 |
| 1649 bounded → demand, first page, five rounds | 1 MiB | 145 → 145 of 145 | 56.815 → 228.438 |
| 1649 bounded → demand, first page, five rounds | 64 KiB | 145 → 145 of 145 | 194.170 → 230.905 |

Throughput divides successes by total elapsed request time including failures. The 1647 baseline had 23 memory refusals and one timeout. Peak query charges fell from 1,048,576 to 496,408 bytes while process RSS rose from 228.38 to 233.55 MiB. In 1649 at 1 MiB the recorded peak fell from 385,944 to 37,458 bytes. Query 253 accounted for 98.63% of saved time. Excluding it leaves 254.886 → 267.656 requests/s. At 64 KiB the single pass regressed from 204.517 to 168.436. Excluding 253 and the first round of the repeated panel also shows a loss, 290.014 → 283.243. These post hoc exclusions test sensitivity. They do not establish general speedups.

The first decoder wrote callbacks in completion order, misordering 167 and 168. Restoring input positions fixed the consumer. The corrected four pages (offset, limit) of (0, 10), (10, 10), (125, 100) and (255, 1) matched independently sorted HDT results for every query on each build. Each page had 28 streamed answers and one ordinary fallback. The [evidence and checker](../../bench/results/embedded-star-pages-01/) cover derived pages only. Full unbounded queries, the original corpus, HTTP and cold-cache behavior require separate evaluation.
