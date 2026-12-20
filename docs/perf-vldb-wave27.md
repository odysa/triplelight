# Wave 27 — BSBM at 100 million input triples

All 20 SELECTs matched the typed results from Oxigraph over HTTP and
embedded Rust, and from Fuseki over HTTP. On this host TripleLight had
the lower warm median on 20 of 20 requests against each HTTP profile
and on 19 of 20 against embedded Oxigraph. The exception was embedded
q022 at 0.589 vs 0.537 ms. Two queries account for 75% of TripleLight's
HTTP sum. QLever with caching enabled answered both more quickly.

[Input, receipts and samples](../bench/results/vldb-wave27/) ·
[20 queries](../bench/bsbm100q/) ·
[Commands and settings](../bench/vldb/engines/README.md) ·
[Previous scale](perf-vldb-wave22.md)

## What changed

```mermaid
flowchart LR
  subgraph Before
    A[10M input] --> B[Fixed queries and checked responses]
    B --> C[Datatype diagnostics]
  end
  subgraph After
    D[100M input] --> E[Scale-specific queries]
    E --> F[Matched HTTP and embedded measurements]
    F --> G[Strict comparisons]
    F --> H[Separate untimed probes]
    H --> I[Datatype and tied order checks]
  end
```

The BSBM generator with 284,826 products produced 100,000,748
N-Triples lines, 26,213,833,602 bytes before deduplication. Query
constants come from this scale. All 20 texts are distinct and have
nonempty answers. This is a fixed set of SELECTs, with no update mix
or cross-client arrival schedule. The two scales use different constants.

## Same-mode comparisons

One GCP n2-highmem-4 boot with four vCPUs on two physical cores, 31 GiB
RAM, Ubuntu 24.04 and a 150 GB SSD persistent disk. The protocol follows
[Wave 22](perf-vldb-wave22.md#scope-and-measurement). TripleLight A
(`71bb4dfb`) and B (`a7be7448`) use the exact Wave 15 executables.
Use B everywhere for external comparisons. The four-index disk store
has statistics ready and a 6144 MiB cache target. For each API, start
fresh processes in ABBA order and average the two medians per version.
Each external profile has a single start. In every process run two
warmups and five timed samples per query in filename order. No OS
cache flush. HTTP measures loopback form POST through the last JSON
byte. Owned measures parsing through collecting decoded Rust terms.
Open, answer validation, export and destruction are outside that timer.
IDs measures encoded results and is internal only.

The table reports sums of medians in ms, the number of lower TripleLight
medians, and the geometric mean of per-query peer / TripleLight times.
Withhold the entire profile's ratios on any strict mismatch. Distinct
nonempty filtering leaves every file here.

| Graph | Peer profile | TL lower or matched | TL ms | Peer ms | Geomean | Distinct nonempty |
|---|---|---:|---:|---:|---:|---:|
| BSBM | QLever cleared | 7/20 matched | — | — | — | — |
| BSBM | QLever 1 MB | 7/20 matched | — | — | — | — |
| BSBM | QLever replay | 7/20 matched | — | — | — | — |
| BSBM | Virtuoso | 12/20 matched | — | — | — | — |
| BSBM | Fuseki + stats | 20/20 | 89.52 | 24198.77 | 15.40× | 15.40× |
| BSBM | Oxigraph HTTP | 20/20 | 89.52 | 2354.19 | 2.85× | 2.85× |
| BSBM | Oxigraph owned | 19/20 | 70.46 | 2341.53 | 4.46× | 4.46× |

QLever `173d20c` ran with default caches cleared before each request,
with 1 MB cache settings plus clearing, and in a fresh server with
default caches retained. The two cleared profiles checked zero entries
after every clear outside timing. All 20 replay groups had unpinned
entries. This records retention without attributing individual hits.
For q010 the medians were 125.750, 109.311 and 13.736 ms respectively,
versus TripleLight's 47.084 ms. For q013 replay took 14.160 ms versus
19.651 ms. Both queries matched strictly. QLever and Virtuoso
7.2.18-dev ran in containers. Fuseki 6.4.0 used TDB2 statistics.
Oxigraph 0.5.14 used its optimized store for both interfaces.

These are warm development measurements. Native memory settings differed,
containers can affect HTTP overhead and single competitor starts cannot
estimate process variation. The few expensive queries have a large
effect on the sums. No overall engine ranking follows from this experiment.

### Exact response checks

The strict signature covers sorted variable names, bound RDF cells,
unbound positions, duplicates and the entire sequence for ORDER BY.
The [diagnostic](../bench/vldb/engines/diagnose.py) first verifies
each separate probe against its measured signature. It checks every
cell again after an isolated datatype edit or a tied order check. These
explanations leave the original signatures and timings unchanged.

* QLever had 382 cells across 13 queries with `xsd:int` in place of
  `xsd:integer`. Editing that datatype alone reconciles every response
  in all three profiles. These are distinct RDF datatypes.
* Virtuoso returned explicit `xsd:string` in 464 cells across seven
  queries. Omitting this annotation reconciles those seven answers.
  Both forms represent the same [RDF 1.1 literal](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal).
* In [q019](../bench/bsbm100q/q019.rq), the two reviews dated
  `2008-05-27T00:00:00` appear in reverse order. Virtuoso and TripleLight
  have the same seven rows including multiplicity and the same typed
  review date at every position. The query has one descending key.
  [SPARQL 1.1 §15.1](https://www.w3.org/TR/sparql11-query/#modOrderBy)
  leaves the order within that tie unspecified.

```sh
python3 bench/vldb/engines/diagnose.py bench/results/vldb-wave27 --dataset bsbm100m
python3 bench/vldb/mode_summary.py bench/bsbm100q bench/results/vldb-wave27/modes-bsbm100m.json
```

### Index preparation

One observed load per engine. Apparent MiB comes from `du -sb` on the
respective index directory. Systems differ in retained permutations,
statistics, write support and logging. The [build log](../bench/results/vldb-wave27/build.txt)
records TripleLight's external build with A, followed by successful
verification. The timing excludes verification and opening the base.
Peer load and optional preparation times come from the corresponding
`info-*.json` records. The three QLever profiles reused one index.

| System | Load s | Additional preparation s | Apparent MiB |
|---|---:|---:|---:|
| TripleLight | 347.649 | — | 3453.71 |
| QLever | 413.261 | — | 3681.92 |
| Virtuoso | 1104.896 | — | 7834.02 |
| Fuseki | 1181.945 | 10.854 | 19649.19 |
| Oxigraph | 496.788 | 138.820 | 17649.72 |

### Internal comparison

One execution of every file, sums in ms, A → B. These changes are
small relative to the variation that two process starts can resolve.

| Graph | HTTP | Owned | IDs |
|---|---:|---:|---:|
| BSBM | 89.45 → 89.52 | 70.52 → 70.46 | 69.39 → 68.35 |

## Per-query results

Milliseconds, with TripleLight B in the TL columns. A ≠ indicates a
strict mismatch. The raw files retain every timing.

### BSBM

| Query | Rows | TL HTTP | QL clear | QL 1 MB | QL replay | Virtuoso | Fuseki | Oxi HTTP | TL owned | Oxi owned | TL IDs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q001 | 10 | 1.094 | 42.844 | 42.137 | 7.206 | 4.840 | 21.661 | 2.708 | 0.174 | 0.696 | 0.138 |
| q002 | 13 | 1.118 | ≠ | ≠ | ≠ | ≠ | 23.732 | 2.000 | 0.295 | 0.676 | 0.251 |
| q003 | 22 | 1.486 | ≠ | ≠ | ≠ | ≠ | 23.965 | 1.892 | 0.387 | 0.843 | 0.329 |
| q004 | 5 | 1.346 | 61.404 | 65.402 | 13.679 | 4.409 | 53.315 | 27.276 | 0.365 | 27.549 | 0.360 |
| q005 | 13 | 0.925 | ≠ | ≠ | ≠ | ≠ | 17.836 | 1.682 | 0.283 | 0.654 | 0.247 |
| q006 | 20 | 1.447 | ≠ | ≠ | ≠ | ≠ | 17.179 | 2.085 | 0.379 | 0.855 | 0.317 |
| q007 | 10 | 2.195 | 121.189 | 125.152 | 30.733 | ≠ | 28.256 | 20.733 | 0.597 | 19.937 | 0.534 |
| q008 | 17 | 1.212 | ≠ | ≠ | ≠ | ≠ | 14.007 | 1.463 | 0.329 | 0.721 | 0.285 |
| q009 | 28 | 1.512 | ≠ | ≠ | ≠ | ≠ | 15.343 | 2.396 | 0.507 | 1.058 | 0.404 |
| q010 | 5 | 47.084 | 125.750 | 109.311 | 13.736 | 117.613 | 14391.655 | 1737.913 | 44.624 | 1753.193 | 44.170 |
| q011 | 11 | 1.119 | ≠ | ≠ | ≠ | 5.916 | 12.215 | 2.874 | 0.322 | 1.702 | 0.295 |
| q012 | 11 | 1.262 | ≠ | ≠ | ≠ | 5.304 | 10.659 | 3.039 | 0.300 | 1.615 | 0.225 |
| q013 | 5 | 19.651 | 95.506 | 93.974 | 14.160 | 36.421 | 9518.430 | 534.552 | 19.310 | 527.192 | 18.571 |
| q014 | 9 | 1.060 | ≠ | ≠ | ≠ | 4.173 | 7.735 | 2.259 | 0.204 | 0.946 | 0.177 |
| q015 | 4 | 1.098 | ≠ | ≠ | ≠ | 3.142 | 6.366 | 2.041 | 0.165 | 0.763 | 0.141 |
| q016 | 1 | 1.252 | ≠ | ≠ | ≠ | 2.431 | 6.162 | 1.707 | 0.395 | 0.423 | 0.334 |
| q019 | 7 | 1.453 | ≠ | ≠ | ≠ | ≠ | 9.579 | 2.255 | 0.610 | 0.918 | 0.516 |
| q022 | 1 | 1.151 | 726.248 | 758.221 | 193.897 | 2.334 | 6.555 | 1.702 | 0.589 | 0.537 | 0.458 |
| q023 | 5 | 1.491 | 751.744 | 737.365 | 203.994 | 3.395 | 8.516 | 2.647 | 0.602 | 1.148 | 0.577 |
| q024 | 10 | 0.559 | ≠ | ≠ | ≠ | 2.203 | 5.600 | 0.969 | 0.023 | 0.102 | 0.018 |
