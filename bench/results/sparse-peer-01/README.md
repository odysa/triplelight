# Sparse COUNT pilot

This evidence covers one 53,375-triple synthetic graph and 15 distinct sparse-intersection SELECT COUNT queries. Each response contains a single integer. Two queries return zero. The comparison covers TripleLight and Oxigraph through their Python bindings and through separate native HTTP servers. The installed Python packages reported TripleLight 0.1.0 and PyOxigraph 0.5.14. The Oxigraph server reported 0.5.14. These results apply to the specific builds exercised.

## Reading the result

The registered statistic compares each query with its counterpart at the same position in the same block and sweep. Divide Oxigraph duration by TripleLight duration, take the geometric mean over the 15 ratios in a block, then the median over four blocks. With four values the median averages the middle two. A ratio above one favors TripleLight.

| Interface | First sweep | Repeat | TripleLight lower on first | TripleLight lower on repeat |
|---|---|---|---|---|
| Embedded Python | 46.019 | 92.655 | 60 of 60 | 60 of 60 |
| HTTP | 8.096 | 12.372 | 58 of 60 | 60 of 60 |

All eight block geometric ratios per interface favor TripleLight. The two positions where Oxigraph had lower duration both occurred in the first HTTP sweep with Oxigraph starting first. See [the derived tables](results.md) for the exact exceptions, distributions, ratios of sums, block orders and service rates. In the HTTP pilot, TripleLight's summed service time fell from 143.191 ms to 80.929 ms across sweeps. Oxigraph's rose from 848.594 ms to 874.455 ms. These are descriptive comparisons on this fixture. They do not establish an effect of caching, a general system ranking or a result for a Rust API.

## What each clock includes

Each start created fresh persistent storage, closed it, then reopened it in a separate process. TripleLight waited for optimizer statistics. Oxigraph optimized the loaded store before reopening. After startup, a graph COUNT gate preceded the first 15 calls and an immediate repeat of the same 15 calls. Both sweeps share process state. There was no cache reset. The first sweep follows the gate, so it cannot establish cold-cache performance.

* **Embedded Python** measures the synchronous binding call through materialization of the complete UTF-8 SPARQL JSON byte sequence. TripleLight includes string encoding. PyOxigraph includes result serialization.
* **HTTP** measures a synchronous loopback POST from request dispatch through full response consumption and connection close. Each call opens a fresh connection. Form encoding precedes the clock. Native server startup and listener checks precede the gate.
* **Both** exclude loading, opening, readiness, the graph gate, grading, log writes, between-call gaps and process teardown from the query distributions. The two interfaces have different boundaries. Analyze them separately.

Each arm and sweep has 60 service times from four starts. Empirical p50, p95 and p99 use the smallest ranked value whose cumulative share reaches the requested percentile. This gives ranks 30, 57 and 60, so p99 is the observed maximum. The service-derived rate divides 60 by the sum of those 60 durations in seconds. It excludes gaps and setup. Concurrent throughput and end-to-end session throughput were not measured.

## Assignments and failed launch

Within each interface, blocks 0 through 3 started TripleLight, Oxigraph, Oxigraph and TripleLight first, respectively. Both arms used forward query order in blocks 0 and 1, then reverse order in blocks 2 and 3. Each combination of starting arm and query direction occurs only once. Direction coincides with progression in time. Requests and repeats are correlated, so the 60 observations per cell are descriptive. The percentiles, service rates and sensitivity tables are secondary descriptions.

HTTP attempt 1 stopped at the listener ownership check before the gate. The trace records the failure. The reported diagnosis was an additional descriptor field in the listener utility output. The original utility output was not retained. The revised check verifies the process, a numeric descriptor and the expected listener. The registration change was confined to this check. HTTP attempt 2 reran the entire schedule. The first attempt remains visible with one failed start, seven blocked starts, eight ungraded gates and 240 ungraded query slots. Its missing times are never assigned a value.

All 480 measured SELECT responses across the two complete attempts matched Jena ARQ 5.4.0 exactly. All 16 completed graph gates matched the reference graph count. Across **all three attempts** the assignment ledger has 720 query slots and 24 gates. Only complete attempts contribute to timing summaries. Each create and measure cycle had a 120-second cap. HTTP used a 12-second socket timeout and Oxigraph also had a 10-second server timeout.

## Graph-free replay

Run these commands from the directory containing the evidence with Python 3.12 and its standard library.

```sh
python3 -IBS replay.py
python3 -IBS test_replay.py
```

The first command checks the evidence digest and prints the tables in `results.md`. The second recomputes the ratios independently, checks that the report is identical and tests invalid records. `SHA256SUMS` covers the published files.

In `evidence.json`, `count_reference` holds the oracle's aggregate counts in forward order. Each of the three attempts contains eight assigned starts. `exits` records the create and measure worker exit codes. A blocked start has no exit codes. The gate and both 15-position arrays retain every slot in execution order. Each observed cell is a pair of elapsed nanoseconds and the aggregate result count. A null cell means no graded response. The reference array is reversed when the start specifies reverse order. All non-null cells must have positive durations and exact counts.

Before projection, an independent audit checked the registration and receipt digests, source and reference file hashes, Jena logs, worker exits, clock nesting, call order, response hashes and canonical typed integer bindings. It reproduced the stored summaries. This public replay verifies the reduced counts and timing arithmetic. It cannot independently recheck raw wire types, original request identity or engine execution. The graph, query texts, raw responses, process logs and machine details are excluded.
