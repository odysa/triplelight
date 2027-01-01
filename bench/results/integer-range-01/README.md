# Embedded canonical integer range counts

This opt-in experiment isolates dictionary omission from execution over POS
(predicate, object, subject). It changes neither the disk format nor default
query options. Use an immutable `IntegerSnapshot` and enable
`Options::numeric_range_pushdown`. The regular range and count options must
also remain enabled.

## Exactness

Let R be the complete sorted POS tail for p in the default graph. Split it
at the first tag at least INLINE_INT and the first tag greater than INLINE_INT.
The middle slice C contains only the core codec's canonical xsd:integer
spellings in [-2^59, 2^59). Their IDs increase in integer order. The other two
slices E retain full term identity. An empty E proves purity for this snapshot
without a separate predicate bitmap. Membership checks use OSP so a syntactically
encodable query term absent from the graph does not acquire a stored ID.
Nested RDF 1.2 triple terms are rejected at construction to avoid aliases.

The only accepted algebra is a terminal ungrouped COUNT(*) over a single
`?s <p> ?o` with distinct variables and an object-only FILTER. Each conjunct
compares the object to an encodable integer constant with =, <, <=, > or >=.
Reversing operands reverses the bound. Binary searches intersect the
corresponding intervals inside C. Their final length counts precisely the
passing canonical triples, including distinct subjects of the same object.
The full expression is deterministic and constant on each equal-object run
in E. Apply the ordinary effective boolean value once to each run and add
its length on success. This retains numeric promotion and expression errors.
The disjoint slices exhaust R, and the snapshot deduplicates triples before
indexing. No Cartesian product or per-match buffer is required.

For k comparisons, D distinct residual objects and N rows, the canonical
search takes O((k+1) log(N+1)) ID comparisons. Each residual run uses at
most O(log(N+1)) ID comparisons plus one ordinary evaluation of the filter.
High residual density or costly lexical parsing can dominate. The output
ID and one reusable residual binding are charged to the operator budget.
These charges exclude parser, dictionary, expression temporaries, scratch
terms and process memory. The general evaluator handles unsupported algebra,
views, mixed comparisons in the query bounds and predicates without C.

## Reproduction

Run from the repository root on macOS. Each process builds an in-memory
graph of 100,000 distinct subjects with one unique integer per subject.
Every stride-th spelling gets a leading plus, starting at zero. Zero stride
disables exceptions. Each of nine queries moves a half-open interval of
length 50,000 by one. Check its serialized typed answer against the arithmetic
cardinality. The first query is separate from eight warm measurements.
The query timer covers parsing through decoded answers, excluding TSV checking.
Build time includes synthetic RDF construction and all six sorted indexes.
Peak RSS covers the whole process. No disk store, HTTP, cold page-cache
experiment, real-data comparison or cross-engine claim is implied.

```sh
cargo test --locked -p triplelight-storage --lib memory::integers
cargo build --locked --release -p triplelight-storage --example integer_range
bash bench/results/integer-range-01/run.sh /tmp/integer-new
python3 bench/results/integer-range-01/report.py /tmp/integer-new
```

The eight CSV fields are layout, triples, stride, round, build ns, query ns,
peak operator reservation bytes and verified answer. The report prints stride,
layout, build ms, median warm µs, first-query reservation bytes and peak RSS
MiB. Arena uses the normal store and evaluator. Inline changes only storage.
Split additionally enables the interval route.
