# SP²Bench v1.01 on TripleLight

**The integrated configuration saves 15.84% at one million triples.
Most savings come from the adaptive index encoding.** In isolation,
enabling shared POS changes the format tag and saves zero bytes. With
adaptive encoding active it converts 1,232 of 3,908 POS blocks into
references, saving an additional 72,631 bytes. Ingestion, tail latency
and query memory show trade-offs. Keep these controls experimental.

[Replay, proof of the blank-node comparison and source provenance](../../vldb/sp2/README.md)
cover all 17 variants of Freiburg's [SP²Bench](https://dbis.informatik.uni-freiburg.de/index.php%3Fproject=SP2B%252Fqueries.php.html).
The synthetic DBLP workload includes equality, optional joins,
anti-joins, ordering, slicing and ASK. It provides an independent
system workload without variable-length paths. No CRJ speedup or
billion-scale extrapolation follows from these data.

## Controlled comparisons

Two pinned releases ran on the same boot of a shared Apple M1 Max,
64 GiB, macOS 27.0. The main snapshot is
`3264a0346427baeb207b65ff92efc4a4353affb6`. The integrated research
snapshot is `55fd50c1e349afde8d337f4d089cff0f5493d42e`.
[Controls](../../vldb/sp2/policy.json) enter the build and query
processes separately. All builds force the external four-order builder
with a 128 MiB advisory budget and one loader. The query workers have
one Rayon thread, a 64 MiB cache, a 128 MiB query budget, a 3 s engine
deadline, a 5 s supervisor deadline and a 64 MiB accepted body cap.
Embedded SELECT also has a 500,000-row cap. The largest arm samples
scratch every 10 ms with a 64 MiB stop threshold. No stop was triggered.

The order is main, integrated, integrated, main. Each block builds a
fresh store, verifies it, and runs separate persistent ID, owned and
HTTP workers. The second pair reverses interface and query order.
Each worker executes all variants once, then repeats them. A first pass
has a fresh process after graph-size validation. The OS cache was
neither dropped nor controlled. No pass is a disk-cold measurement.
Timing is exploratory because compilation and other work shared this
host. The two observations per arm expose substantial order variation.

### Storage and ingestion

All quantities show main / integrated. Build rates use actual distinct
triples divided by the median of two builds. RSS covers the builder
process. The last column is the maximum sampled on-disk allocation of
the store directory, including temporary runs and output, at 5 ms
intervals. This may miss peaks between samples.

| Triples | Bytes/triple | Build triples/s | Build peak RSS (MB) | Peak sampled disk (MB) |
|---:|---:|---:|---:|---:|
| 10,303 | 21.2704 / 17.0211 | 42,982 / 96,085 | 9.75 / 10.04 | 0.88 / 0.88 |
| 100,019 | 19.8959 / 16.4616 | 451,887 / 346,427 | 27.75 / 26.71 | 8.13 / 8.13 |
| 1,000,206 | 20.4721 / 17.2302 | 566,122 / 531,888 | 68.78 / 81.22 | 81.25 / 81.25 |

At 10k the first main build took 396 ms and the last 84 ms. At 1M
the integrated median build took 6.4% longer. Its sampled peak exceeded
the final allocated store by 64.00 MB against 60.76 MB for main.
These excesses are lower bounds on space beyond the final allocation.
They cannot separate temporary files from partial final output.

### Answer coverage and independent checks

Across 1,224 primary requests, 944 complete answers matched their
reference, with no mismatch on a completed upstream query. Both arms
have identical status counts and affected queries. Counts below are
**per release**, including every first and repeated attempt.

| Triples | Verified / assigned | Query memory | Timeout | Unexpected result | Verified HTTP / ID / owned |
|---:|---:|---:|---:|---:|---:|
| 10,303 | 180 / 204 | 0 | 0 | 24 | 68 / 56 / 56 |
| 100,019 | 152 / 204 | 24 | 12 | 16 | 56 / 48 / 48 |
| 1,000,206 | 140 / 204 | 36 | 12 | 16 | 52 / 44 / 44 |

At 100k and 1M, Q5a and Q12a hit the query budget and Q6 times out.
At 1M Q4 also hits the budget. Its independently derived output has
2,583,025 distinct pairs and exceeds the embedded row cap. Q5b, which
shares an author identity directly, succeeds at all three scales.
Q5a and Q5b happen to return the same bag on these graphs. Distinct
people can share a name, so substituting Q5b for Q5a would be unsound.

The existing embedded SELECT protocols report `unexpected_result` if
an ASK reaches a Boolean. All these records remain assigned. A separate
native Boolean worker repeated Q12a/b/c on byte-identical snapshots.
Of 72 additional requests, 56 matched and 16 Q12a requests ran out of
query memory. HTTP supplies Boolean results in the primary panel.

ARQ 5.4.0 loaded original Turtle and PyOxigraph 0.5.13 loaded the
expanded N-Triples. Their 10k answers agree throughout. At 100k ARQ
times out on Q4, Q5a and Q7 at 8 s. At 1M ARQ times out on the same
three and PyOxigraph hits its 10 s supervisor deadline on Q4, Q5a and
Q6. These runs establish correctness coverage under different resource
controls. They do not rank engine performance. The graph-derived
checks agree on every overlapping result. Only that calculation
supplies 1M Q4 and Q5a. No TripleLight completion rests solely on it.

Q2 has 141, 2,091 and 32,412 rows beyond the first per year group.
The audit preserves the multiplicity of tied rows and author identity.
Both unsliced Q11 reference checks agree with the page at every scale.
Neither boundary splits a tie in these graphs.

### Repeat-pass latency and throughput

For each surviving query and interface, divide the integrated median
of two repeat-pass observations by the corresponding main median.
The table shows the median of those per-query ratios. Values below
one favor the integrated configuration. Counts in parentheses are
the verified query intersection. [All attempts and individual ratios](cases.csv)
include regressions and the prime passes.

| Triples | ID kernel | Owned terms | HTTP full response | Separate ASK |
|---:|---:|---:|---:|---:|
| 10,303 | 0.961 (14) | 1.058 (14) | 0.864 (17) | 1.195 (3) |
| 100,019 | 0.781 (12) | 0.531 (12) | 0.715 (14) | 1.082 (2) |
| 1,000,206 | 1.241 (11) | 0.994 (11) | 0.933 (13) | 1.144 (2) |

HTTP latency in milliseconds uses nearest ranks over verified individual
repeat observations. Rates divide verified requests by cumulative
request wall time including unsuccessful requests, excluding startup,
verification and gaps between requests. These are serial rates under
the specified replay. Tiny sample tails can be individual observations.

| Triples | p50 (ms) | p95 (ms) | p99 (ms) | Verified/s |
|---:|---:|---:|---:|---:|
| 10,303 | 2.39 / 2.28 | 144.04 / 151.07 | 152.02 / 177.35 | 38.78 / 36.58 |
| 100,019 | 4.54 / 3.48 | 284.40 / 271.48 | 380.89 / 274.16 | 4.08 / 4.19 |
| 1,000,206 | 32.24 / 31.47 | 538.73 / 647.26 | 662.72 / 703.86 | 2.89 / 2.86 |

At 1M, maximum worker RSS in decimal MB was 536.49 / 563.20 for
IDs, 571.10 / 571.67 for owned, and 537.99 / 543.60 for HTTP.
The query budget controls specific allocations. Process RSS also
includes mapped files, output, parser and other memory. [Full distributions
and status counts](summary.json) keep pipe and HTTP clocks separate.

## Post-hoc 1M sensitivity

The repeat-pass ID ratios of 2.080 for Q10 and 1.769 for Q5b motivated
a second experiment. [Focused replay](focus.json) compares main, system
code with empty flags, then cumulatively adds adaptive lanes, POS
sharing, term packing and packed runs. A mirrored pass reverses build
order and the two query policies on every system store. Both policies
use the same on-disk bytes. Each worker cycles through Q5b followed by
Q10 eight times. All 1,188 attempts verified, including the first
cycle of each worker reserved for warmup.

Main / fully integrated median ID times were 77.6 / 73.0 µs for Q10
after Q5b, 46.3 / 45.7 µs for subsequent Q10 calls and 35.4 / 21.4 ms
for Q5b. The main Q5b medians by order were 21.9 and 39.4 ms.
The original slowdowns did not recur in this narrower schedule.
The workload, ordering and host load changed. Both sets of measurements
remain visible and neither establishes a causal latency benefit.

### Exact storage interactions

The [eight-cell factorial](factorial.json) fixes the system source and
varies adaptive encodings (A), POS sharing with a 64-byte call price (S),
and IRI term packing (T). The first four cells come from the cumulative
study. Four additional builds complete the cube and verify Q5b and Q10
under empty query controls. Savings for a set of active features equal
the all-off byte count minus that cell's size. Subtract the savings
already attributed to each proper subset to obtain its interaction.
The resulting terms sum exactly to the total reduction.

| Component | SPO | PSO | POS | OSP | Dictionary | Bytes saved |
|---|---:|---:|---:|---:|---:|---:|
| A | 346,359 | 912,362 | 862,740 | 566,059 | 0 | 2,687,520 |
| S | 0 | 0 | 0 | 0 | 0 | 0 |
| T | 0 | 0 | 0 | 0 | 482,487 | 482,487 |
| A × S | 0 | 0 | 72,631 | 0 | 0 | 72,631 |
| A × T, S × T, A × S × T | 0 | 0 | 0 | 0 | 0 | 0 |

The cumulative byte sequence is 20,476,366 → 17,788,846 → 17,716,215
→ 17,233,728. Packed temporary runs leave the final byte count
unchanged. The manifest stays 170 bytes. A separate independent decoder
rechecked every POS block against each frozen snapshot hash for S
and A × S. Both yield the same SHA-256 over all 1,000,206 ordered
ID triples. S alone writes `RDFPOS01` and uses zero references.
A × S writes `RDFPOS02` with 315,392 referenced rows. Even at 31.5%
row coverage, the incremental saving is 59.0 bytes per referenced
block, 0.35% of the original store. Coverage alone overstates
the incremental opportunity on this workload.

## Targeted counterexamples

A separate equality regression suite found four pre-existing
discrepancy families in both frozen releases. All 37 manually specified
expectations matched both ARQ and PyOxigraph. Each TripleLight release
matched 63 of 89 requests across the three primary interfaces and 9
of 11 in the separate Boolean probe.

* In the mixed graph, the lexical forms `true` and `1` of
  `xsd:boolean` failed to match. Both releases returned two pairs
  instead of three.
* Distinct lexical forms of an unsupported datatype produced a false
  comparison where both references exposed an error to `COALESCE`.
* `NaN = NaN` produced a positive match and true ASK.
* Equal `xsd:dateTime` values at different UTC offsets failed to match
  and produced false ASK.

These cases limit claims about arbitrary FILTER equality. The reported
SP²Bench completions do not establish general SPARQL equivalence.
[Exact discrepancies](summary.json) and their observed signatures
remain pinned to the original binaries. Corrected releases require
new receipts.
