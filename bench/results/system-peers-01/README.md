# Two mirrored, six-engine HTTP studies

The [registered schedule](../../vldb/system/peers.md) assigns 84 fresh
starts and 3,108 requests per study. There are seven generated training
graphs with 3,286 to 4,350 triples each. Every start gets one graph
export, nine warmups and three passes of nine queries. All engines
share one four-vCPU Linux host and boot. The snapshots contain IRIs
only. The graphs are small and the engineered distributions overlap.
These measurements cannot predict billion-row service or a held-out
workload.

The releases are the [historical base](https://github.com/odysa/triplelight/tree/b8eba3b6cc6548995546b2e63aed8fdb8034e5a7)
and [integrated candidate](https://github.com/odysa/triplelight/tree/b936ea84ab187a3485b9511a9ea9c31664bff52d).
The candidate combines adaptive frames, POS references, a packed
dictionary, direct intersection, factorization and paired reachability.
Neither a single feature nor the later unified relation prototypes can
claim the combined effect. The two runs are reported separately. No
missing return pass has been backfilled.

```mermaid
flowchart LR
 subgraph Registered
    M[Generated RDF] --> Q[Traversal and bag oracle]
    C[Captured HTTP] --> V[Two typed canonicalizers]
    V --> P[Paired cases]
    Q --> P
 end
 subgraph Independent
    G[Graph export] --> F[Boolean Warshall closure]
    F --> W[Join witness multiplicities]
    B[Decoded answer rows] --> D[Support and multiplicity differences]
    W --> D
    D --> T[Check original classifications]
    P --> T
 end
```

## What happened at the endpoints

| Attempt | Graph probes checked | Matching query responses | Other count term | Bag mismatch | Rejected | Transport error | Unattempted |
|---|---:|---:|---:|---:|---:|---:|---:|
| [First](first/report.json) | 56 | 1,736 | 280 | 0 | 518 | 14 | 504 |
| [Repair](repair/report.json) | 80 | 2,344 | 280 | 256 | 0 | 0 | 148 |

Query totals include the warmups. Rejections and failed or skipped slots
include the applicable graph probes. Each row sums to 3,108.

The [first client](https://github.com/odysa/triplelight/tree/6a579268855fa003cbdd0b74da954a4bb1844a13)
rejected the Virtuoso response envelope and failed on Fuseki transport.
It yielded zero cases eligible on all six engines. The
[second client](https://github.com/odysa/triplelight/tree/f5509886a6e2a69055f1dbfd4f2728cc2d4693f2)
accounts for the two Virtuoso metadata fields and uses the revised
transport. Its 23-minute admission limit stopped starts 80 through 83
for disjoint, in order Fuseki, Oxigraph, candidate and base. No partial
disjoint pair from these engines enters the latency comparison.
The original client, errors and exclusion counts remain part of the evidence.

The [new check](../../vldb/system/peers_semantics.py) recomputes the
query bags from the returned graphs. On both runs, all accepted graph
exports agree exactly within each family. Every scored result has the
same status as in the original audit. This verifies the classifications,
including disagreements. It does not promote any rejected result.

* QLever returned the expected count lexicals as `xsd:int`. This
  affected 280 responses per run. The reference uses `xsd:integer`. These remain distinct
  RDF terms. No numeric conversion enters a timed comparison.
* On the second run, 32 of 63 Virtuoso cases differ, each in both
  starts and all four passes. There are 16 different SELECT bags and
  16 different counts. On clustered, dense, interleaved and sparse,
  forward reachability returns exactly double the expected multiplicity
  for every pair, with or without the witness joins. On overlap it
  misses all 27 positive self-pairs and overproduces other pairs.
  The weighted version misses 54 rows on those pairs. None of the
  16 different SELECTs introduces a new endpoint pair. Each launch
  recorded a grant warning. These are observations for this pin and
  configuration. The underlying cause remains unresolved.
* The [SPARQL property path rules](https://www.w3.org/TR/sparql11-query/#defn_evalPP)
  count reachable endpoints once within a variable-length path.
  A cycle can produce a positive path from a vertex to itself.
  Ordinary joins can still multiply that solution. This is why
  dropping duplicates on the final projection would be incorrect.

## What is comparable

Cells require a verified graph, no OOM or failed launch, and all eight
typed responses. Take the median of each launch's three service times,
divide base by candidate within a launch, then average in log space
across both launches and all eligible graph/query cells. Ratios over
one favor the candidate. All percentiles below use nearest ranks on
individual eligible measured responses. One client opens a fresh
connection for each POST. Service QPS divides requests by total service
time, excluding gaps and cache-control work. Complete-window QPS includes
client work. No device-cold or concurrent-client claim follows.

| Run | Paired cases | Geometric mean | Faster both | Slower both | Losses on paired mean |
|---|---:|---:|---:|---:|---:|
| First | 63 | 2.203 | 48 | 2 | 7 |
| Repair | 54 | 2.177 | 39 | 5 | 9 |

On the second run, the candidate lost on clustered intersection COUNT,
intersection SELECT and star COUNT, interleaved intersection and star
COUNT, overlap intersection COUNT, intersection SELECT and star COUNT,
and sparse path COUNT. Overlap intersection COUNT reached only 0.753.
The two launch estimates were 2.250 and 2.107. Dropping one family
at a time gives a range of 2.051 to 2.429. These correlated estimates
describe training data. The report lists every case, including the
seven first-run losses.

| Run and binary | Requests | p50 ms | p95 ms | p99 ms | Service QPS | Complete-window QPS |
|---|---:|---:|---:|---:|---:|---:|
| First base | 378 | 13.738 | 65.831 | 82.603 | 64.72 | 62.47 |
| First candidate | 378 | 1.766 | 16.364 | 31.638 | 191.41 | 173.77 |
| Repair base | 324 | 14.164 | 65.436 | 80.565 | 62.17 | 61.41 |
| Repair candidate | 324 | 1.911 | 16.868 | 31.622 | 185.09 | 168.77 |

### Common support on all six engines

Only eight of 63 cases survived on all six in the second study.
Six are intersection SELECTs. The other two are inverse SELECTs
on skew and sparse. These 48 service times per engine have a p99
equal to the maximum. The remaining measured cells and their
exclusion reasons are in [the strict report](repair/report.json).
The paired base/candidate ratio falls to 1.226 on this restricted set.
It does not estimate the full suite.

| Engine | Eligible cases before common restriction | Common p50 ms | Common p95 ms | Common p99 ms | Common service QPS |
|---|---:|---:|---:|---:|---:|
| Base | 54 | 0.782 | 13.030 | 16.559 | 415.19 |
| Candidate | 54 | 0.740 | 6.543 | 7.766 | 664.36 |
| Oxigraph | 54 | 3.435 | 4.997 | 5.171 | 288.20 |
| Fuseki | 54 | 9.004 | 124.291 | 131.071 | 40.65 |
| QLever | 28 | 3.993 | 8.678 | 10.051 | 201.34 |
| Virtuoso | 31 | 4.286 | 6.535 | 7.235 | 239.06 |

## Space and construction

The second run has 13 completed builds per TripleLight release.
Total logical snapshot bytes divided by 51,534 triples across those
builds fell from 480,930 / 51,534 = 9.332 to 223,834 / 51,534 = 4.343,
a 53.46% reduction. Dictionary and indexes are included. Reference
rows cover 3,044 positions. Median physical store sizes were 53,248 and
28,672 bytes. The median of recorded load durations **increased** from
33 to 35 ms. Cgroup lifetime peak medians fell from 199,622,656 to
126,119,936 bytes. Cgroup peak bytes include file cache and are distinct
from process RSS. The first run had 14 builds for each release, with
9.345 and 4.343 logical bytes per triple and equal median loads of
34 ms. Store sizes on small generated IRIs with compressed dictionaries
do not establish the storage target on Wikidata.

The second run's largest observed free-space change was 914,157,568 bytes
at launch boundaries. These observations miss within-launch temporary
files. The [measurement contract](../../vldb/system/peers.md) details
memory, disk, cache and service boundaries and how to reproduce live trials.

## Offline verification

The public [first ledger](first/ledger.json.gz) and
[repair ledger](repair/ledger.json.gz) include typed response bodies
and both TripleLight snapshots. Private errors have hash commitments.
The replayer checks file digests and launch order, re-derives the two
primary reports and emits the [independent audit](semantics.json).
The graph check uses Boolean Warshall closure on the exported triples,
independently of the fixture oracle's stack traversal. Unit tests
include every directed relation on three vertices.

```sh
p=bench/results/system-peers-01
python3 -B -m unittest discover -s bench/vldb/system -p 'test_peers*.py'
python3 -B bench/vldb/system/peers_semantics.py "$p" | cmp - "$p/semantics.json"
```
