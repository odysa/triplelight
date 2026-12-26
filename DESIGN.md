# TripleLight architecture

TripleLight is an embedded RDF database for analytical SPARQL on one machine. Applications
open a directory or an in-memory database and run queries in process. The optional HTTP
server wraps the same executor. See [experiments and replay guides](docs/experimental-evidence.md)
for measured results and [the embedded API](docs/embedded/README.md) for usage.

## Crates

| Crate | Role |
|---|---|
| `triplelight-rdf` | RDF term types (IRIs, blank nodes, literals, variables, triples, quads) and their text parser. Ported from `oxrdf` 0.3.5. |
| `triplelight-iri` | IRI validation and relative-reference resolution, matching `oxiri`. |
| `triplelight-core` | Term IDs and permutations (`model`), the `Snapshot`/`Dictionary` traits the engine is written against (`storage`), and the N-Triples/N-Quads and Turtle/TriG parsers. |
| `triplelight-sparql` | SPARQL 1.1 query and update parser and algebra. |
| `triplelight-plan` | Statistics (characteristic sets, predicate counts, sketches) and join-order search. |
| `triplelight-exec` | Joins, filters, aggregation, property paths and result serialization. |
| `triplelight-rdfs` | Query-time RDFS entailment. |
| `triplelight-shacl` | SHACL Core validation. |
| `triplelight-storage` | The in-memory snapshot, the on-disk snapshot and its builders, the write-ahead log, overlays and compaction. |
| `triplelight` (root) | The embedded API (`embedded`, `async_embedded`), the CLI and the optional SPARQL HTTP server. |

The language bindings (`bindings/python`, `node`, `wasm`, `c`, `go`, `java`) wrap the embedded
API. WebAssembly runs in memory. The native bindings can also open persistent stores on Unix.

Differential tests compare parsing and term handling with `oxttl`, `oxiri` and `oxrdf`.
These crates are development dependencies. See [third-party notices](THIRD_PARTY_NOTICES.md).

## Terms and IDs

Every term has a 64-bit [`TermId`](crates/triplelight-core/src/model.rs). Four high bits
distinguish dictionary terms, inline representations, update deltas and query scratch terms.
The in-memory store can encode a plain string of up to seven bytes directly in its ID.
Disk bases from `RDFSNAP4` through `RDFSNAP7` use one front-coded dictionary in ID order.
Within a dictionary kind, IDs follow term-text order. Operators can join and group on IDs,
decoding terms when a filter, a string function or the output requires them.

Stored IDs belong to their snapshot. Computed terms belong to the query's scratch table.
The [ordered value-ID primitives](crates/triplelight-core/src/value_id.rs) cover selected
literal spellings. The default disk writer continues to use dictionary IDs.

## Storage

An immutable **base snapshot** holds sorted, compressed and checksummed blocks. Decoded
blocks share a cache budget. The default external N-Triples build stores SPO, PSO, POS and
OSP. Here S, P and O mean subject, predicate and object. It derives SOP and OPS with the
same row order as stored indexes. `--orders=6` keeps all six. Named graphs add matching
graph-first quad orders and a catalog. A base holding RDF 1.2 terms uses `RDFSNAP7`.

A writable **store** adds a log and an in-memory overlay of committed changes. Group
commit batches log records and syncs them before acknowledgement. Readers pin a base and
an overlay generation. Compaction builds a new base with the same order set and switches
the active generation atomically. Existing readers keep their old view.

`triplelight build-disk` writes a standalone snapshot. The default N-Triples path uses
external sorting, even for a small input. Small six-order builds can use an in-memory
writer. `triplelight verify` checks the standalone base, including checksums, agreement
across kept orders, ID resolution, dictionary and catalog invariants. See
[persistence and disk formats](docs/persistence.md) for recovery and
[experimental indexes](docs/persistence.md#experimental-index-builds).

## Query processing

1. **Parse** SPARQL into an algebra (`triplelight-sparql`). Unsupported operations such as `SERVICE` return an error.
2. **Encode** constants through the dictionary. An absent constant in a mandatory triple
   pattern makes that pattern empty.
3. **Order joins.** The executor normally uses exact index-prefix counts on sampled bindings
   and favors connected patterns. Cost-based planning can replace the greedy order when
   statistics are available, a pattern has two to seven triples, its input is a single
   unbound row in the default context and estimated greedy work reaches 100,000. The
   planner uses characteristic sets, predicate counts, subset dynamic programming and a
   cost-based variable order for trie joins. Embedded disk stores reuse validated statistics
   for the active generation or schedule a background scan. Each read checks the base
   identity and overlay size before using those statistics.
4. **Execute** on IDs with leapfrog triejoin for eligible cycles, bind joins, filter pushdown,
   hash aggregation, top-k for `ORDER BY ... LIMIT` and index-count shortcuts. The embedded
   dataset API supports `GRAPH`, `FROM` and `FROM NAMED`. The HTTP query handler uses the
   default graph.
5. **Return results.** Embedded callers can request owned terms, snapshot IDs or JSON.
   The writer can decode a materialized answer in windows. The C, Go and Java bindings
   also expose Arrow batches. HTTP supports JSON and explicit CSV or TSV requests for SELECT.

For large SELECT responses, the [HTTP JSON adapter](crates/triplelight-exec/src/results.rs)
can also [project one index scan incrementally](crates/triplelight-exec/src/bgp/scan.rs).
This requires a simple projection of one triple pattern with no repeated variables,
filters or result modifiers, under simple entailment. A query deadline or memory budget
disables this path. Clients should check both status and response completeness because
a late storage failure can interrupt a body after headers were sent.

The [optimizer guide](docs/optimizer.md) covers plan selection and opt-in execution paths.

## Correctness

- Full CI requires [352 named cases](ci/w3c_floor.json) from the pinned W3C SPARQL 1.1 query suite.
- Each benchmark declares its own reference and answer rules. See
  [comparing answers and time](docs/experimental-evidence.md#comparing-answers-and-time)
  for exact term checks, timing boundaries and missing references.
- Storage tests cover [older formats and corruption](crates/triplelight-storage/src/disk_snapshot/verification_tests.rs),
  [crash recovery](crates/triplelight-storage/src/store/fault_tests.rs) and
  [read-only opens](crates/triplelight-storage/src/store/read_only_tests.rs).

## Known limits

- Disk builds need scratch space. The [build comparison](docs/build-compare-orders-v1/README.md)
  observed peaks around 1.7 to 2.1 times input size for its workloads. Measure your own data.
- A store permits either one writer or multiple processes with shared read-only locks.
- Integer and decimal arithmetic have [fixed precision limits](README.md#current-limits).
- SPARQL `LOAD` requires a source resolver through the embedded Rust API.
  `SERVICE` and blank-node graph names are unsupported.

The original design plan (v0) is preserved in git history.
