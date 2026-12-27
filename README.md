# TripleLight

**An embedded RDF database for analytical SPARQL queries, written in Rust.**

TripleLight runs in your application over an in-memory graph or a durable local store. Use it for
`GROUP BY`, `DISTINCT`, and joins over RDF data. An optional HTTP server exposes the SPARQL protocol.

> **Early development (0.1).** Build from source on Linux or macOS with Rust 1.100.0, as pinned in
> [rust-toolchain.toml](rust-toolchain.toml). APIs and the on-disk format may change.

[Quickstart](#quickstart) · [Language bindings](#embedded-apis) · [Benchmarks](#performance) · [Documentation](#learn-more)

## Quickstart

This example builds the CLI, loads one N-Triples statement and returns `true` in SPARQL Results JSON.

```sh
git clone https://github.com/odysa/triplelight.git
cd triplelight
cargo build --release --locked
printf '%s\n' '<urn:alice> <urn:knows> <urn:bob> .' > example.nt
./target/release/triplelight query example.nt 'ASK { <urn:alice> <urn:knows> <urn:bob> }'
```

For repeated reads, build an immutable snapshot in a new directory and check it once.

```sh
./target/release/triplelight build-disk example.nt ./snapshot
./target/release/triplelight verify ./snapshot
./target/release/triplelight query ./snapshot 'SELECT ?who WHERE { ?who <urn:knows> <urn:bob> }' --disk
```

For updates, open a separate store with the [shell](#interactive-sparql-shell) or an embedded API.
A store manages its own snapshots and write-ahead log. See [storage and recovery](docs/persistence.md).

### Embedded APIs

| Language | Start here |
| --- | --- |
| Rust | [Embedded API, persistent stores and bulk loading](docs/embedded/README.md) · [async API on any executor](docs/embedded/README.md#async) |
| Python | [Install from source and query a graph](#python) |
| JavaScript / TypeScript | [Node.js binding](bindings/node/README.md) · [WebAssembly for browsers and other runtimes](bindings/wasm/README.md) |
| C, Go and Java | [C ABI](bindings/c/README.md) · [Go binding](bindings/go/README.md) · [Java binding](bindings/java/README.md) |

### Python

From the repository root, build the binding in a virtual environment with Python 3.9 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'maturin>=1.8,<2'
(cd bindings/python && maturin develop --release)
```

```python
from triplelight import Database

db = Database.in_memory()
db.update("INSERT DATA { <urn:alice> <urn:knows> <urn:bob> }")
for row in db.query("SELECT ?who WHERE { ?who <urn:knows> <urn:bob> }"):
    print(row["who"])
```

An in-memory database is discarded when its last handle is released. Open `Database("example.db")` for
durable local storage. Updates are atomic, persistent updates sync the write-ahead log before returning, and
`db.read()` gives a consistent snapshot across queries. See the [Python binding source and tests](bindings/python).

### Interactive SPARQL shell

Run `./target/release/triplelight` for an in-memory session or pass a directory to create or reopen
a durable store. Choose a new path or an empty directory for creation. If the name matches a
subcommand, use `triplelight shell STORE`.

```text
$ ./target/release/triplelight my-store
sparql> .import example.nt
sparql> SELECT ?s ?p ?o
   ...> WHERE { ?s ?p ?o } LIMIT 5;
sparql> .quit
```

A top-level semicolon ends a statement. Use `.help` for commands, `.open` to change stores,
`.read FILE` to run a script and `.once FILE` to save the next result. The terminal shows up to 40 rows.
For full SELECT results, switch to `.mode tsv`, `.mode csv` or `.mode json`. Piped input defaults to TSV.
Use `-c` for one request, repeat it to run several requests in sequence or pass `-f` for a script.
A multi-operation update passed as a single `-c` request commits atomically.

```sh
./target/release/triplelight my-store -json -c 'SELECT * WHERE { ?s ?p ?o } LIMIT 5'
```

### Optional SPARQL HTTP server

Build with the `server` feature and start a read-only endpoint on the quickstart file.

```sh
cargo build --release --locked --features server
./target/release/triplelight serve example.nt 7878
```

In another terminal, query the default graph.

```sh
curl -fsS http://127.0.0.1:7878/sparql --data-urlencode 'query=SELECT * WHERE { ?s ?p ?o } LIMIT 5'
```

To use a durable store, stop the file server and run the following command. It imports `example.nt`
on first creation. Keep `--disk` when reopening a store created by the embedded API or shell.

```sh
./target/release/triplelight serve-store ./store 7878 --disk --init example.nt
```

- **Updates** are disabled by default. Set a nonempty `TRIPLELIGHT_UPDATE_TOKEN` before starting
  `serve-store` to enable `/update`. Clients send `Authorization: Bearer <token>`. The server uses plain HTTP
  and listens on 127.0.0.1 unless `TRIPLELIGHT_HOST` is set. Use a TLS proxy on untrusted networks.
  `--allow-unauthenticated-updates` works only on loopback and rejects requests with an `Origin` header.
- **Shared reads** work on an existing store. Start `serve-store` with `--read-only` and omit
  `--init`. Several servers can read the same directory while writers are excluded.
- **Query limits** are optional. Set `--query-timeout=SECONDS` and `--query-memory-mb=N` to limit
  execution time and estimated working memory per query. Hitting either limit returns HTTP 503.
  `serve-store` returns HTTP 413 before reading a `/sparql` body declared larger than 16 MiB.
- **Large responses** can use [stream isolation](docs/perf-vldb-wave31.md) with `--isolate-streams`.
  Up to four extra writers can finish eligible JSON responses for slow clients. This can increase
  memory use and latency. A query memory budget keeps writes on query workers.

## Performance

[Experiments and replay guides](docs/experimental-evidence.md) separate default builds, opt-in
operators and storage prototypes. Each report identifies its queries, comparison rules and failures.

- [Seven WDBench policies](docs/experimental-evidence.md#seven-direction-policies) ran 2,658 queries
  each over Rust IDs and HTTP on a mapped 1.25-billion-triple graph. All matched the same 1,236
  primary references. Four path queries accounted for most of the time saved.
- [Seven rotations on ten selected path queries](docs/experimental-evidence.md#ten-selected-path-queries)
  used larger output limits. Each of six opt-in policies matched all 280 attempts. The baseline
  matched 252 and timed out 28 times on one query. [Separate diagnostics](docs/experimental-evidence.md#checking-wdbench-answers-and-traces)
  checked activation and answers. The timings predate the [new pricing rules](docs/experimental-evidence.md#opt-in-prices-for-shared-reads).
- [Expanded controls](docs/experimental-evidence.md#combined-policies) recovered seven more answers
  per interface in a separate study. Median and p99 rose on the shared matches.
- [Grouped SP²Bench variants](bench/vldb/sp2/ordered/README.md) cover eight projections of Q4,
  with 4,192 successful calls linked to typed summaries across two Rust result modes and HTTP.
- [Reader costs on ranked triples](docs/experimental-evidence.md#reader-costs-on-ranked-triples)
  show how faster queries can still cost more overall when construction and opening are included.
- [Earlier benchmark tables](docs/benchmark-overview.md), [methodology](docs/benchmarks.md) and
  [warm QLever comparison](docs/benchmarks-development.md) describe separate sessions.

Compare timings within the same interface and on the same verified answers. Rust ID results can
exclude term decoding. Owned results include conversion, and HTTP measures receipt of the full body.

In the [BSBM Explore study](bench/results/bsbm-peer-01/README.md), TripleLight and Oxigraph
0.5.14 each matched 240 calls per interface across 20 SELECTs and two process pairs.
Warm medians use calls three through six. Count checks and earlier requests can warm
caches before the first call for each query.

<details>
<summary>When do repeated calls repay a slower first call?</summary>

![TripleLight first wins a majority of the 20 cumulative query times at six calls in Rust and four over HTTP in both orders. Including Rust opening and destruction, it leads on total time from four calls.](bench/results/bsbm-peer-01/horizons.svg)

[See the counts, omissions and clock boundaries](bench/results/bsbm-peer-01/horizons.md).

</details>

### Embedded queries

The latency plots for [eight embedded workloads](bench/results/embedded-controls-01/README.md)
use only calls that passed strict checks for every configuration in each group. The first
group compares two TripleLight APIs, PyOxigraph and two DuckDB SQL layouts. The second uses
fully materialized Python JSON. See the [historical builds and timings](docs/competitors.md#embedded-queries).

![Warm latency and strict matches for the five embedded configurations and the separate Python JSON pair](docs/site/assets/comparison-embedded.svg)

On [BSBM Explore with owned Rust results](bench/results/bsbm-peer-01/figures/README.md#embedded-rust),
TripleLight had the lower warm median in all 40 comparisons. Oxigraph took less time on
24 first calls and 18 six-call sums. Its peak resident memory was lower in both pairs.
Each TripleLight workload process spent about 70% of its time
[opening the store and waiting for fresh statistics](bench/results/bsbm-peer-01/startup/README.md).
The query clock excludes that wait.

![BSBM Explore in Rust. First and warm times, six-call ratios and peak memory for TripleLight and Oxigraph.](bench/results/bsbm-peer-01/figures/explore-owned.svg)

### HTTP servers

On [seven small training graphs](bench/results/system-peers-01/README.md), only eight SELECT
cases qualified across all six configurations. The TripleLight candidate had the lowest median
and highest service throughput. Oxigraph and Virtuoso had lower p95 and p99. See
[coverage and exclusions for all 63 cases](docs/competitors.md#http-servers).

![Latency, service requests per second and eligible cases for two TripleLight builds, Oxigraph, Jena Fuseki, QLever and Virtuoso](docs/site/assets/comparison-http.svg)

On [BSBM Explore over loopback HTTP](bench/results/bsbm-peer-01/figures/README.md#loopback-http),
TripleLight had the lower warm median in all 40 comparisons. Oxigraph took less time on
27 first calls and 15 six-call sums. Its highest sampled server memory was lower in
both pairs. Samples after three-call groups can miss peaks.

![BSBM Explore over HTTP. First and warm response times, six-call ratios and sampled server memory for TripleLight and Oxigraph.](bench/results/bsbm-peer-01/figures/explore-http.svg)

An [earlier six-block study](docs/competitors.md#paired-runs-on-larger-graphs) paired engines
on three graphs in Rust and over HTTP. The [coverage diagram](docs/competitors.md#coverage-by-interface)
shows which engines have timings, correctness checks or incomplete runs for each interface.

See the earlier [embedded](docs/site/assets/history-embedded.svg) and [HTTP](docs/site/assets/history-http.svg)
charts for Python, Node.js, Java, RDFS, SHACL and analytical workloads.
The [study notes](docs/competitors.md#earlier-comparisons-and-untimed-checks) explain where
answer rules, hardware or cache settings differ.

## Features

- **Supported SPARQL 1.1 queries** include SELECT, ASK, CONSTRUCT, DESCRIBE, property paths, OPTIONAL, UNION, MINUS,
  FILTER, EXISTS, subqueries, VALUES, BIND, GROUP BY with all standard aggregates, ORDER BY and LIMIT/OFFSET.
  Updates include `INSERT DATA`, `DELETE DATA` and `DELETE/INSERT WHERE`.
- **Named graphs** work through the shell and embedded APIs. Use `GRAPH`, `FROM` and `FROM NAMED`
  in queries, `GRAPH`, `WITH` and `USING` in updates, and `CREATE`, `DROP`, `CLEAR`, `ADD`, `MOVE` and
  `COPY` for graph management. A request's operations apply in order and commit together.
  Load named graphs from N-Quads (`.nq`) or TriG (`.trig`).
- **Storage** uses 64-bit term IDs, checksummed blocks, snapshot reads, group commit and compaction.
  N-Triples disk builds store four orders and derive the other two by default. Use `--orders=6` to
  store all six. Turtle disk builds always store six.
  [Alternative encodings and shared index blocks](docs/persistence.md#experimental-index-builds)
  are opt-in.
- **Query execution** uses index counts, [statistics](docs/optimizer.md), bind and leapfrog joins,
  filter pushdown, hash aggregation and top-k selection. The experimental paths for
  [grouped counts over ordered strings](docs/optimizer.md#grouped-counts-over-ordered-strings) and
  [competitive reachability joins](docs/optimizer.md#competitive-reachability-joins) are off by default.
- **Conformance checks** require the [352 named SPARQL 1.1 query tests](ci/w3c_floor.json)
  to pass in the full CI suite. See [current limits](#current-limits).

### Other supported features

Functions include hashes, `NOW`, `RAND`, `UUID`, `STRUUID`, `BNODE()` and
[`BNODE(string)`](tests/query/exec/term_extensions.rs). Equal string labels refer to the same
blank node within one solution occurrence.
The C, Go and Java bindings support Arrow C streams. Embedded disk stores can
[reuse saved optimizer statistics](docs/startup36-persisted-stats/README.md).

### Optional RDFS entailment and SHACL validation

Default builds include both features. Use `--entailment=rdfs` or Rust's `Entailment::Rdfs` for
[RDFS queries](docs/rdfs-jena-lubm1-v1/README.md). Run `triplelight validate <data> <shapes>` for
[SHACL validation](docs/shacl.md). For an RDFS-only CLI, run
`cargo build --release --no-default-features --features rdfs`.
See [extensions](docs/extensions.md) for Rust registration and custom builds.

### RDF 1.2 and SPARQL 1.2 (drafts, behind a build feature)

The optional `rdf-12` feature tracks RDF 1.2 Concepts (Candidate Recommendation Draft, 2026-11-16),
SPARQL 1.2 Query (Working Draft, 2026-11-19), Query Results JSON (2026-11-19), Query Results CSV and TSV (2026-11-16), N-Triples 1.2
(2026-11-22) and Turtle 1.2 (2026-11-11). It adds triple terms (`<<( s p o )>>`) and literals with a base
direction (`"x"@en--ltr`).

- **JSON** represents a triple term as `{"type":"triple","value":{"subject":…,"predicate":…,"object":…}}`
  and a base direction with `"its:dir"`. Owned SELECT results announce `"version":"1.2"` when they contain
  a 1.2 term. ID-based JSON can announce 1.2 for any SELECT on a snapshot containing 1.2 terms.
- **Bindings** expose Python `Triple` and `Literal.direction`, Node RDF/JS `Quad` in the default graph
  and `direction`, Java `Term.Triple` and `Literal.direction`, Go `Triple` and `Direction`, and C
  `TL_TERM_TRIPLE` and a direction byte. Arrow uses a `triple` kind with the Turtle-form value and
  appends direction to the language tag (`en--ltr`), which is lossy.

A build without `rdf-12` refuses to open a store marked as containing 1.2 terms.
Full 1.2 conformance remains unverified.

### CSV and TSV results

Request `text/csv` or `text/tab-separated-values` in the HTTP `Accept` header for SELECT.
Among supported types, the highest positive `q` wins, with ties going to the earlier entry.
The server ignores wildcards and falls back to SPARQL JSON. ASK and graph results keep their own formats.

### Current limits

- The HTTP query endpoint serves the default graph. Use an embedded API or the shell for named-graph
  queries. Federated `SERVICE` is unsupported. SPARQL `LOAD` requires a caller-supplied resolver through
  [Rust's `Database::update_with_loader`](docs/embedded/README.md#loading-and-updating-data).
- Named graphs in N-Quads and TriG require IRI names. Empty TriG blocks create no graph.
- Integer arithmetic uses signed 64-bit values. Decimals allow a 96-bit coefficient and up to 28 fractional
  digits. Overflow and decimal underflow are expression errors. Non-terminating decimal division rounds
  to fit. Numerical behavior can differ from other SPARQL implementations.
- Embedded queries materialize results before writing JSON or Arrow batches. HTTP can stream a large
  single-pattern JSON scan under [specific conditions](DESIGN.md#query-processing).
- Opening a store for writing takes an exclusive lock, even with HTTP updates disabled.

## Learn more

- [Engine comparisons and qualification checks](docs/competitors.md#coverage-by-interface)
- [Experiment ledger](docs/vldb/experiments.md) and [research roadmap](docs/vldb/roadmap.md)
- [Historical technical report](docs/report/technical-report.md)
- [Architecture](DESIGN.md) and [design rationale](docs/design/first-principles.md)
- [Persistence and disk formats](docs/persistence.md)
- [Query optimizer](docs/optimizer.md)
- [Explain a query](docs/explain.md)
- [Match words in RDF literals](docs/text-search.md)
- [Documentation](docs/)

## License

TripleLight is licensed under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for incorporated code.
