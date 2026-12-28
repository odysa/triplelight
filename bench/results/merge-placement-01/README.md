# Does skipping more PSO blocks improve a merge join?

On these six synthetic graphs, requesting the fence filter reduced API time in **all 96 admitted block comparisons** against the same build with filtering off. Skipping another 50 logical blocks did not consistently increase that benefit. With uniform degrees on the first Rust ID pass, the relative time rose in all three mirrored pairs. The filter remains experimental.

## What varied

Each graph has 227,328 triples. Each of four phases drives a merge with 8,192 sorted subjects into a 153,600-row predicate–subject–object (PSO) range. Every requested subject has five matches. We changed only the placement and degrees of irrelevant rows. Each group of 40 filler subjects has 200 rows, either five each or 161 on one subject and one on each of the others. All six snapshots have the same dictionary digest. All 24 graph and phase combinations have the same 40,960-row answer size and exactly four distinct answer bags.

The three arms are historical stock **M** at commit ff111150f650718953599a82632e45ea6893259e, the candidate with its switch unset **O**, and that same candidate with TL_MERGE_SIP=fence **F**. F/O measures the request including its admission cost. F/M includes the build change. O/M is the build and default-path control. The historical executable commitments match both build receipts for the earlier merge-sip-01 experiment. This is a separate acquisition with different graphs and no reused timings.

| Placement | Span | Selected | Skipped | Preflight |
|---|---:|---:|---:|---|
| Alternate | 601 | 601 | 0 | Declined |
| Partial | 601 | 253 | 348 | Accepted |
| Cluster | 601 | 203 | 398 | Accepted |

These are predictions from the sorted keys and projected directory. An equal fence can extend into the next block. The final greater fence belongs to the next predicate. Separate EXPLAIN runs agreed on both admissions with 160 equal fences each. A decline reports zero accepted-work counters. The table shows its modeled selection. These observations cannot identify physical I/O, cache hits or per-call activation during timing.

## Primary placement comparison

Each entry is cluster F/O divided by partial F/O. A value below one favors clustering. We sum the four matched calls per arm within each block, divide durations and geometrically average across three pairs of reversed blocks. Brackets give the range after dropping each whole mirror pair in turn.

| Degree | Rust ID first | Rust ID repeat | HTTP first | HTTP repeat |
|---|---:|---:|---:|---:|
| Uniform | 1.013 [1.008, 1.018] | 0.910 [0.904, 0.915] | 0.974 [0.926, 1.014] | 1.011 [0.964, 1.051] |
| Skew | 0.892 [0.868, 0.928] | 0.927 [0.879, 0.956] | 0.998 [0.989, 1.010] | 0.980 [0.967, 0.987] |

Six of eight estimates favored clustering. Four stayed favorable under every omission. With skew, repeat ID time favored clustering while the enclosing wall clock gave 1.019. The session comparison also gave 1.019. All 20 comparisons, including the twelve other clock and scope combinations, appear in [placement.tsv](placement.tsv).

* Across the admitted placements, F/O ranged from 0.558 to 0.639 on Rust IDs and from 0.865 to 0.898 on HTTP. F lost 1 of 192 individual ID comparisons and 22 of 192 HTTP comparisons. F/M ratios ranged from 0.554 to 0.652 on IDs and 0.849 to 0.896 on HTTP. F beat M in all 96 block comparisons but lost 18 of 384 calls. Among those same layouts O/M changed direction in 11 of 16 cells when split by which arm ran first.
* On alternate, F/O lost 32 of 48 blocks and 124 of 192 calls. Repeat ID time with uniform degrees rose 8.30% against O and 4.16% against M. This measures the requested fallback alongside unrelated variation. There was no forced-accept arm.
* [pairs.tsv](pairs.tsv) gives all 72 API contrasts. The ratio column uses mirrored geometric means. Pooled and order splits use ratios of sums. Worst call compares matched requests. Max ratio compares separate maxima. The original merger reports reciprocal speedups in its latency and lifetime sections.
* [calls.tsv](calls.tsv) gives each arm's 24-request totals, nearest-rank p50, p95 and p99, and active throughput. At this size p99 is the maximum. [workers.tsv](workers.tsv) gives six-worker totals, median and maximum peak RSS, and whole-session throughput. Neither rate measures concurrency.

## Conditions and limits

One machine ran 216 fresh workers with one Rayon thread each, six blocks, all six arm orders per layout and API, and no core isolation. Each worker ran four phases twice in the same order. The first HTTP pass followed a startup count. Both passes shared operating-system caches with setup and prior workers. No eviction or cold-cache guarantee applies. Three ID workers and one HTTP worker recorded major page faults. All were retained.

The Rust ID clock stops before typed export. HTTP includes the loopback request through the last response byte. Wall time encloses each call. Session time includes startup, both passes, saving, hashing and shutdown. These clocks overlap. Partial and cluster use reversed arm orders in a block, which can amplify time-varying pressure. Mirroring cancels a common linear position effect on log times. Omission ranges are descriptive, with no independence or confidence guarantee. Two admitted skip levels cannot identify a general cost threshold or justify a default change.

## Check the evidence

Run `PYTHON=python3.12 bash check.sh` here. The offline check verifies the manifest, redacted ledgers and summary tables, rejects corrupted controls, regenerates all six graph digests and checks 24 direct joins. See [reproduction](REPRODUCE.md) for the full report and a separate acquisition.

All 144 qualification and 1,728 timed answer commitments matched both the regenerated typed bags and the exact expected serialized body for their phase. All 72 preflight explanations passed. The recorded acquisition also required 24 Apache Jena ARQ 4.3.2 references. The replay checks recorded commitments. It cannot attest execution, recover a withheld original response, or prove which bytes the engine produced. An independent rerun must keep its own answers and failures.
