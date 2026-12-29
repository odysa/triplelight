# Comparing TripleLight with other engines

The embedded controls, HTTP controls and six-block study compare configurations
on **the same verified answers within each group**. Each timing includes a call
only when every configuration in its group passed the strict check. The counts
keep every assignment, including failures.
The groups use different graphs, result formats and tests. Their timings cannot be pooled.

The latency charts use milliseconds on a logarithmic axis. In the [embedded controls](#embedded-queries),
a diamond marks the first-call p50. The dot and line show the repeat p50 and p99.
The [HTTP controls](#http-servers) show p50 and p99 after warmup. Percentiles use
nearest ranks. The [paired chart](#paired-runs-on-larger-graphs) uses time ratios.
See [coverage by interface](#coverage-by-interface) for the full set of systems.
The [grouped count comparison](#grouped-counts-over-http) uses a separate HTTP workload.
For a direct Oxigraph comparison, see [first and repeated BSBM Explore calls](#bsbm-explore-with-oxigraph).

## Embedded queries

![First and repeat latency on six shared generated labels and 74 separate Python JSON labels. On JSON, PyOxigraph had the lower first median and TripleLight the lower repeat median.](site/assets/comparison-embedded.svg)

The [schedule](../bench/results/embedded-controls-01/README.md#reading-the-evidence)
assigns a first call and one repeat (`warm`) per trial and label. Both phases use
the same trial and label positions where every configuration in the panel matched.
The **Matched** column counts all strict results for each configuration, including
those outside the shared labels. A fresh process can still use cached file pages.

### Generated BSBM, BI11, LUBM and WatDiv queries

The [embedded receipt](../bench/results/embedded-controls-01/README.md) targets a frozen
[TripleLight V10 build](https://github.com/odysa/triplelight/tree/8e9283fdc2571c551fc48c4220d1bd93688b3203).
The captured Python workers requested that release. Their loaded builds were not independently attested.
Of ten query labels, **six** qualified for every configuration. Two trials give
12 calls per phase and configuration, so p95 and p99 both equal the maximum.
The six labels use five distinct query texts. A query on two graphs keeps both observations.
The Rust exporter produces owned terms. The Python APIs consume iterators. DuckDB executes
SQL translations over a triples table or a query-specific wide schema.

| Configuration | Strict / assigned | Different | Errors | Blocked | First p50 / p95 / p99 (ms) | Warm p50 / p95 / p99 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TripleLight Rust | 40/40 | 0 | 0 | 0 | 45.852 / 442.601 / 442.601 | 22.737 / 299.716 / 299.716 |
| TripleLight Python | 40/40 | 0 | 0 | 0 | 508.684 / 2,648.839 / 2,648.839 | 311.494 / 2,517.244 / 2,517.244 |
| PyOxigraph | 24/40 | 16 | 0 | 0 | 2,219.693 / 54,231.115 / 54,231.115 | 2,183.138 / 31,704.460 / 31,704.460 |
| DuckDB triples | 24/40 | 8 | 4 | 4 | 290.012 / 1,613.292 / 1,613.292 | 270.578 / 1,249.070 / 1,249.070 |
| DuckDB wide | 32/40 | 8 | 0 | 0 | 189.180 / 892.822 / 892.822 | 173.773 / 850.064 / 850.064 |

Matching numeric values explained 20 of 32 different answers. The remaining 12 came from
BI11 Q4, where keyed averages and ranks differed. A timestamp conversion error on the
triples layout stopped four first calls and blocked four warm calls. No timeout or memory
limit was recorded. The strict counts retain all of these outcomes.

### Captured Python JSON queries

Both bindings produced complete JSON for four further suites. All **74 labels** qualified,
giving 148 calls per phase and binding. There are 72 distinct texts in the
[query manifest](../bench/vldb/value_study/oracle.tsv). LUBM labels q1 and q10 share a text.
So do q6 and q14, which account for the four slowest warm TripleLight calls in this group.

| Binding | Strict / assigned | First p50 / p95 / p99 (ms) | Warm p50 / p95 / p99 (ms) |
| --- | ---: | ---: | ---: |
| TripleLight Python | 296/296 | 5.797 / 54.003 / 87.989 | 0.195 / 8.325 / 25.056 |
| PyOxigraph | 296/296 | 5.164 / 1,333.681 / 20,081.898 | 0.705 / 1,324.483 / 20,053.260 |

PyOxigraph had the lower first-call median (5.164 versus 5.797 ms). TripleLight had
the lower repeat median (0.195 versus 0.705 ms). These are percentiles over calls.
They do not count how often a binding won on the same label.

## HTTP servers

![Eight common SELECT cases. The TripleLight candidate has the lowest median, and Oxigraph has the lowest p95 and p99.](site/assets/comparison-http.svg)

The [corrected HTTP run](../bench/results/system-peers-01/README.md) tested seven small
generated training graphs on one four-vCPU Linux host. The two TripleLight rows are
[base](https://github.com/odysa/triplelight/tree/b8eba3b6cc6548995546b2e63aed8fdb8034e5a7)
and [candidate](https://github.com/odysa/triplelight/tree/b936ea84ab187a3485b9511a9ea9c31664bff52d).
They predate the current defaults. The schedule called for two starts per server and graph.
Each start included a warmup and three timed POSTs per query. Four of 84 starts were
skipped on the disjoint graph. Eligibility requires a verified graph and all eight correct
responses. Only **eight of 63** cases qualified across all six configurations. They span
six graphs and include six intersections and two inverse paths. All were SELECTs.

Eight cases, two starts and three timed requests per start give
[48 service observations](../bench/results/system-peers-01/README.md#common-support-on-all-six-engines)
per configuration. The percentiles exclude warmups. Here p99 equals the maximum.
One client reads each complete response over a fresh connection. Service QPS
divides 48 by the total measured service seconds. It excludes client gaps and [QLever cache clearing](../bench/vldb/system/peers.md).
This rate cannot predict concurrent throughput.

| Server | Eligible / assigned cases | p50 (ms) | p95 (ms) | p99 (ms) | Service QPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| TripleLight base | 54/63 | 0.782 | 13.030 | 16.559 | 415.192 |
| TripleLight candidate | 54/63 | 0.740 | 6.543 | 7.766 | 664.359 |
| Oxigraph | 54/63 | 3.435 | 4.997 | 5.171 | 288.195 |
| Jena Fuseki | 54/63 | 9.004 | 124.291 | 131.071 | 40.647 |
| QLever | 28/63 | 3.993 | 8.678 | 10.051 | 201.335 |
| Virtuoso | 31/63 | 4.286 | 6.535 | 7.235 | 239.060 |

The candidate led on p50 and service QPS. Oxigraph and Virtuoso were faster at p95 and p99.
Restricting the two TripleLight builds to the eight common cases lowered their paired geometric
mean speedup from 2.177× on 54 cases to 1.226×. This comparison cannot establish a general
ranking or predict performance on the billion-triple dataset.

The corrected run registered 3,108 requests, including probes and warmups. The following
counts include the graph probes that establish input equivalence.

| Configuration | Matched | Different | Unattempted | Assigned |
| --- | ---: | ---: | ---: | ---: |
| TripleLight base | 481 | 0 | 37 | 518 |
| TripleLight candidate | 481 | 0 | 37 | 518 |
| Oxigraph | 481 | 0 | 37 | 518 |
| Jena Fuseki | 481 | 0 | 37 | 518 |
| QLever | 238 | 280 | 0 | 518 |
| Virtuoso | 262 | 256 | 0 | 518 |

A time limit on new starts left 148 requests unattempted. QLever returned the expected
count spellings as `xsd:int` where the reference used `xsd:integer`. Virtuoso differed on
path multiplicities and counts. The [first client](../bench/results/system-peers-01/first/report.json)
had zero six-way cases. It rejected response envelopes, encountered transport failures and
left 504 requests unattempted. No missing times were filled in.

### Grouped counts over HTTP

In a [separate SP²Bench study](../bench/vldb/sp2/ordered/README.md#http-peer-study),
Oxigraph 0.5.14 and three TripleLight configurations ran four grouped variants of Q4 on
two graph sizes. All 256 HTTP slots matched typed reference summaries. Each arm had 16
requests per scale and sweep. On the larger graph the repeat means were 50,057 ms for
Oxigraph, 3,150 ms for the earlier TripleLight build and 51 ms and 33 ms for the
experimental `sparse` and `mirror` settings. The engines used different stores and cache
settings. These timings predate the current admission checks. The comparison covers
the changed projections only. The Rust measurements in this study use TripleLight alone.

A [different Oxigraph run](../bench/results/wd-linux-oxigraph-01/README.md) failed its
WDBench graph check before issuing a workload request. The [seven WDBench policies](experimental-evidence.md#seven-direction-policies)
all use TripleLight. In the [first Jena check](../bench/results/wd-arq-01/README.md),
five of ten queries reached the 900-second limit on the full graph. All ten
matched on projections. A [later full-graph check](../bench/results/wd-saturation-01/answers/README.md)
matched all ten answers after indexing seven predicates and raising the limit
to 1,800 seconds. The two changes prevent isolating an indexing speedup.

## BSBM Explore with Oxigraph

The [paired charts](../bench/results/bsbm-peer-01/figures/README.md) follow 20 captured
SELECTs on 10,102,032 triples. TripleLight ran first in one process pair and Oxigraph
0.5.14 first in the other. Each interface matched **480/480** Explore calls against
saved Jena ARQ 5.4.0 answers. A label needed all 24 matches across the four starts.

The p50 columns pool calls per engine using nearest ranks. The last column counts
how often TripleLight was faster for the same label and process pair. The primary
comparison uses each label’s median of calls three through six, averaging the
middle two times. Here **first** means the first call for that label in a process.
Each of [two passes](../bench/results/bsbm-peer-01/owned/README.md) runs three consecutive calls per label.
Earlier labels and count checks can warm the first call.
Cache settings differed. [Two labels](../bench/results/bsbm-peer-01/figures/README.md#how-query-choice-affects-totals)
accounted for most of Oxigraph’s warm time on both interfaces. This single serial
capture cannot establish cold-cache latency or an official BSBM score.

| Interface | Phase | Calls per engine | TripleLight p50 (ms) | Oxigraph p50 (ms) | TripleLight faster |
| --- | --- | ---: | ---: | ---: | ---: |
| [Rust owned](../bench/results/bsbm-peer-01/owned/phases.csv) | First | 40 | 5.311 | 1.125 | 16/40 |
| Rust owned | Second | 40 | 0.190 | 0.740 | 40/40 |
| Rust owned | Warm | 160 | 0.163 | 0.742 | 40/40 |
| [HTTP](../bench/results/bsbm-peer-01/http/phases.csv) | First | 40 | 6.340 | 2.117 | 13/40 |
| HTTP | Second | 40 | 0.750 | 1.711 | 40/40 |
| HTTP | Warm | 160 | 0.645 | 1.703 | 40/40 |

The **[Rust clock](../bench/results/bsbm-peer-01/owned/README.md#measurement-boundaries)**
covers parsing through owned row materialization. Export and destruction follow.
TripleLight took less time over all six calls in
[22/40 comparisons](../bench/results/bsbm-peer-01/owned/pairs.csv). Dividing Oxigraph
time by TripleLight time gave 6.079 and 5.760 for the sums of 120 calls per worker.
The [whole worker ratios](../bench/results/bsbm-peer-01/README.md#query-time-and-process-time)
were 1.728 and 1.615. [Worker peaks](../bench/results/bsbm-peer-01/owned/lifecycle.csv)
were 153.9–154.1 MiB for TripleLight and 66.4 MiB for Oxigraph.

The [separate six-block Rust study](../bench/results/bsbm-peer-02/README.md)
compared Oxigraph with fresh and persisted TripleLight statistics. With saved
statistics the median ratio of Oxigraph to TripleLight worker time was 4.542
for all 20 Explore labels. The two labels q010 and q013 accounted for 92.1%
of Oxigraph’s native time. A selected rerun without them gave 0.994 and three
wins per engine. In that [18-label run](../bench/results/bsbm-peer-02/README.md#where-time-and-memory-went),
TripleLight with saved statistics won 30 of 108 first calls and all 108 warm
medians. Peak RSS remained lower for Oxigraph.

The **[loopback HTTP clock](../bench/results/bsbm-peer-01/http/README.md#measurement-boundaries)**
runs from POST through receipt and close of the JSON response. TripleLight took
less time over all six calls in
[25/40 comparisons](../bench/results/bsbm-peer-01/http/pairs.csv).
[Server maxima](../bench/results/bsbm-peer-01/http/lifecycle.csv) were 217.7–225.6 MiB
for TripleLight and 66.1–66.7 MiB for Oxigraph. Sampling after three-call groups
can miss peaks. On the [separate Shapes graph](../bench/results/bsbm-peer-01/http/README.md),
60/72 calls matched. All 12 Oxigraph Q3 responses differed in numeric spelling.
Q3 has no paired timing for either engine.

**Repeated calls.** A [post hoc check](../bench/results/bsbm-peer-01/horizons.md)
sums the first one to six calls for each query. In both engine orders, TripleLight
first led on a majority of the 20 queries at six calls in Rust and four over HTTP.
Oxigraph still had the lower six-call sum for seven queries in both orders and
both interfaces. These sums retain the original cache history and exclude opening
and teardown.

[Omitting `q010` and `q013` after inspection](../bench/results/bsbm-peer-01/horizons.md#total-time-depends-on-the-mix)
puts Oxigraph ahead by 5.337 and 10.179 ms on the six-call Rust totals. TripleLight
remains ahead over HTTP by 49.435 and 21.233 ms. This calculation preserves the
original cache history.

## Sparse COUNT with Oxigraph

This local pilot compares a [historical TripleLight build](https://github.com/odysa/triplelight/tree/8e9283fdc2571c551fc48c4220d1bd93688b3203)
with Oxigraph 0.5.14 on one
[synthetic graph](../bench/vldb/sparse-count/) of 53,375 triples. Each of the
15 SELECTs returns one integer. Two counts are zero. The query texts differ,
but `q-rare` and `q-defeat` intersect identical lists under different subject
names at this scale. Both keep their registered positions.

![Oxigraph time divided by TripleLight time for sparse COUNT, by interface. The lines span four observed block means.](../bench/results/sparse-peer-01/sparse-count.svg)

| Interface | First sweep | Repeat | TripleLight took less time, first / repeat |
| --- | ---: | ---: | ---: |
| Embedded Rust, complete JSON bytes | 36.26× | 74.15× | 60/60 · 60/60 |
| Embedded Python, complete UTF-8 JSON bytes | 46.02× | 92.65× | 60/60 · 60/60 |
| Loopback HTTP, POST through response close | 8.10× | 12.37× | 58/60 · 60/60 |

The ratios divide Oxigraph time by TripleLight time. Each is the median of four block geometric means. Each block pairs
Oxigraph and TripleLight times at 15 matching query positions. Oxigraph
took less time on `q-residue` and `q-rare` in two first-sweep HTTP pairs.
The first Rust sweep ranged from 17.55× to 38.24× across blocks.
On repeat the range was 27.70× to 80.46×.

The [original Python and HTTP runs](../bench/results/sparse-peer-01/README.md)
account for 480 measured SELECTs. The [Rust extension](../bench/results/sparse-peer-01/rust-method.md)
added 240 calls timed through JSON serialization. All 720 counts matched the
Jena ARQ 5.4.0 reference. Jena supplied answers only. All 24 completed graph COUNT checks
passed. The first HTTP launch failed listener verification before any query,
leaving 240 SELECTs and eight graph checks ungraded. HTTP times come from
the full rerun.

Each start followed a fresh load and reopen. A graph check preceded the first
sweep. The repeat shared process state. Forward order came first in time,
and no cache reset separated sweeps. Compare engines within each row.
These observations cannot isolate a cache, language or optimizer effect.

[Python and HTTP results](../bench/results/sparse-peer-01/results.md) and
[Rust results](../bench/results/sparse-peer-01/rust-results.md) give service times
and block summaries. The public records support replay of counts and arithmetic.
The reduced records omit the original wire types. The
[measurement procedures](../bench/vldb/sparse-count/methods/) describe the
timed code, build requirements and a separate driver for fresh runs.

## Paired runs on larger graphs

![Median ratios and suite totals on three roughly ten-million-triple graphs for embedded Rust and HTTP](site/assets/comparison-paired.svg)

The [six-block study](perf-vldb-wave50.md#six-paired-blocks) used one four-vCPU Linux host
and boot. Each comparison had a separate interleaved TripleLight run. Each process completed
a warmup, then a timed pass of 20 BSBM Explore, 14 LUBM or 20 WatDiv requests.
LUBM has 12 distinct query texts. The Rust timer includes materializing and
draining owned rows and excludes destruction. HTTP includes the complete
JSON response. Only TripleLight ran with undecoded IDs.

The plots show **peer time divided by TripleLight time**. A point is the median of the
six block-level geometric means of paired query ratios. End ticks mark the smallest and
largest of those six means. The last columns show median whole-suite times. Both medians
average the two middle values. One expensive WatDiv query dominates some of these totals.

Eleven comparisons passed the typed checks, giving **1,176 timed request pairs**.
Six blocks per comparison cover three eligible pairs on BSBM, four on LUBM and
four on WatDiv. Oxigraph ran in Rust and HTTP. Jena Fuseki and QLever ran over HTTP.
QLever’s first two BSBM attempts stopped at startup and during response decoding.
In the [last attempt](../bench/results/vldb-wave50/bsbm-pc28500-qlever-http-meta/summary.json),
13 of 20 labels failed on both passes in all six blocks, giving 156/240 mismatches.
The [request log](../bench/results/vldb-wave50/bsbm-pc28500-qlever-http-meta/starts.jsonl)
records 120 QLever warmups and 120 timed calls. “No timing” in the chart means
that the BSBM comparison failed the answer checks. The
[17 attempt directories](../bench/results/vldb-wave50/) include those three attempts,
the 11 eligible pairs and three TripleLight-only ID runs.

## Coverage by interface

![Evidence by system for embedded and HTTP execution. The table below supplies the complete text.](site/assets/comparison-coverage.svg)

**Chart** marks the embedded controls, HTTP controls or six-block study.
**Timed** means a separate study reports workload timings.
**Checked** includes both passing and failing answer tests without comparable timings.
**Stopped** marks a blocked run and **Excluded** a license screen. A dash means this
inventory has no result for that interface. Cells describe the cited versions and
workloads. Some rows group related bindings or small fixture tests.

| System or binding | Embedded | HTTP | Scope |
| --- | --- | --- | --- |
| TripleLight | Chart | Chart | Historical builds and separate controls |
| Oxigraph | Chart | Chart | Rust results and HTTP responses |
| PyOxigraph | Chart | — | Python iteration and JSON |
| DuckDB SQL | Chart | Timed | Translated SQL and an HTTP wrapper |
| Apache Jena | Timed | Chart | TDB2, RDFS, SHACL and Fuseki |
| QLever | — | Chart | No paired BSBM Explore ratio |
| Virtuoso | — | Chart | Path and count differences retained |
| Eclipse RDF4J | Timed | Timed | Java stores and an HTTP wrapper |
| Oxigraph JS | Timed | — | In-memory WebAssembly |
| quadstore + Comunica | Timed | — | LevelDB with a WatDiv retry |
| HDT + Jena | Timed | — | Separate read-only Java session |
| LadybugDB | Timed | — | Property graph mappings |
| Blazegraph | Checked | — | LUBM answers after reopening |
| Ontop on DuckDB | Checked | — | Partial aggregate and BI coverage |
| RDF Fusion, sparq-rdf | Checked | — | Small fixtures |
| Grafeo, goRDFlib, dotNetRDF | Checked | — | Small fixtures |
| Oxiland, Redland, Oxrdflib | Checked | — | Too few groups on fixtures |
| RDFLib and storage adapters | Checked | — | Term preservation and filter checks |
| DuckDB RDF, SQLite adapter | Checked | — | Failed fixture checks |
| Oxilite | Stopped | — | Import reached the memory limit |
| Mulgara | Stopped | — | Startup failed before queries |
| GraphDB, RDFox | Excluded | — | License review only |

## Earlier comparisons and untimed checks

These studies used different graphs, session boundaries or answer rules. The next two figures preserve their original groups. Compare engines within one column of a single group. Labels after a workload name give query or request counts. Shorter lines mean less time. Each tick marks a factor of ten.

### Earlier embedded sessions

![Two pass totals for embedded Python, Node.js and Java workloads, followed by LadybugDB mappings and Jena inference and validation times. Incomplete runs have no bars.](site/assets/history-embedded.svg)

The [aggregate tests](benchmark-overview.md) accepted both `xsd:int` and `xsd:integer`
counts. For BSBM Business Intelligence (BI), the checker allowed numeric rounding
and datatype differences across 15 warmups and 45 measured requests per pass.

| API and storage | Engine | LUBM (30) | WatDiv (42) | BI 10M |
| --- | --- | --- | --- | --- |
| Python [disk](benchmark-overview.md#embedded-in-process-python-api) and [RAM](benchmark-overview.md#embedded-in-memory-python-api) | TripleLight, DuckDB SQL | Timed | Timed | Timed |
| Python disk and RAM | PyOxigraph | Timed | Timed | Timeout after [11/60 on disk](benchmarks.md#embedded-in-process-python-api-bsbm-bi-10m-lubm-100-and-watdiv-aggregates) and [13/60 in RAM](benchmarks.md#embedded-in-memory-python-api-triplelight-in-memory-vs-pyoxigraph-vs-duckdb) |
| Node.js [disk](benchmarks.md#embedded-in-process-nodejs-api-bsbm-bi-10m-lubm-100-and-watdiv-aggregates) and [RAM](benchmarks.md#embedded-in-memory-nodejs-api-triplelight-in-memory-vs-oxigraph-js) | TripleLight | Timed | Timed | Timed alone |
| Node.js disk | quadstore + Comunica on LevelDB | Timed out | Timed on retry | Timeout and wrong answers |
| Node.js RAM | Oxigraph JS (WASM) | Timed | Timed | Earlier run timed out after 11/60 |
| [Java disk](benchmark-overview.md#embedded-jvm-baselines-java-api-no-triplelight-row) | Jena TDB2 6.2.0 | Timed | Timed | Timed alone |
| Java disk and RAM | RDF4J NativeStore, LMDBStore and MemoryStore | Timed | Timed | Each failed all 12 q5 checks |
| [Java read-only](benchmark-overview.md#embedded-hdt-baseline-java-api-separate-session-no-triplelight-row) | HDT with Jena 4.3.2 | Timed | Timed | Timed |

Disk and RAM were scored separately. DuckDB used workload-specific SQL.
The quadstore retry doubled the WatDiv limit to 1,800 seconds. Oxigraph JS relied
on reference column names. Neither Java aggregate session included TripleLight. HDT ran alone.

In a separate [in-memory study of RDFS and SHACL](rdfs-shacl-laptop-v1/README.md), the
14 inferred LUBM-10 queries took 131.94 ms in TripleLight and 234.06 ms in Jena by
sum of warm medians. Jena finished conforming validation in 94.39 ms versus
2,870.98 ms for TripleLight. Jena reused indexes across calls. TripleLight rebuilt
them each time. Both systems produced the same 106,409 violations on the failing input.

### Earlier HTTP sessions

![HTTP workload times on macOS and Linux followed by aggregate and BI totals. QLever needs relaxed checks and the Virtuoso LUBM-1000 response was truncated.](site/assets/history-http.svg)

Rounds 5 and 8 used 10–15 million triples per graph. The two LUBM-1000 columns from
round 11 show all queries and the subset without Q6 and Q14. Virtuoso truncated
both responses, so the chart omits its full total. On BSBM Explore at 100M triples
in [round 12](report/evaluation.md#results-at-100140m-triples), Virtuoso led
by summed medians (223 ms versus 260 ms for TripleLight). TripleLight led on 12
of 20 queries. The historical checker accepted QLever’s BSBM answers after mapping
two integer types. Each BI scale used its own session and 15 warmup requests before
45 measured requests per pass. QLever passed the primary BI check on 9/60 at 10M
and 25/60 at 100M. Only the value comparison passed all 60 for QLever at each scale.

The [cache study](perf-vldb-wave22.md#same-mode-comparisons) compares QLever
with clearing, a 1 MB budget and replay alongside Virtuoso, Fuseki with statistics
and Oxigraph on LUBM and WatDiv. It lists Oxigraph’s owned Rust results separately.

### Other timed studies

| Study | Systems and limits |
| --- | --- |
| [Python property graphs](benchmarks.md#embedded-in-process-triplelight-vs-ladybugdb) | LadybugDB used a generic mapping on LUBM and BSBM Explore, plus a tuned LUBM schema. [Later Explore timings](ladybug-hybrid-explore-v1/README.md) cover LadybugDB alone. |
| [HTTP BI](benchmarks.md#analytical-bsbm-business-intelligence-10m-triples-three-engines-one-session) at [two scales](benchmarks.md#analytical-at-100m-bsbm-business-intelligence-989m-triples-three-engines-one-session) | TripleLight and DuckDB SQL passed with rounding. QLever [ran q3 faster than TripleLight](benchmarks.md#where-triplelight-is-behind) but needed value-only checks. Virtuoso failed q5 at 10M and in the [untimed 100M check](virtuoso100-qualification-v1/README.md). |
| [HTTP aggregates](benchmark-overview.md#server-http) | TripleLight, DuckDB SQL and Virtuoso matched 72/72 exactly. QLever matched [0/72 exactly](benchmarks.md#aggregate-queries-72-count--group-by--distinct-queries-on-lubm-100-and-watdiv-four-engines-one-session) and 72/72 with both integer types accepted for counts. |
| [Earlier HTTP rounds](report/evaluation.md) | RDF4J (memory and native), Fuseki and Oxigraph ran on macOS. QLever and Virtuoso ran in a Linux VM. Checks erased blank-node labels. Virtuoso [truncated two LUBM answers](report/evaluation.md#answer-agreement). |
| [10M](perf-vldb-wave22.md#same-mode-comparisons) and [100M](perf-vldb-wave27.md#same-mode-comparisons) Explore | Oxigraph (owned Rust and HTTP) and Fuseki (HTTP) matched 20/20 at both scales. At 100M, [Oxigraph won embedded q022](perf-vldb-wave27.md#per-query-results) in 0.537 ms versus 0.589 ms for TripleLight. QLever matched 7/20 at each scale. Virtuoso matched 13/20 then 12/20. One [legal tie order](perf-vldb-wave27.md#exact-response-checks) failed the strict check. |
| [QLever development sweep](benchmarks-development.md) | 84 of 85 eligible queries had paired times. LUBM q14 needed a longer timeout. Other tests detected [cache reuse](perf-vldb-wave11.md#correction-to-the-earlier-competitor-comparison) and [client hashing costs](large-answer-timing-v1/README.md). |

### Checks without workload timings

| Evidence | Engines and outcome |
| --- | --- |
| Workload checks | [Blazegraph](blazegraph-embedded-java-untimed-v1/README.md) and [PyOxigraph](python-embedded-untimed-v1/README.md) each matched all 30 LUBM answers alongside TripleLight. |
| SQL layouts | Three DuckDB layouts passed [LUBM](duckdb-layout-lubm100-v1/README.md) and [WatDiv](index-layout-watdiv-bi-laptop-v1/README.md). Each matched 60/60 BI answers under the study rules and 24/60 exactly. |
| Partial coverage | [Ontop on DuckDB](ontop-grounded-aggregates-v1/README.md) matched 30 LUBM and 41 WatDiv answers, excluding `distinct_L2.rq`. [BI stopped](ontop-bi-qualification-v1/README.md) on its first request. |
| Term identity | Switching [Jena in-memory models](../bench/vldb/identity/README.md) changed 19 of 57 SELECT bags on a four-triple graph. Numeric equality can hide different RDF spellings. |
| Fixture passes | [RDF Fusion](embedded-comparators-laptop-v1/README.md#rdf-fusion), [sparq-rdf](sparq-embedded-qualification-v1/README.md), [Grafeo](grafeo-embedded-qualification-v1/README.md), [goRDFlib](gordflib-embedded-qualification-v1/README.md) and [dotNetRDF](dotnetrdf-embedded-qualification-v1/README.md) passed small tests. |
| Fixture failures | [Oxiland, Redland with Rasqal and Raptor](embedded-store-inventory.md#completed-evidence), and [Oxrdflib](oxrdflib-disk-qualification-v1/README.md) returned too few groups. The [DuckDB RDF extension](embedded-comparators-laptop-v1/README.md#duckdb-rdf) failed 4/13 checks. The [SQLite adapter](r2rml-tiny-qualification-v1/README.md) rejected 10/13 queries. |
| Storage checks | [RDFLib](rdflib-tiny-qualification-v1/README.md) returned nine rows for `FILTER(false)` instead of zero. Adapters included [BerkeleyDB](berkeleydb-storage-qualification-v1/README.md), [LevelDB](rdflib-leveldb-qualification-v1/README.md), [SQLAlchemy with SQLite](rdflib-sqlite-qualification-v1/README.md), [COTTAS](cottas-tiny-qualification-v1/README.md), [HDT](rdflib-hdt-qualification-v1/README.md) and [archival Kyoto Cabinet](rdflib-kyotocabinet-qualification-v1/README.md). |
| Tiny storage tests | Oxilite passed 24/24 on nine quads in each of the [macOS](oxilite-tiny-qualification-v1/README.md) and [Linux](oxilite-linux-tiny-qualification-v1/README.md) studies. |
| Work stopped | [Oxilite](oxilite-lubm100-resource-stop-v1/README.md) hit 12 GiB during import. [Mulgara](mulgara-embedded-startup-v1/README.md) stopped at startup. [Oxigraph](experimental-evidence.md#wdbench-on-linux) imported 39,672 fewer WDBench triples, blocking queries. |
| [License exclusions](embedded-store-inventory.md#remaining-candidates-and-next-actions) | The study excluded GraphDB and RDFox at the license review stage. It reports no measurements for either. |

External checks on [training graphs](../bench/vldb/system/oxigraph.md),
[the original SP²Bench projections](../bench/results/system-sp2-v1/README.md) and [YAGO](../bench/vldb/yago/README.md)
supply reference answers only.

## Reproducing the figures

The [generator](../bench/vldb/system/peer_charts.py) checks the input digests and uses only the Python standard library. The [embedded receipt](../bench/results/embedded-controls-01/receipt.json)
stores each outcome and duration. The [HTTP report](../bench/results/system-peers-01/repair/report.json)
supplies eligibility, and the [independent audit](../bench/results/system-peers-01/semantics.json)
supplies the eight common cases and their service times. The paired chart reads all 17 [block summaries](../bench/results/vldb-wave50/).
The coverage diagram reads the [interface table](#coverage-by-interface) above.
The [historical charts](../bench/vldb/system/peer_history.py) read published tables in the
[overview](benchmark-overview.md), [methodology](benchmarks.md), [evaluation](report/evaluation.md)
and [Jena study](rdfs-shacl-laptop-v1/README.md). They retain the precision of those tables.
These checks reproduce the arithmetic.
The embedded public records omit raw bodies. HTTP has a separate replay from saved responses.

Run from the repository root with Python 3.12 or later. The last two commands check
the original BSBM Explore and sparse COUNT charts, ledgers and reproduction scripts.
The [six-block Explore replay](../bench/results/bsbm-peer-02/README.md#replay)
checks the later Rust comparison separately.

```sh
python3 -IB bench/vldb/system/peer_charts.py
python3 -IB bench/vldb/system/peer_history.py
python3 -B -m unittest discover -s bench/vldb/system -p 'test_peers*.py'
bash bench/results/bsbm-peer-01/check.sh
bash bench/results/sparse-peer-01/check.sh
```

Pass `--write` to either chart generator to regenerate the SVG files in `docs/site/assets/`.
To verify the inputs,
follow the [embedded replay](../bench/results/embedded-controls-01/README.md#reproduce-the-arithmetic)
and [HTTP answer replay](../bench/results/system-peers-01/README.md#offline-verification).
