# One relation, six orders

Can a single edge representation supply all six orders fast enough to
improve query time and total space together? A decoder that can eventually
write a sorted file has answered only the functional part. The cost of
producing that order belongs to the query, including the first seek and
any rows discarded before it.

## Experiment boundary

The comparison is for an immutable RDF graph. Blank nodes and other terms
use the same dictionary within a trial. Index tests operate on opaque
unsigned IDs, including zero and the maximum 64-bit ID. They do not infer
SPARQL value equality from ID equality. Named graphs, updates, recovery,
parser equivalence and expression errors require separate engine tests.

```mermaid
flowchart LR
  subgraph Prior["Before · separate paths"]
    S[Sorted IDs] --> P[Independent orders]
    S --> M[Shared frames]
    P --> H[Native probes]
    M --> H
    U[New representation] --> T[Private tests]
  end
  subgraph Current["After · common measurement"]
    D[Same ID rows] --> I[Native or experimental index]
    I --> B[Image and size breakdown]
    B --> O[Reopen]
    O --> V[Ordered visit, count, seek]
    O --> J[Direct or buffered intersection]
    J --> A[Triangle witnesses and COUNT]
    R[Independent sorted row oracle] --> E[Check ordered outputs and stops]
    V --> E
    A --> E
    V --> W[Reads, decode, buffering and sorts]
    J --> W
  end
```

The [relation interface](../../bench/vldb/unified/contract.rs) takes SPO-sorted
rows with duplicates. The stored graph is a **set**. Every emitted row
has fields S, P, O even when ordered by another key. An order is a
permutation of field numbers. An exact prefix fixes its first zero to
three coordinates. The next coordinate uses a half-open interval with
an optional upper bound, so a range can include the largest ID without
overflow. Equal endpoints describe an empty interval. A full prefix
uses no range. The first callback returning false ends delivery.

| Logical operation | Witness or answer |
| --- | --- |
| Exact membership and pattern scan | Seek a full SPO key or bind all fixed fields before free ones |
| Ordered range, count, seek | Unique ordered rows, exact cardinality, first key at or above the lower bound |
| Forward, reverse, predicates for a pair | Last coordinate of SPO, OPS, SOP respectively |
| Intersection and intersection count | Distinct common last IDs from two possibly different orders, or their count |
| Three-way join | For a fixed subject and three predicates, enumerate every pair `(x,y)` satisfying `s-p-x`, `x-q-y` and `s-r-y` in order |
| Aggregate | Sum common-neighbor counts over all first-hop witnesses using a 128-bit accumulator |

The [join](../../bench/vldb/unified/operations.rs) retains the first-hop
list and charges it. Different witnesses for the same projected `y`
contribute separately. A default intersection buffers its left posting
and advances the other in order. Native implementations may avoid either
materialization. Report this choice per operation. Count-only kernels
are compared with the same count query on every arm. Unsupported forms,
wrong rows, resource refusals and timeouts stay in the denominator.

## Controls and accounting

| Arm | Meaning |
| --- | --- |
| A | Native production layout, including its real open path in the attached-store run |
| B | Independent compressed permutations in the engine |
| C | Current sharing policy in the engine |
| D | Succinct navigation over a canonical relation |
| E | Adaptive bidirectional relation |
| F | Factorization of repeated neighborhoods |
| G | Any subsequent hybrid with a frozen selection rule |
| one, cyclic, six | Codec-matched independent-order controls, separate from A–G |

The [controls](../../bench/vldb/unified/permutations.rs) store SPO alone,
SPO/POS/OSP, or all six orders. Each run has a full key and byte offset
every 128 rows. Other keys encode the first changed field, its unsigned
delta and the remaining absolute fields with variable-length integers.
A direct seek binary searches page starts and decodes from the preceding
restart. For `n` rows, page size `b` and `k` delivered rows its work is
`O(log(1 + n/b) + b + k)`. For a missing order choose the longest usable
bound prefix, breaking ties in favor of an available next field, then
filter and sort. For `r` candidates visited and `m` matching keys add
`O(r + m log(1 + m))` time and `O(m)` temporary rows. This intentionally
simple fallback can make a one-row seek buffer an entire posting. These
controls establish the cost of a particular implementation. They cannot
lower-bound all single-copy designs.

Every serialized byte goes into payload, navigation, extra payload copies
or framing. The controls classify restart keys as part of their run's
data and offsets as navigation. Account for padding, remappings, selectors,
repair keys and any dictionaries used only by the representation. Report
the shared term dictionary and store metadata once outside that breakdown.
Use the number of distinct triples as denominator. A projected total with
a reused dictionary is an estimate until a complete store is measured.

The controls charge 24 logical bytes for a page-key comparison, 32 per
visited restart and the consumed bytes of delta streams. The work record
also counts decoded triples, rows or positions submitted to sorting and
cumulative scratch appends. Other representations must document their own
rule. A byte inspected twice counts twice. A missing meter is unknown.
Use OS counters separately for page faults, disk traffic, CPU, peak RSS
and temporary files. Include rehydration time and memory for a loader
that constructs a second in-memory form. Report build from ID input
separately from ingestion of RDF through dictionary coding and sorting.

## Differential checks

Run from the repository root with the pinned Rust compiler.

```sh
cd bench/vldb/unified
tmp=$(mktemp -d)
rustc --edition=2021 --test -O -Dwarnings checks.rs -o "$tmp/ordered-checks"
"$tmp/ordered-checks"
python3 -B -m unittest test_graphs
```

Each codec control sees all 256 subsets of a two-ID cube and six
adversarial fixtures with 127–129 and 255–257 rows. The input repeats
every row. The [oracle](../../bench/vldb/unified/verify.rs) compares the
built and reopened structures with the original row set, including empty
cases, sparse IDs, absent keys, early stops, mixed-order intersections,
triangle multiplicity and exact byte counts. A 4,096-row reverse seek
exposes hidden buffering. There are separate format and truncation checks
for these controls. This is a trusted-image benchmark interface.

## Additional graph workloads

Use [the projection tool](../../bench/vldb/unified/graphs.py) with a fresh
output path. To work offline pass the pinned source file with `--source`.
The tool checks the digest before projection and records counts per
predicate and an output checksum. It preserves duplicate input lines.

```sh
python3 -B graphs.py ontology "$tmp/ontology"
python3 -B graphs.py citations "$tmp/citations"
```

* [Gene Ontology, August 2026 release](https://release.geneontology.org/2026-08-05/index.html)
  supplies an explicit hierarchy and four relation labels. The projection
  emits 71,496 input rows from term stanzas. It excludes metadata, implied
  edges and typedefs. It is a directed structural benchmark without
  ontology reasoning. Credit the [Gene Ontology Consortium](https://geneontology.org/docs/go-citation-policy/)
  when reusing the data.
* [SNAP high-energy physics citations](https://snap.stanford.edu/data/cit-HepTh.html)
  supply 352,807 input rows and one predicate. Preserve direction. This
  tests how much a constant predicate favors endpoint-based designs.
* [SNAP Stanford links](https://snap.stanford.edu/data/web-Stanford.html)
  provide a separate graph for evaluation after policies freeze. Its
  input checksum is pinned. The projection unit tests use generated data.

These graphs complement the multi-predicate WDBench workload. They cannot
establish a billion-row footprint, ingestion throughput, a latency win or
SPARQL conformance. For each scale show the storage, ingestion, peak
memory and query frontier with failed arms visible. Compare only runs
with the same rows, dictionary, resource caps, cache protocol and answer
contract. Report training separately from held-out graphs.
