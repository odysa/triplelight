# Wave 22 — HTTP and embedded queries on three generated RDF graphs

TripleLight and Oxigraph returned the same typed answers for **54 of 54**
SELECTs both over HTTP and through their owned Rust APIs. TripleLight had
lower warm medians on 53 of the HTTP queries and all 54 embedded queries.
On the LUBM q10 HTTP request Oxigraph took 0.697 ms and TripleLight 0.704 ms.
A seven-microsecond gap is too small to draw a conclusion from these starts.

[Raw samples and input receipts](../bench/results/vldb-wave22/) ·
[Commands and tool identities](../bench/vldb/engines/README.md) ·
[Embedded Oxigraph driver](../bench/vldb/oxigraph/README.md)

## What changed

The previous development comparisons used small, purpose-built graphs and
in some cases counted rows. This experiment joins the two measurement paths
at an answer check on the actual generated graphs. An engine that returns a
different term cannot win a timing comparison by returning the right row count.

```mermaid
flowchart LR
  subgraph Before
    A[Engine-specific runs] --> B[Separate timing tables]
  end
  subgraph After
    C[Input and query hashes] --> D[Complete HTTP body]
    C --> E[Owned Rust rows]
    C --> F[TripleLight IDs]
    D --> G[Typed answers and sample checks]
    E --> G
    F --> G
    G --> H[Matched mode totals or discrepancy report]
  end
```

## Scope and measurement

* One GCP n2-highmem-4, four vCPUs on two physical cores, 31 GiB RAM,
  Ubuntu 24.04 and a 150 GB SSD persistent disk. All compared engines
  used the same boot. Each ran alone during the timed queries.
* [LUBM](../bench/lubm/) used UBA 1.7 with 100 universities and 13,879,970
  N-Triples lines. [WatDiv](../bench/watdiv/) used v0.6 SF100 with
  10,965,291 lines. [BSBM](../bench/bsbm/) used 28,500 products,
  10,102,032 lines and a captured Explore mix. These are input line counts
  before RDF graph deduplication. The [generation records](../bench/results/vldb-wave22/generation.txt)
  identify generator versions, seeds, input bytes and hashes.
* TripleLight A is `71bb4dfb`, B is `a7be7448`. The executable hashes for both
  modes match the [Wave 15 binaries](../bench/results/vldb-wave15/rankings.json).
  The comparison uses **B throughout**, including where A wins.
  The default four-index disk stores have statistics ready and a 6,144 MiB
  cache target. Four Rayon threads. One new process per start in ABBA order
  for each mode. Each reported number averages the two per-version medians.
* One start per competitor profile. Oxigraph 0.5.14 optimized its store
  before both HTTP and native reads. Jena TDB2/Fuseki 6.4.0 had generated
  statistics. Virtuoso 7.2.18-dev used four query threads. QLever
  `173d20c` and Virtuoso ran in containers. The other engines ran natively.
  See [engine-specific settings](../bench/vldb/engines/README.md#protocol).
* Two warm-ups, then five samples per query per start in sorted filename
  order. No operating system cache flush. The loopback timer covers form
  POST through the last JSON byte. The embedded timer covers parsing,
  planning, execution and collecting owned terms. It excludes open,
  validation, JSON export and destruction. The ID timer leaves the result
  encoded. Only the owned mode is compared across Rust implementations.
* Every distinct wire response is checked outside timing. The embedded
  tools export every distinct process-local fingerprint for verification.
  SHA-256 covers the sorted variable names, bound RDF cells with datatypes
  and language tags, unbound positions and duplicates. The checker sorts
  unordered bags and preserves sequence on the supplied ORDER BY queries.
  It assumes stable ties. No term normalization is applied to the tables.
* QLever **cleared** leaves default cache sizes and explicitly clears the
  cache before each request. **1 MB** also sets `-c 1MB -e 1MB -E 1MB -k 0`.
  Both check zero entries after every clear, outside timing, including
  warm-ups. **Replay** leaves caching enabled on a fresh index and process.
  All 54 recorded post-group cache snapshots had unpinned entries.
  On LUBM q2 the median changed from 106.21 ms cleared to 11.17 ms on
  replay. Compare like profiles when interpreting repeated requests.

The native memory knobs differ, container networking can affect small
queries, and single competitor starts do not quantify run-to-run
uncertainty. The graphs fit in RAM. Repeated queries favor reuse and
the mix contains repeated texts and empty answers. Performance on larger
or real-world graphs, cache pressure, updates and concurrent traffic
needs separate evidence. The [evaluation plan](eval-plan/PLAN.md) calls
for stronger controls. These development results cannot establish a global
ranking.

## Same-mode comparisons

Times are sums of per-query warm medians in milliseconds. Each ratio is the
geometric mean of **peer time divided by TripleLight time** over the suite,
so a slow large result does not dominate the ratio. The last column repeats
this calculation for distinct nonempty queries. The first occurrence of each
query-text hash counts once. LUBM q1 and q10 are byte-identical, as are q14
and q6. WatDiv F1, S3, S4, S5 and S7 are empty. This leaves 12, 15 and 20
queries respectively. The full suite always includes those cases.

| Graph | Peer profile | TL lower | TL ms | Peer ms | Geomean | Distinct nonempty |
|---|---|---:|---:|---:|---:|---:|
| LUBM | QLever cleared | 14/14 | 348.64 | 3355.81 | 11.33× | 11.72× |
| LUBM | QLever 1 MB | 14/14 | 348.64 | 3307.18 | 10.71× | 11.10× |
| LUBM | QLever replay | 14/14 | 348.64 | 2916.66 | 3.93× | 3.76× |
| LUBM | Virtuoso | 14/14 | 348.64 | 28315.73 | 10.02× | 9.61× |
| LUBM | Fuseki + stats | 14/14 | 348.64 | 14442.44 | 21.41× | 20.80× |
| LUBM | Oxigraph HTTP | 13/14 | 348.64 | 19897.81 | 8.27× | 9.19× |
| LUBM | Oxigraph owned | 14/14 | 116.20 | 19294.95 | 24.47× | 26.53× |
| WatDiv | QLever cleared | 20/20 | 57.83 | 2016.92 | 21.46× | 24.55× |
| WatDiv | QLever 1 MB | 20/20 | 57.83 | 2088.33 | 23.01× | 26.90× |
| WatDiv | QLever replay | 20/20 | 57.83 | 1684.17 | 12.31× | 14.62× |
| WatDiv | Virtuoso | 20/20 | 57.83 | 5401.57 | 5.28× | 6.92× |
| WatDiv | Fuseki + stats | 20/20 | 57.83 | 10586.96 | 13.17× | 14.48× |
| WatDiv | Oxigraph HTTP | 20/20 | 57.83 | 42725.71 | 9.46× | 9.28× |
| WatDiv | Oxigraph owned | 20/20 | 31.01 | 42422.31 | 27.88× | 29.50× |
| BSBM | QLever cleared | 7/20 matched | — | — | — | — |
| BSBM | QLever 1 MB | 7/20 matched | — | — | — | — |
| BSBM | QLever replay | 7/20 matched | — | — | — | — |
| BSBM | Virtuoso | 13/20 matched | — | — | — | — |
| BSBM | Fuseki + stats | 20/20 | 31.14 | 3810.41 | 14.71× | 14.71× |
| BSBM | Oxigraph HTTP | 20/20 | 31.14 | 254.64 | 2.51× | 2.51× |
| BSBM | Oxigraph owned | 20/20 | 12.62 | 218.68 | 4.94× | 4.94× |

### Strict answer discrepancies

All BSBM row counts agree. The [diagnostic](../bench/vldb/engines/diagnose.py)
rechecks the separate probe responses against each original timed digest
before editing any term. It checks every cell again after the one indicated
edit. These edits explain the discrepancies and do not enter any timing.

* Virtuoso returned an explicit `xsd:string` on 432 cells in seven queries.
  Omitting it on those cells reconciles the full answers. Both representations
  denote the same literal under [RDF 1.1 §3.3](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal).
* QLever returned `xsd:int` where the reference returned `xsd:integer` on
  328 cells in 13 queries, in all three cache settings. Changing only this
  datatype reconciles all answers. The datatype IRIs differ, so those
  literals are distinct RDF terms even when the numbers agree.

The strict totals for these profiles are withheld. Run
`python3 bench/vldb/engines/diagnose.py bench/results/vldb-wave22` to verify
the probe files and exact list of affected queries.

### Internal comparison

The Wave 15 ranking improvement does not transfer uniformly. B has higher
HTTP and owned totals on LUBM and BSBM and lower totals on WatDiv. Warm
medians in milliseconds, A → B, using the same inputs in each row.

| Graph | HTTP | Owned | IDs |
|---|---:|---:|---:|
| LUBM | 343.61 → 348.64 | 110.22 → 116.20 | 36.46 → 40.12 |
| WatDiv | 63.09 → 57.83 | 34.07 → 31.01 | 15.56 → 15.73 |
| BSBM | 27.49 → 31.14 | 11.15 → 12.62 | 11.46 → 10.82 |

## Per-query results

Times in milliseconds. TL is TripleLight B, QL is QLever and Oxi is
Oxigraph. A ≠ marks a strict mismatch. The [raw files](../bench/results/vldb-wave22/)
include warm-ups, timed samples, term digests and metadata. To recompute a
profile, run the following from the repository root. Substitute any graph
and profile present in that directory.

```sh
raw=bench/results/vldb-wave22
suite=watdiv-sf100
python3 bench/vldb/engines/compare.py "$suite" "$raw/receipt-$suite.json" \
    --reference "$raw/modes-$suite.json" --http "$raw/replay/qlever-replay-$suite.json"
python3 bench/vldb/engines/compare.py "$suite" "$raw/receipt-$suite.json" \
    --reference "$raw/modes-$suite.json" --owned "$raw/ox-embedded-$suite.json" \
    --load-info "$raw/tuned/info-oxigraph-optimized-$suite.json"
```

### LUBM

| Query | Rows | TL HTTP | QL clear | QL 1 MB | QL replay | Virtuoso | Fuseki | Oxi HTTP | TL owned | Oxi owned | TL IDs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q1 | 4 | 0.799 | 6.970 | 5.927 | 2.330 | 1.370 | 12.947 | 1.019 | 0.023 | 0.084 | 0.017 |
| q10 | 4 | 0.704 | 6.369 | 5.642 | 2.032 | 1.301 | 11.992 | 0.697 | 0.021 | 0.079 | 0.020 |
| q11 | 10 | 0.656 | 4.249 | 3.485 | 1.976 | 1.620 | 11.658 | 0.806 | 0.025 | 0.123 | 0.021 |
| q12 | 125 | 1.493 | 10.079 | 9.712 | 3.639 | 6.155 | 20.519 | 5.455 | 0.259 | 4.134 | 0.228 |
| q13 | 265 | 1.280 | 7.474 | 7.535 | 3.687 | 8.939 | 15.651 | 4.516 | 0.213 | 3.217 | 0.076 |
| q14 | 795,970 | 149.861 | 1399.618 | 1388.739 | 1382.045 | 13097.223 | 5854.776 | 3002.396 | 39.102 | 2364.778 | 6.414 |
| q2 | 264 | 9.262 | 106.209 | 108.738 | 11.166 | 260.208 | 1882.516 | 6407.147 | 9.491 | 6848.202 | 7.827 |
| q3 | 6 | 0.500 | 10.412 | 9.924 | 2.358 | 1.571 | 6.967 | 1.031 | 0.018 | 0.102 | 0.021 |
| q4 | 10 | 0.641 | 15.736 | 16.422 | 4.509 | 2.901 | 8.198 | 1.861 | 0.073 | 0.564 | 0.060 |
| q5 | 532 | 0.657 | 10.739 | 10.413 | 3.847 | 11.851 | 15.125 | 8.838 | 0.079 | 7.043 | 0.046 |
| q6 | 795,970 | 150.073 | 1411.398 | 1401.945 | 1385.905 | 13508.808 | 5705.275 | 2933.252 | 39.503 | 2417.635 | 6.612 |
| q7 | 59 | 0.808 | 18.598 | 16.937 | 3.302 | 4.219 | 6.501 | 2.213 | 0.053 | 0.904 | 0.046 |
| q8 | 5,916 | 8.902 | 189.253 | 172.437 | 59.508 | 278.596 | 141.775 | 164.209 | 5.454 | 153.363 | 1.373 |
| q9 | 4,462 | 23.002 | 158.712 | 149.325 | 50.361 | 1130.972 | 748.539 | 7364.366 | 21.885 | 7494.724 | 17.357 |

### WatDiv

| Query | Rows | TL HTTP | QL clear | QL 1 MB | QL replay | Virtuoso | Fuseki | Oxi HTTP | TL owned | Oxi owned | TL IDs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| C1 | 11 | 3.479 | 60.611 | 65.896 | 36.837 | 13.462 | 72.164 | 29.919 | 1.879 | 28.939 | 1.743 |
| C2 | 3 | 5.046 | 124.169 | 134.290 | 81.870 | 26.765 | 265.106 | 784.430 | 3.483 | 813.927 | 3.581 |
| C3 | 400,734 | 33.459 | 1082.512 | 1070.763 | 950.082 | 5278.329 | 10082.468 | 41703.963 | 21.191 | 41377.664 | 6.565 |
| F1 | 0 | 0.707 | 23.587 | 23.344 | 11.785 | 2.547 | 11.846 | 7.522 | 0.155 | 6.716 | 0.160 |
| F2 | 17 | 1.146 | 72.604 | 80.488 | 63.132 | 6.794 | 13.566 | 9.518 | 0.249 | 8.417 | 0.181 |
| F3 | 163 | 1.590 | 28.507 | 31.547 | 14.577 | 20.925 | 15.759 | 14.272 | 0.533 | 12.145 | 0.354 |
| F4 | 8 | 0.771 | 162.851 | 185.192 | 147.500 | 5.171 | 8.405 | 6.146 | 0.169 | 4.930 | 0.153 |
| F5 | 57 | 1.203 | 26.053 | 30.573 | 10.999 | 9.187 | 9.172 | 4.589 | 0.402 | 3.954 | 0.224 |
| L1 | 5 | 0.535 | 9.323 | 11.019 | 4.609 | 2.842 | 5.315 | 1.208 | 0.068 | 0.660 | 0.052 |
| L2 | 16 | 1.067 | 10.068 | 12.564 | 5.745 | 2.616 | 14.037 | 3.786 | 0.305 | 3.606 | 0.269 |
| L3 | 60 | 0.615 | 5.315 | 5.807 | 2.164 | 4.274 | 6.916 | 1.213 | 0.058 | 0.526 | 0.036 |
| L4 | 51 | 0.657 | 7.024 | 7.472 | 4.749 | 4.291 | 7.390 | 4.474 | 0.095 | 3.933 | 0.062 |
| L5 | 32 | 0.673 | 13.530 | 15.244 | 8.617 | 4.266 | 7.432 | 3.904 | 0.105 | 3.642 | 0.082 |
| S1 | 9 | 0.834 | 328.280 | 351.520 | 310.506 | 5.219 | 6.992 | 4.998 | 0.229 | 4.188 | 0.182 |
| S2 | 12 | 0.922 | 8.611 | 8.478 | 3.153 | 2.666 | 5.721 | 3.110 | 0.272 | 2.943 | 0.232 |
| S3 | 0 | 1.449 | 14.170 | 13.343 | 7.699 | 2.102 | 6.571 | 13.308 | 0.616 | 14.085 | 0.692 |
| S4 | 0 | 1.419 | 7.728 | 7.999 | 3.366 | 2.084 | 30.107 | 113.953 | 0.611 | 118.587 | 0.597 |
| S5 | 0 | 0.899 | 13.015 | 13.158 | 8.341 | 1.957 | 6.692 | 8.722 | 0.337 | 7.947 | 0.338 |
| S6 | 21 | 0.881 | 7.719 | 7.855 | 3.159 | 4.032 | 7.485 | 6.042 | 0.225 | 5.451 | 0.204 |
| S7 | 0 | 0.477 | 11.244 | 11.781 | 5.282 | 2.043 | 3.812 | 0.635 | 0.028 | 0.045 | 0.027 |

### BSBM

| Query | Rows | TL HTTP | QL clear | QL 1 MB | QL replay | Virtuoso | Fuseki | Oxi HTTP | TL owned | Oxi owned | TL IDs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q001 | 3 | 1.264 | 21.875 | 19.690 | 6.359 | 3.103 | 17.321 | 2.276 | 0.091 | 1.243 | 0.124 |
| q002 | 16 | 1.210 | ≠ | ≠ | ≠ | ≠ | 22.765 | 2.168 | 0.275 | 0.609 | 0.270 |
| q003 | 13 | 1.171 | ≠ | ≠ | ≠ | ≠ | 14.700 | 2.207 | 0.237 | 0.570 | 0.235 |
| q004 | 1 | 0.849 | 30.946 | 33.357 | 11.561 | 3.180 | 11.425 | 2.942 | 0.140 | 1.722 | 0.175 |
| q005 | 20 | 1.035 | ≠ | ≠ | ≠ | ≠ | 14.546 | 2.083 | 0.308 | 0.696 | 0.298 |
| q006 | 22 | 1.180 | ≠ | ≠ | ≠ | ≠ | 14.402 | 2.409 | 0.345 | 0.819 | 0.312 |
| q007 | 2 | 0.926 | 61.534 | 71.327 | 31.242 | ≠ | 12.912 | 5.048 | 0.189 | 3.098 | 0.221 |
| q008 | 16 | 1.142 | ≠ | ≠ | ≠ | ≠ | 14.407 | 2.054 | 0.280 | 0.715 | 0.261 |
| q009 | 19 | 1.078 | ≠ | ≠ | ≠ | ≠ | 14.095 | 2.013 | 0.290 | 0.656 | 0.269 |
| q010 | 5 | 6.796 | 40.524 | 41.442 | 13.580 | 11.673 | 1625.148 | 119.341 | 5.062 | 114.327 | 4.291 |
| q011 | 3 | 1.020 | ≠ | ≠ | ≠ | 3.378 | 9.019 | 1.255 | 0.116 | 0.480 | 0.101 |
| q012 | 10 | 1.084 | ≠ | ≠ | ≠ | 5.746 | 10.730 | 2.853 | 0.222 | 1.427 | 0.203 |
| q013 | 5 | 5.210 | 43.601 | 42.756 | 13.049 | 9.659 | 1973.878 | 94.540 | 3.920 | 87.876 | 3.018 |
| q014 | 3 | 1.109 | ≠ | ≠ | ≠ | 3.456 | 7.656 | 1.521 | 0.127 | 0.474 | 0.124 |
| q015 | 8 | 1.285 | ≠ | ≠ | ≠ | 5.198 | 8.559 | 2.396 | 0.192 | 0.897 | 0.172 |
| q016 | 4 | 1.139 | ≠ | ≠ | ≠ | 3.491 | 8.815 | 1.936 | 0.195 | 0.548 | 0.171 |
| q019 | 6 | 1.251 | ≠ | ≠ | ≠ | 4.298 | 9.321 | 2.707 | 0.292 | 0.782 | 0.261 |
| q022 | 1 | 0.896 | 328.999 | 332.043 | 188.465 | 2.879 | 9.122 | 2.291 | 0.157 | 0.856 | 0.144 |
| q023 | 3 | 0.922 | 334.630 | 330.755 | 206.830 | 3.202 | 6.987 | 1.869 | 0.153 | 0.803 | 0.148 |
| q024 | 10 | 0.569 | ≠ | ≠ | ≠ | 2.855 | 4.606 | 0.729 | 0.026 | 0.087 | 0.020 |
