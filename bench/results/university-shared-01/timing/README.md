# Timings for the synthetic university graph

**Both the primary and incremental comparisons remain on hold.** The shared index used 51.95% of the batch time of independent pages. It missed 15 of the registered requirements against pages. Warm seek totals favored shared support in all six orders. Short scan totals favored pages in all six. Against separate groups, shared support won eight of eight batch comparisons but its 3.36% median paired reduction fell short of the required 5%.

All four indexes contain the full [synthetic graph](../README.md) of 9,720,000 distinct triples. The standalone Rust reader operated on integer ranks. The scope excludes ingestion, dictionary lookup, network transport, SPARQL execution, updates and inference. The designers used known structure on this graph to choose the requests. Generalization to other graphs remains untested.

## Matched results

| Layout | Index bytes/triple | Combined bytes/triple | Batch ms | Calls/s | Paired time ratio | Failed checks |
|---|---:|---:|---:|---:|---:|---:|
| Shared support | 0.11943 | 1.61999 | 131.225 | 138,449 | — | — |
| Standalone per predicate | 0.38089 | 1.88145 | 674.316 | 26,943 | 0.1947 | 0 |
| Independent pages | 1.16963 | 2.67020 | 252.571 | 71,932 | 0.5195 | 15 |
| Separate groups | 0.12162 | 1.62219 | 136.117 | 133,477 | 0.9664 | 1 |

Each batch measures four complete sweeps totaling 18,168 calls. Times and rates are separate medians over eight blocks. For each block, divide shared time by control time. The table gives the median of those eight ratios. Combined storage includes the same 14,585,454 dictionary bytes and 48-byte lift on every layout. The reader accessed neither common component. The standalone policy selects compact representations per predicate. It has no latency objective.

| Layout | Checked open ms | Warm p50 / p95 / p99 ns | Retained index bytes | Post-release RSS bytes | Open-process peak bytes | Query-process peak bytes |
|---|---:|---:|---:|---:|---:|---:|
| Shared | 53.002 | 2812.5 / 22062.5 / 119250 | 1,654,266 | 6,062,080 | 6,062,080 | 9,256,960 |
| Standalone | 68.836 | 6583.5 / 44333 / 412312.5 | 5,266,547 | 12,984,320 | 12,984,320 | 16,326,656 |
| Pages | 520.027 | 9313 / 26729.5 / 173416.5 | 11,402,425 | 54,329,344 | 54,329,344 | 58,015,744 |
| Grouped | 52.927 | 3146 / 21895.5 / 118521 | 1,695,967 | 6,217,728 | 6,217,728 | 9,314,304 |

For each layout the table reports medians across eight blocks. Warm percentiles use nearest ranks on 13,626 calls per block. Checked open sums file read, validated parsing and release of the input bytes within each query process. A separate process measured memory without loading requests. It paused before reading, with input bytes present, with input and checked store together, and after releasing the input. The parent sampled resident set size (RSS) at each pause and obtained process peaks on exit. Allocators can keep pages resident after the input is dropped. The query-process peak also includes requests, expected answers and result buffers. Construction ran separately. No builder peak is attributable to an individual layout here.

## Which requests missed the limits

The table lists all 15 failures against pages. The observations column counts warm calls **per layout per block**. Ratios compare either the sum of those calls or their nearest-rank p99. Dashes indicate that the corresponding check had no failure or was outside the protocol.

| Warm subset | Observations | Sum ratio | p99 ratio |
|---|---:|---:|---:|
| Empty prefix, operation | 18 | 1.7752 | 1.9262 |
| Empty prefix, family | 18 | 1.7752 | — |
| Empty prefix, positive answers | 18 | 1.7752 | — |
| Empty prefix, SPO | 3 | 2.4180 | 2.2794 |
| Empty prefix, SOP | 3 | 2.1268 | 2.1040 |
| One-field prefix, PSO | 300 | 2.0756 | 1.9626 |
| Scan, PSO | 300 | 1.6768 | — |
| Scan, role 5 anchors | 108 | 1.8181 | — |
| Scan, role 5 perturbations | 108 | 1.5380 | — |
| Advisor then type, full range | 96 | 1.8552 | — |
| Type then advisor, full range | 96 | 1.8538 | — |

The failures overlap. The three empty-prefix sums cover exactly the same IDs. After collapsing identical sets with the same statistic, 13 distinct failed tests involve 330 request IDs. Each empty-prefix order has only one distinct probe repeated three times per warm block. Its p99 is the maximum. Role labels describe the starting probe. A scan can continue into other roles.

**Within each failing intersection family, posting-seek counts were identical across layouts.** Each family has 32 full-range requests, each returning 50 subjects. All four layouts used the fallback path for these requests. Every advisor-first probe made 151 lower-bound calls and every type-first probe made 203. These [preflight counts](intersections.csv) distinguish the two filter orders. They leave per-call costs and cache effects unresolved.

**Pairing changes a verdict.** The PSO one-field prefix p99 measurements in nanoseconds were as follows.

| Layout | Block 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Shared | 1042 | 1042 | 2667 | 1083 | 1042 | 1125 | 1041 | 2625 |
| Pages | 416 | 416 | 875 | 833 | 1125 | 792 | 958 | 292 |

Dividing the two medians gives 1.3077. The registered median of the eight paired ratios is 1.9626, above 1.50. Omitting one block at a time gives 1.4205 to 2.5048. This result is sensitive to the sample. The grouped batch ratio stays above 0.95 under every such omission (0.9595 to 0.9733). The [full results](results.json) retain all 16 failed checks and their integer observations.

## Procedure and limits

The four [layouts](../METHOD.md) used one optimized reader executable with identical checks on a single Apple Silicon boot. The reader used rustc 1.100.0 and static zstd 1.5.7. Each block ran four fresh query processes and four memory processes sequentially. With A shared, B standalone, C pages and D grouped, each mode followed ABDC, BCAD, CDBA, DACB, CDBA, ABDC, DACB, BCAD across blocks. Query mode ran first on even blocks. This balances every position and within-block predecessor in each mode. All 64 processes finished with no timeout or retry. File validation touched the inputs beforehand. The first sweep includes progressive warming. The trial did not control operating-system cache, CPU affinity or thermal state.

Each sweep has 4,542 fixed requests. In each of six triple orders, 100 targets each receive a seek, a scan and three prefix counts. One empty-prefix count per order brings this to 3,006 requests. Direct access adds 192 ordinal and 192 lower-bound requests. Intersections add 1,152 requests across 32 anchors, 12 filter families and three intervals (full, singleton and neighborhood).

Pass 0 measured individual first-sweep calls, passes 1–3 individual warm calls, and passes 4–7 complete sweeps. In block b and pass p the first request ID is (829b + 577p) modulo 4,542. Traverse the sequence circularly, increasing when b+p is even and decreasing otherwise. Individual measurements include harness and timer overhead. Whole sweeps include iteration and result writes. Both use a monotonic clock. The reader kept work counters enabled and used compiler barriers around each call. It reset result buffers and checked answers outside the query clocks. All 225 zero readings remain in the 581,376 individual observations. The other 581,376 answers came from whole-sweep timing. The two clocks have separate denominators.

The original reference used the graph generator to reconstruct integer columns and checked the ordered projections. Independent bisection, ordered merge and posting intersection produced the expected answers. The reader compared every result after each sweep. All **1,162,752** scored results matched. The 18,168 preflight checks are separate. Repeated probes and blocks are dependent. The replay below recomputes the analysis. It also checks the answers against the 6,130 distinct triples revealed in the panel. For example, an omitted known row in a scan causes an error. This consistency check cannot detect every error involving unseen rows. The replay does not rerun the native reader or attest to the original machine.

The primary decision requires passing both standalone and pages. The incremental decision separately compares shared with grouped. Each control has 258 requirements and one descriptive warm total. All eight pairs must be available. The replay compares exact fractions before rounding the displayed ratios. A zero aggregate leaves a required ratio unresolved and puts that comparison on hold. Missing observations invalidate the analysis.

* Batch time requires a median paired ratio at most 0.95 and six or more strict wins.
* Open time, first and warm global p99, post-release RSS and both process peaks each require at most 1.10.
* Warm sums by operation, order within operation, family within operation and answer presence where defined each require at most 1.50. The same limit applies to warm p99 by operation and by order within operation.

**Sensitivity analysis.** These exploratory calculations leave the decisions unchanged. They vary the subset limit, remove one operation from the warm clock and compare request weighting. Ignoring unused prefix fields leaves 4,252 distinct ordered calls. Also treating reordered intersection filters as equivalent leaves 4,156. Equal weights use the average over repeated slots within each identity. Against pages the warm time ratio goes from 0.5250 to 0.5244 and 0.4723, respectively. Omitting intersections moves the shared-to-grouped warm ratio from 0.9617 to 1.0003. These diagnostics cannot reconstruct a differently scheduled batch.

## Rebuilding the reader

The [native replay](NATIVE.md) goes further. It rebuilds the integer graph and
checks the expected answers to all 4,542 requests independently. It then runs
the Rust reader on all four rebuilt layouts and checks their intersection
counters. That verification passed for the published inputs. Collecting new
timings takes an explicit option and creates a separate result.

## Reproduce the analysis

Verify the [release manifest](../README.md) before running the checks. Use Python 3.10 or newer from this directory. The scripts use the standard library and the parent directory’s `lineage.json` and `ledger.json`. Each table command writes CSV to standard output. The three tables have 777 comparisons, 12,928 distributions and 4,542 request rows. Each request row combines 24 warm observations per layout.

```sh
python3 -IB replay.py
python3 -IB test_timing.py
python3 -IB replay.py --table comparisons
python3 -IB replay.py --table tails
python3 -IB replay.py --table requests
```

* [requests.csv](requests.csv) gives each request and its complete expected integer answer. Seek, scan and prefix probes carry a three-field target in the stated order. A prefix consumes its first zero to three fields. Scans emit up to 17 triples. Empty answers denote no rows. The largest unsigned 64-bit integer is an upper sentinel. Local access takes a zero-based role ordinal followed by a position or a pair key. Intersection takes a half-open subject interval followed by role and object pairs. It counts distinct matching subjects.
* [shared.csv](shared.csv), [standalone.csv](standalone.csv), [pages.csv](pages.csv) and [grouped.csv](grouped.csv) contain all individual durations by ID, block and pass, in integer nanoseconds. [processes.csv](processes.csv) contains paired process observations, opening components and all four sweep clocks. Time fields use nanoseconds and size fields use bytes. Process wall includes setup and verification. Memory-process wall also includes pauses.
* [preflight.csv](preflight.csv) records checks and untimed intersection counters. The same-body and fallback columns identify the specialized and general paths. The remaining counters record mapped ordinals, rank steps, detected contradictions and posting seeks.
