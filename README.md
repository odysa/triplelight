# TripleLight

**An embedded RDF database for analytical SPARQL queries, written in Rust.**

TripleLight runs in your application over an in-memory graph or a durable local store. Use it for
`GROUP BY`, `DISTINCT`, and joins over RDF data. An optional HTTP server exposes the SPARQL protocol.

> **Early development (0.1).** Build from source on Linux or macOS with Rust 1.100.0, as pinned in
> [rust-toolchain.toml](rust-toolchain.toml). APIs and the on-disk format may change.

[Quickstart](#quickstart) · [Embedded APIs](#embedded-apis) · [Indexes and joins](#index-and-join-amplification) · [Benchmarks](#performance) · [Documentation](#learn-more)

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

Try the [same two-edge query in Rust and over HTTP](docs/incidence.md#try-a-page-on-v5)
with a four-triple snapshot. The example compares ordinary execution with opt-in paging.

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
TRIPLELIGHT_HOST=127.0.0.1 ./target/release/triplelight serve example.nt 7878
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

## Index and join amplification

**Index amplification** is the extra space spent keeping the same facts in several orders.
By default, `build-disk` on N-Triples stores four orders and derives two on demand.
`--orders=6` retains all six. Turtle builds always retain six. The experimental
[SEG1 reader](docs/incidence.md#what-the-image-stores) shares one packed relation per
predicate across all six orders. It requires the `incidence` feature and a separately
prepared, immutable default graph.

**Join amplification** is the work spent finding bindings that the client never sees.
For example, a page deep inside a join can discard millions of matches. On eligible
two-edge queries, the [opt-in page operator](docs/incidence.md#which-joins-qualify)
counts whole groups and skips them before expanding the requested bindings.
Try it on a [V5 snapshot](docs/incidence.md#try-a-page-on-v5) without changing the index.
Leave `TL_FACTOR_PAGE` unset for ordinary execution.

### What changed on 1,253,567,798 triples?

| Historical configuration | Bytes/triple including dictionary | First HTTP p50 | Repeat HTTP p50 |
| --- | ---: | ---: | ---: |
| Four-order V5 with suffix checking | 21.10 | 101.37 ms | 14.40 ms |
| SEG1 with weighted selection | 8.85 | 378.41 ms | 6.68 ms |

The [snapshot inventory](bench/results/factor-pages-cross-01/evidence/full/storage.csv)
shows **58.07% less storage**. The [conversion](bench/results/incidence-billion-01/README.md)
started with sorted IDs, so it does not measure RDF ingestion. [Six full scans](bench/results/incidence-six-01/README.md)
of the 8.00 GB numeric image matched four streams byte for byte and two by length and digest.
Holding every predicate in memory raised reader RSS to 8.01 GB.

Both rows use experimental paging on **13 bounded variants of two WDBench joins**.
The segmented reader loads predicates on first use. Across Rust IDs, owned Rust terms and
HTTP, SEG1 with weighted selection reduced repeat time in 76 of 78 paired blocks. Including the first call
with three repeats raised summed API time by 30–37%.

All [2,808 successful responses](bench/results/factor-pages-jena-01/README.md)
matched the checked pages. With paging off, all 78 diagnostics hit the 1 GiB query
memory limit and 624 timed calls went unissued. The [study](docs/factor-pages.md)
separates the cost of changing the index from the cost of changing the operator and
includes [offline checks](docs/factor-pages.md#reproduce-the-evidence).

The [four-way follow-up](docs/factor-pages.md#how-much-does-each-decision-save)
tested the same two page policies on both layouts. In that trial, weighted
selection reduced summed API time within each layout. With both using
weights, SEG1 won the repeat total but lost every comparison that included
the first request and three repeats. Starting a new process for every four
requests reversed the result once startup and shutdown were included.

A [second storage experiment](bench/results/incidence-reversible-01/README.md)
replaced the forward and inverse navigation columns with one reversible sequence
where it saved space. The numeric graph shrank from 8.00 to **5.71 GB** on the
same 1.25 billion triples. Both predicate-first scans matched the reference.
These sizes exclude the dictionary. The HTTP times above use the 8.00 GB image.

How much space does each access order cost? We [wrote and decoded all six](bench/results/incidence-extents-01/README.md)
one at a time on this graph. Their lengths sum to **28.79 numeric bytes per triple**.
Four V5 files use 18.64, PSO and POS alone use 8.31, and SEG1 uses 6.39.
The [rebuild kit](bench/results/incidence-extents-source-01/README.md) includes a tiny six-file snapshot.

Can two orders approach the cost of one? A [block-count layout](bench/results/incidence-coarse-01/README.md)
recovered PSO and POS from **3.84 numeric bytes per triple**, 1.94% above POS
alone. The price showed up in [selective reads](bench/results/incidence-coarse-probes-01/README.md).
Across 1,154 paired probes, its reader requested 22.93× the logical bytes of
SEG1 and touched 1.20× as many distinct 4 KiB pages per request in aggregate.
These are reader counters. The HTTP results below use SEG1.

The same two orders admit different space and read costs. With
[less sampling](bench/results/incidence-strides-01/README.md), the reconstructed stream
saves 96 MB but makes 184 of 192 test probes read more. With a
[192.7 MB directory](bench/results/incidence-inverse-01/README.md), the reader can invert a
local position in at most 14 checked fields. On a separate subset,
[bounded reads](bench/results/incidence-labels-01/README.md) cut requested bytes
74% with no extra storage. Each experiment starts from the same base.

Output limits can save work on queries whose results are too large to deliver.
The [bounded WDBench run](bench/results/incidence-caps-01/README.md) also showed the
risk of counting that work as a speedup. Three sweeps halted. The fourth
finished sooner but spent **more time** on the 1,251 answers common to both builds.

[What does the degree table cost during an HDT load?](bench/results/incidence-joint-intake-01/README.md)
Four builds preserved the dictionary and numeric graph byte for byte.
Adding the table cost 52.56 MB and 7.03 seconds on average. The two
paired slowdowns were 0.90% and 1.25%.

[When can a join use a degree table?](bench/results/incidence-joint-01/README.md)
Grouping 1.25 billion edges by the degrees at their ends gives 3.28 million
occupied pairs. A 6.08 MB auxiliary table answers a family of counts. A
smaller cache suffices for a fixed menu. The experiment measures both the
benefit of grouping and the cost of decoding a denser representation.

[Why a join can read more entries and fewer bytes](bench/results/incidence-page-01/README.md)
Charging whole compressed pages changed the plan for 360 predicates.
It saved 6.39% of requested adjacency bytes against the same reader.
The two timing rounds disagreed about which plan was faster.

[Which adjacency lists does a join need?](bench/results/incidence-margin-01/README.md)
For one three-pattern count, degree information let the engine skip 64.45%
of adjacency entries. The [fixed-probe analysis](bench/results/incidence-price-source-01/README.md)
explains when reading some lists from each direction helps.

[Eight builds of 1.254 billion triples](bench/results/incidence-intake-01/README.md)
separate the cost of the index layout from the cost of passing IDs to the writer.
Piping IDs reduced peak working disk for both writers. Only HELD also finished
sooner with a pipe in both blocks. The fastest individual build used SEG and a file.

Two independent readers agree on the [predicate sets for every subject and object](bench/results/incidence-support-01/README.md).
Of 1.181 billion distinct endpoint–predicate pairs, only 14.03 million
occur on both sides. Combining the two maps by storing differences cost
59.26 MB more in the size model than compressing each side independently.

[Staging inverse lookups](bench/results/incidence-lanes-01/README.md)
reduced total pass time by 35.45% against a distribution-based reader
for a three-edge COUNT. Only two predicates took the staged path.
Forcing staging on the rest made their combined kernel time worse.
The rule was designed on this graph and remains experimental.

[WDBench on the same compressed store](bench/results/incidence-routes-01/README.md)
shows why coverage matters. A route with page checks, domain discovery
and merge joins delivered 961 more answers in embedded mode. Of those
net gains, 951 came from positions the baseline never attempted. On the
596 shared attempts the new settings gained 13 answers and lost three.
Both HTTP and embedded p99 latency rose among common answers.

For a three-edge COUNT, a middle edge can contribute the product of two
degrees. The [compressed join study](bench/results/incidence-packed-01/README.md)
computes these counts directly over 937 million edges. Streaming and
skipping reduced modeled word fetches by 80.5%. The four paired passes
took just 0.9% less time in aggregate. Two large predicates account for
most of the time lost on individual comparisons.

**The smaller store lost coverage on the [full WDBench workload](bench/results/incidence-wd-01/README.md).**
With paging off, SEG1 delivered 1,178 of 2,658 HTTP requests against 1,252 for
four-order V5. All 74 losses hit the client deadline. The embedded SEG1 worker
aborted at request 137, leaving 2,521 requests unissued. This is a separate
experiment from the 13 bounded variants above.

A [syntax analysis](bench/results/incidence-discovery-01/README.md) after the experiment
found all 74 losses in a group of 161 queries. Looking only at predicate
variables and explicit path endpoints would have missed 44 losses.

A [separate 100M-triple test](bench/results/incidence-linux-01/README.md) compared numeric
indexes without dictionaries. Adaptive object stars used 7.07 bytes per triple against
20.76 for four orders and 31.88 for six. They built faster but used more peak memory
during construction and took longer to export the four common orders.

## Performance

[Embedded charts](#embedded-queries) · [HTTP charts](#http-servers) · [Paired and historical charts](#other-comparisons) · [Coverage by engine](#engine-coverage)

The [comparison guide](docs/competitors.md) links the charts to their workloads, answer
checks and exclusions. The billion-triple paging experiment above compares two TripleLight
configurations. The [Oxigraph graph check](bench/results/wd-linux-oxigraph-01/README.md)
found 39,672 fewer triples and stopped before any paired query timings.

[Experiments and replay guides](docs/experimental-evidence.md) separate default builds, opt-in
operators and storage prototypes. Each report identifies its queries, comparison rules and failures.

- [Seven WDBench policies](docs/experimental-evidence.md#seven-direction-policies) ran 2,658 queries
  each over Rust IDs and HTTP on a mapped 1.25-billion-triple graph. All matched the same 1,236
  primary references. Four path queries accounted for most of the time saved.
- In [six later sweeps](docs/experimental-evidence.md#enabling-saturated-crj-across-the-full-corpus),
  enabling CRJ with saturated meeting cut total time on 1,236 primary matches by 10.5% on
  Rust IDs and 11.5% on HTTP. Four queries contributed 89% of each saving. Matched p95 rose
  on both interfaces. Each sweep retained 1,406 incomplete attempts.
- [Two WDBench follow-ups](docs/experimental-evidence.md#how-long-should-a-speculative-join-run)
  measured the cost of abandoning a join and the effect of earlier reads on the next query.
  A shorter attempt kept all 33 reference matches in the selected panel. Warming 45 pages helped
  one path query, but the HTTP session took longer.
- [Seven rotations on ten selected path queries](docs/experimental-evidence.md#ten-selected-path-queries)
  used larger output limits. Each of six opt-in policies matched all 280 attempts. The baseline
  matched 252 and timed out 28 times on one query. [Separate diagnostics](docs/experimental-evidence.md#checking-wdbench-answers-and-traces)
  checked activation and answers. These runs predate the [opt-in prices for shared reads](docs/experimental-evidence.md#opt-in-prices-for-shared-reads).
- In the [12-policy study](bench/results/wd-prices-01/README.md), 5,712 of 5,760 calls matched.
  Stock accounted for [all 48 timeouts](bench/results/wd-prices-01/failures.tsv) on `c2rpqs/143`.
  The primary pair (unit versus subadditive bids) matched all ten queries.
  [Adding /143 to the nine shared queries](bench/results/wd-prices-01/prices.svg) reversed the lead in three of four panels.
  A [separate Jena run](bench/results/wd-arq-01/README.md) matched five of ten on the full
  graph and timed out on five. All ten matched on reduced graphs.
  A [later indexed check](bench/results/wd-saturation-01/answers/README.md)
  verified all ten bags on the full graph, including the five earlier timeouts.
- With [saturation](docs/experimental-evidence.md#capping-the-price-of-reuse),
  embedded Rust ID time on ten path queries was 3.0% higher after eviction and 2.9%
  higher on repeat. The two schedules occupied different physical run positions.
  All 2,560 calls matched their registered references. HTTP changed by less than 0.3%
  and [omitting one query](bench/results/wd-saturation-01/figure/sat8-primary.svg) reversed the sign.
- [Expanded controls](docs/experimental-evidence.md#combined-policies) recovered seven more answers
  per interface in a separate study. Median and p99 rose on the shared matches.
- In [two synthetic merge studies](docs/experimental-evidence.md#skipping-pso-blocks-during-merge-joins),
  skipping blocks on a skewed predicate cut repeated Rust ID time by 35% and 37%.
  Dense repeats slowed on both interfaces. The filter remains opt-in.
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
caches before the first call for each query. Cache settings differed. [Seven queries](bench/results/bsbm-peer-01/horizons.md)
still took less time on Oxigraph over all six calls in both orders and on both interfaces.

<details>
<summary>When do repeated calls repay a slower first call?</summary>

![TripleLight first wins a majority of the 20 cumulative query times at six calls in Rust and four over HTTP in both orders. Adding one Rust opening and result destruction to summed query times gives it the lead from four calls.](bench/results/bsbm-peer-01/horizons.svg)

[See the counts, omissions and clock boundaries](bench/results/bsbm-peer-01/horizons.md).

</details>

### Embedded queries

The [eight embedded workloads](bench/results/embedded-controls-01/README.md) targeted
TripleLight’s opt-in V10 build. Across all systems, 752 of 792 calls matched, 32 differed,
four raised errors and four were blocked. The plots show latency on shared matches.
Six of ten generated labels qualified across two TripleLight APIs, PyOxigraph and
two DuckDB SQL layouts. In a separate comparison using fully materialized Python JSON,
all 74 labels qualified. PyOxigraph had the lower first-call median and TripleLight
the lower repeat median. Each trial scheduled one repeat per label. File pages could
already be cached on the first call. See the [historical builds and timings](docs/competitors.md#embedded-queries).

![TripleLight Rust had the lowest first and repeat medians on six shared labels. On 74 separate Python JSON labels, PyOxigraph had the lower first median and TripleLight the lower repeat median.](docs/site/assets/comparison-embedded.svg)

On [BSBM Explore with owned Rust results](bench/results/bsbm-peer-01/figures/README.md#embedded-rust),
TripleLight had the lower warm median in all 40 comparisons. Oxigraph took less time on
24 first calls and 18 six-call sums. Its peak resident memory was lower in both pairs.
Each TripleLight workload process spent about 70% of its time
[opening the store and waiting for fresh statistics](bench/results/bsbm-peer-01/startup/README.md).
The query clock excludes that wait.

![Owned Rust results on BSBM Explore. TripleLight led on all 40 warm medians. Oxigraph led on 24 first calls and 18 six-call sums and had lower peak worker memory.](bench/results/bsbm-peer-01/figures/explore-owned.svg)

A [later six-block Rust comparison](bench/results/bsbm-peer-02/README.md) measures
reopens with saved statistics. The median Oxigraph to TripleLight worker-time ratio
was 4.542 on all 20 labels. A [rerun without two influential labels](bench/results/bsbm-peer-02/mix.svg)
split the blocks three apiece, with a median ratio of 0.994.

In a [sparse COUNT pilot](docs/competitors.md#sparse-count-with-oxigraph) on 53,375 triples,
the [Rust workers](bench/results/sparse-peer-01/rust-method.md) timed each query through
serialization of the complete JSON response. TripleLight and Oxigraph matched the
reference on [all 120 calls per engine](bench/results/sparse-peer-01/rust-results.md).

### HTTP servers

On [seven small training graphs](bench/results/system-peers-01/README.md), just eight of
[63 cases](docs/competitors.md#http-servers) qualified on all six configurations.
All eight were SELECTs. Over 48 requests per configuration after warmup, the historical
TripleLight candidate had the lowest median and highest single-client service rate.
Oxigraph and Virtuoso had lower p95 and p99. The rate excludes QLever cache clearing.

![HTTP on eight shared cases. The TripleLight candidate had the lowest median among two TripleLight builds, Oxigraph, Jena Fuseki, QLever and Virtuoso. Oxigraph had the lowest p95 and p99.](docs/site/assets/comparison-http.svg)

On [BSBM Explore over loopback HTTP](bench/results/bsbm-peer-01/figures/README.md#loopback-http),
TripleLight had the lower warm median in all 40 comparisons. Oxigraph took less time on
27 first calls and 15 six-call sums. Its highest sampled server memory was lower in
both pairs. Samples after three-call groups can miss peaks.

![Loopback HTTP on BSBM Explore. TripleLight led on all 40 warm medians. Oxigraph led on 27 first calls and 15 six-call sums and had lower sampled server memory maxima.](bench/results/bsbm-peer-01/figures/explore-http.svg)

On a [separate HTTP workload](bench/results/bsbm-peer-01/http/README.md), 60 of 72
calls matched. All 12 Oxigraph Q3 answers differed in numeric spelling, excluding
that query from paired timings for both engines.

The [sparse COUNT pilot](bench/results/sparse-peer-01/sparse-count.svg) compares
TripleLight and Oxigraph separately in HTTP, Python and Rust. Each response contains
one integer. A [graph check](bench/results/sparse-peer-01/README.md#what-each-clock-includes)
preceded the first sweep.

### Other comparisons

The [six-block study](docs/competitors.md#paired-runs-on-larger-graphs) paired TripleLight
with Oxigraph in Rust and with Oxigraph, Jena Fuseki and QLever over HTTP.
Eleven of 12 comparisons qualified across three graphs, giving 1,176 timed request pairs.
QLever differed on 13 of 20 BSBM labels, so the [paired chart](docs/site/assets/comparison-paired.svg)
omits that ratio.

The [return-path comparison](bench/results/path-union-peers-01/README.md)
covers eleven queries on two small synthetic graphs. Its [HTTP and embedded
Rust chart](bench/results/path-union-peers-01/comparison.svg) separates
Oxigraph, stock TripleLight and the same patched engine with adaptive search
off and on. Adaptive search reduced total time in all eight settings. Six
of 88 individual comparisons got slower, all over HTTP.

See the earlier [embedded](docs/site/assets/history-embedded.svg) and [HTTP](docs/site/assets/history-http.svg)
charts for Python, Node.js, Java, RDFS, SHACL and analytical workloads.
The [study notes](docs/competitors.md#earlier-comparisons-and-untimed-checks) explain where
answer rules, hardware or cache settings differ.

### Engine coverage

Oxigraph was the only peer in the paired Rust runs with owned results. The embedded
column also includes language bindings and SQL translations. **Chart** marks the
embedded controls, HTTP controls or six-block study. Other cells mark separate
timings, checks, stopped runs and exclusions. See the [coverage table and sources](docs/competitors.md#coverage-by-interface).

![Embedded and HTTP evidence by system or binding. TripleLight, Oxigraph, DuckDB SQL, Apache Jena and Eclipse RDF4J have timings on both interfaces across separate studies.](docs/site/assets/comparison-coverage.svg)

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
  The experimental [read-only incidence graph](docs/incidence.md) shares
  positions between forward and reverse lookups. For eligible two-edge joins,
  the page operator can skip whole groups of matches before returning a slice.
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
