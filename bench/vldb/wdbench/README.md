# WDBench coverage on an immutable HDT-derived base

This protocol measures how many complete answers TripleLight returns under
fixed budgets. It runs one observation per query per mode. Use a separate
repeated-run design for performance rankings.

The [seven-policy comparison](../../results/wd-directions-01/README.md) shows
response times and every failure for the embedded Rust and HTTP interfaces.
The [replay guide](../../results/wd-directions-01/replay.md) covers all 37,212 requests.
A [separate seven-block study](../../results/wd-rotations-01/README.md) repeats ten path
queries with larger response caps and fresh processes for both cache conditions.
The [six-switch diagnostic](../../results/wd-switches-01/README.md) tests which
settings recovered answers on eleven previously selected memory refusals.
The [metered chain follow-up](../../results/wd-paid-01/README.md) records all
44 assignments per interface plus two 30-query gates. Attaching the chain to
the existing query budget recovered two answers in both planner settings.

[Build the derived base from the pinned HDT](../hdt/README.md) and keep the
import and deep verification receipts with the query evidence.

## Scope and provenance

The input is the [Zenodo HDT release](https://doi.org/10.5281/zenodo.13741626)
with 1,253,567,798 triples. The [registered A3 plan](../../../docs/eval-plan/PLAN.md)
uses the Figshare graph, whose [loader](../../eval/datasets.sh) checks
1,257,169,959 source lines. [Wave 49](../../../docs/perf-vldb-wave49.md)
matched every decoded source row against the original HDT and accounted for
3,602,161 repetitions. This establishes set equality in the original HDT
field representation. Keep the derived measurements separate because they
use the substitutions below. The harness checks the triple
count and records the base manifest hash. Retain the import receipt separately
to substantiate provenance and graph identity.

The original HDT contains 54 object IRIs rejected by the RDF parser and
one literal with an invalid language tag. The candidate graph is
`derived-55-v1`. [The mapping](variant.json) names all 55 one-based HDT
object IDs including the shared prefix. The language-tagged literal keeps
its lexical form with private tag `x-wdbench`. Each malformed IRI maps to
the reserved prefix followed by its base-ten object ID. Check the source
hash, substitution counts and absence of collisions during conversion.
Record the resulting snapshot hash. No substitution is made in an answer.

By default the Java worker queries the original graph. Its comparisons
to the derived graph have `cross_variant=true` in the candidate receipt.
These are diagnostics only. Report every mismatch, including those
caused by the mapping. Agreement on a query does not prove graph
equivalence. For verification of the derived base, [query the same
variant in Java](#verify-the-derived-graph). The two receipts must
identify the same source and mapping hashes.

The [upstream query revision](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab)
is pinned by commit and five SHA-256 checksums. The upstream README attributes
the two BGP sets and property paths to Wikidata query logs. We make no such
attribution for the other two categories.

| Category | Cases |
|---|---:|
| `single_bgps` | 280 |
| `multiple_bgps` | 681 |
| `opts` | 498 |
| `paths` | 660 |
| `c2rpqs` | 539 |
| Total | 2,658 |

The gate takes the six smallest SHA-256 values per category. Hash the ASCII
category, a slash, and the original one-based decimal ID with no leading
zeros or newline. Run the selected cases in ascending hash order. Report
the gate and full corpus separately. Neither selection depends on an answer.

## Freeze the inputs

Use a private directory outside the repository. These commands download
only the five small pattern files. Do not publish them or the generated
SELECTs. Keep any reference engine's query logs private as well.

```sh
w=bench/vldb/wdbench
work=$(mktemp -d)
src="$work/source"
mkdir -p "$src/Queries"
rev=6767ee2612ad0cde510c3e2791f4ad7acf7794ab
for name in single_bgps multiple_bgps opts paths c2rpqs
do
    curl --fail --location --max-filesize 200000 \
        "https://raw.githubusercontent.com/MillenniumDB/WDBench/$rev/Queries/$name.txt" \
        -o "$src/Queries/$name.txt"
done
python3 "$w/prepare.py" "$src" "$work/gate.json" --suite gate
python3 "$w/prepare.py" "$src" "$work/full.json" --suite full
sha256sum "$work/gate.json" "$work/full.json"
```

Expected manifest SHA-256 values in that order are
`3a1a1a09571d6b3e4a863e248e21a55375d9b730fa86074139b74acd5a9d891a`
and `29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e`.
Preparation preserves every byte after the first comma except the line
ending. The wrapper adds `SELECT * WHERE { ` and ` }`. An unordered
`LIMIT` could select different valid subsets, so no LIMIT is added.

## Build and run

Run on Linux from the root of the same checkout. The standalone Rust driver
has its own lockfile. Both arms open the same bare disk base read-only with
statistics disabled. Set `store` to the importer output containing `MANIFEST`.

```sh
cargo build --release --locked --features server --bin triplelight --target-dir "$work/build"
cargo build --release --locked --manifest-path "$w/Cargo.toml" --target-dir "$work/build"
http="$work/build/release/triplelight"
ids="$work/build/release/wdbench-ids"

RAYON_NUM_THREADS=4 python3 "$w/run.py" "$src" "$store" "$work/gate-run" \
    --suite gate --http "$http" --ids "$ids" \
    --cache-mb 6144 --memory-mb 1024 --timeout 60 --grace 2 \
    --max-rows 100000 --max-bytes 33554432
```

Use `--suite full` and a fresh output directory for the full protocol.
Either mode can also run alone. Run one mode at a time on an idle host.
Preserve the commands, hardware configuration, toolchain, source revisions
and import receipt with the results.

Each mode keeps one process alive across cases. The startup count check
is untimed. The engine deadline applies to execution. A second wall
deadline includes transfer and allows `--grace` extra seconds. The process
is replaced after a stalled exchange, a transport error or an abandoned
HTTP body. Check `start` in the samples for cache resets. The filesystem
cache may be warm. Memory settings are MiB. The engine budget covers
tracked working memory. Allow separate space for caches, result buffers,
JSON parsing and spills under `TMPDIR`. The output budgets bound accepted
answers. Other memory use can exceed these budgets. An answer with exactly the row cap can pass
because the engine was asked for every match.

| Field | Interpretation |
|---|---|
| `http_ns` | New loopback connection, POST, query execution and complete SPARQL JSON body through the final read |
| `ids_ns` | Embedded Rust `exec::query_with` over `DiskSnapshot`, including parsing, planning, evaluation and visiting the result ID slices |
| `wall_ns` | Supervisor exchange, including the Rust worker's subsequent typed export and pipe transfer in ID mode |

The embedded ID arm excludes owned RDF term materialization. Every accepted ID
answer is exported through the bounded JSON writer after the ID timer stops.
Only complete answers have a typed digest. Exclude failed and oversized
observations from successful latency measurements and show their counts.

### Owned result worker

The standalone `wdbench-owned` binary runs `exec::query_with` with
`raw_ids: false` against the same immutable `DiskSnapshot`. It accepts
only `QueryResult::Solutions` and visits every owned row, including
zero-width solutions. Enable the separate benchmark feature explicitly.

```sh
w=bench/vldb/wdbench
cargo build --release --locked --manifest-path "$w/Cargo.toml" --features owned --bin wdbench-owned
cargo test --locked --manifest-path "$w/Cargo.toml" --features owned --bin wdbench-owned
python3 -B -m unittest discover -s "$w" -p test_protocol.py
```

```mermaid
flowchart LR
    subgraph Before
        A[SELECT] --> B[Embedded IDs and ID clock]
        B --> C[Typed ID export]
    end
    subgraph After
        D[Worker supervisor] --> B
        D --> E[Owned terms and owned clock]
        E --> F[Owned JSON export]
        C --> G[Complete typed bag checks]
        F --> G
    end
```

Use `worker.session("owned", binary, args)` from a benchmark driver.
The mandatory `owned-v1` argument distinguishes the worker on startup.
The legacy `run.py` command still accepts its original two modes.
`owned_ns` includes parsing, planning, evaluation, decoding RDF terms
and visiting each result slice. `owned_rows` counts the returned rows.
The timer stops before JSON validation and serialization. `wall_ns` also
covers serialization and pipe transfer. The byte ceiling bounds the
accepted body. The public owned serializer allocates its complete string
after the row check. An isolated worker's cgroup covers that allocation.
A cap failure emits the count with no partial body. It provides no typed
answer. Do not pool these measurements with `ids_ns` or `http_ns`.

The [three-interface campaign](result-interfaces.md) runs separately
pinned owned, ID and HTTP workers on a shared frozen schedule. Use it for
mirrored policy comparisons, cache pairs and single-pass coverage.

### Optional Linux worker isolation

Use the [delegated cgroup v2 protocol](cgroup.md) to limit each HTTP
server or Rust ID worker and its descendants. Pass both
`--cgroup-parent DIR` and `--cgroup-memory-mb N` to `run.py`. Keep this
whole-worker limit separate from the query budget, cache and answer caps.
The controller and answer checker stay outside the worker cgroup.

## Verification and receipts

`receipt.json` records inputs, hashes and budgets. `samples.jsonl` is flushed
after every request. `coverage.json` counts every selected case per mode,
overall and by category. It includes requests left unattempted by a clean
interruption. No query text, bindings or engine error messages are retained.
An engine timeout, client timeout, memory limit, row or byte overflow,
unsupported feature, storage failure, malformed result and transport failure
remain distinct. The primary protocol marks blank-node answers
`unsupported_bnode` because labels alone cannot establish identity across
systems.

The HTTP client requires one explicit body length or a complete chunked
transfer ending in a zero chunk and an empty trailer section. These are
the two forms emitted by the local server. A valid JSON prefix with
incomplete HTTP framing is a transport error, even when only whitespace
is missing. No compression, chunk extensions or trailers are accepted.

The checker validates the projected names and typed cells, then calls
[`run_queries.canonical(body, False)`](../run_queries.py) outside timing.
It compares unordered bags, preserving duplicates, unbound positions, types,
lexical forms and language tags. Empty bindings count even for projections
with zero variables. HTTP and Rust share an engine. Their agreement is a
consistency check. A complete answer is `unverified` until checked against
an independent reference.

For external verification, pass `--private-rq "$work/rq"` to preparation.
Run the exact bytes on an independently verified engine over the same
graph. Add `dataset` set to `10.5281/zenodo.13741626`, `hdt_sha256`,
`graph_variant`, `mapping_sha256` for a derived base, and an `answers`
object to a copy of the preparation manifest. Each answer key is its
`category/id`, with the two-element value returned by `canonical` for a
complete SPARQL JSON response. Omit unavailable answers. Freeze that file
before evaluation and pass `--reference FILE`. Supply the engine version,
graph receipt and provenance separately. The older evaluation driver's
normalized hashes use a different definition.

A mismatch returns exit code 1. With `--require-complete`, any incomplete
case also returns 2 when no mismatch occurred. When a reference is supplied
this flag requires all reference answers to match. The default permits
incomplete coverage so a timeout does not suppress the remaining cases.

For a separate untimed check of large answers, use the [capped spool
protocol](spool.md). It replays the frozen suite or all row and byte
overflows from specified primary runs. Keep those receipts separate.

## Independent answers from Apache Jena

Set `hdt` to the uncompressed source HDT. The reference worker uses
[HDT-Jena 3.0.10](https://central.sonatype.com/artifact/org.rdfhdt/hdt-jena/3.0.10)
with Apache Jena ARQ 4.3.2 to query that file directly. It does not use the
TripleLight importer, parser, planner or executor. Use a fresh private build
directory, Maven and JDK 17 or 21. Resolve dependencies once before the run.
The following steps use Maven Central for the build. Execution is local.

```sh
tool="$work/jena"
mkdir -p "$tool/lib" "$tool/classes"
mvn -B -ntp -f "$w/jena/pom.xml" -Dmaven.repo.local="$tool/m2" \
    -Dmaven.artifact.threads=2 \
    org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies \
    -DincludeScope=runtime -DoutputDirectory="$tool/lib"
javac --release 17 -cp "$tool/lib/*" -d "$tool/classes" "$w/jena/"*.java

python3 "$w/reference.py" "$src" "$hdt" "$work/jena-gate" \
    --tool "$tool" --suite gate --heap-mb 1536 --timeout 60 --grace 2 \
    --max-rows 100000 --max-bytes 33554432
python3 "$w/run.py" "$src" "$store" "$work/cross-variant-gate" \
    --http "$http" --ids "$ids" --suite gate \
    --reference "$work/jena-gate/reference.json"
```

For the full run, select `--suite full` on both commands and use fresh
output directories. Keep `java -version` with the run metadata. Before
querying, the reference runner verifies the [Zenodo](https://zenodo.org/records/13741626)
file checksum and records a SHA-256. Each fresh worker verifies
1,253,567,798 triples and 92,498,623 subjects. `mapHDT` opens the file
read-only and creates no index. Reverse lookups may require linear scans.
Budget for timeouts on the real graph.

One JVM processes cases in manifest order with two active processors.
`--heap-mb` caps Java heap only. Allow memory for mapped pages, JVM native
allocations and a Python process parsing one response at a time. `jena_ns`
covers parsing, execution, consumption and SPARQL JSON serialization.
Use this arm for validation. The results include first-use overhead and
Jena uses different JSON whitespace, so the same byte budget can reject
different answers. A wall deadline covers the exchange. A stuck or exited
JVM produces a failed observation and is replaced for the next query.

`reference.json` includes artifact hashes, graph identity, budgets,
coverage and typed digests for complete answers. `samples.jsonl` retains
each attempt. No failed, interrupted or oversized answer enters the
reference. `--require-complete` makes missing answers fail the command.
Preserve all mismatches for analysis. A disagreement alone cannot identify
which engine is correct. In particular, check discrepancies on nullable
path sequences against the [SPARQL path semantics](https://www.w3.org/TR/sparql11-query/#propertypaths)
when a term occurs only as a predicate or is absent from the graph.

### Optional reverse index

The native HDT FOQ index accelerates predicate and reverse lookups.
Generate it once on a filesystem with ample scratch space, then reuse it
for each suite. Keep the data and index immutable. The explicit builder
writes exclusively inside a new output directory. The reference reader
never creates or repairs an index. It rechecks the source and index
SHA-256 values once per invocation, outside the query timings.

```sh
python3 "$w/hdt.py" "$hdt" "$work/foq" --tool "$tool" --heap-mb 1536 \
    --chunk-kib 65536 --build-timeout 21600
python3 "$w/reference.py" "$src" "$hdt" "$work/indexed-gate" \
    --tool "$tool" --suite gate --index "$work/foq" --heap-mb 1536 \
    --timeout 60 --grace 2 --max-rows 100000 --max-bytes 33554432
```

The builder uses the 3.0.10 disk-sort implementation with one sort worker,
32-way merging, and disk-backed sequences. A chunk limits the logical
input size using 24 bytes per tuple. JVM object overhead is additional.
The build timeout covers the Java process, including a fresh index open.
Keep `receipt.json` and `reverse.foq` together. The index contains data
and belongs in private storage.

For capacity planning allow roughly 45 GiB free in addition to the source
and TripleLight files. This estimate comes from the encoding. During a
merge the signed deltas for a triple position, object ID and predicate
ID occupy up to five, five and three bytes respectively for this graph
with 8,604 predicates. Two copies of all runs could take about 31 GiB
before filesystem and buffer overhead. The serialized index has two
bitmaps, one offset per triple, one offset per distinct subject-predicate
pair and one count per predicate. With up to 31 bits per offset, allow
about 9.4 GiB after the build. Measure actual space on the target machine.

### Check sensitivity to the object mapping

The [mapping sensitivity audit](sensitivity.md) classifies patterns using
the affected predicates and two independent parsers. This structural
check leaves typed answer coverage and graph-variant labels unchanged.

### Verify the derived graph

Use the explicit FOQ index and pass the exact [mapping](variant.json)
to the reference driver. Keep the original results in a separate
directory. Set `--suite full` on both commands to run all 2,658 cases.

```sh
python3 "$w/reference.py" "$src" "$hdt" "$work/derived-gate" \
    --tool "$tool" --index "$work/foq" --variant "$w/variant.json" \
    --suite gate --heap-mb 1536 --timeout 60 --grace 2 \
    --max-rows 100000 --max-bytes 33554432
python3 "$w/run.py" "$src" "$store" "$work/checked-derived-gate" \
    --http "$http" --ids "$ids" --suite gate \
    --reference "$work/derived-gate/reference.json"
```

[HdtVariant](jena/HdtVariant.java) presents a read-only dictionary
to HDT-Jena. Both graph lookups and optimized numeric joins use that
dictionary. Object lookup accepts each replacement and hides its original
spelling. Decoding an affected object ID produces the replacement before
ARQ evaluates joins, filters and paths. The original HDT and index remain
unchanged. The reference driver never opens a TripleLight store.

For the Zenodo graph, the driver pins the mapping SHA-256 and checks
the source checksum and triple count. At startup each JVM verifies
that the 55 object IDs are distinct, outside the shared range and
recoverable from the source dictionary. It checks the old tag and
rejects replacement strings present in any dictionary role. It then
enumerates all affected reverse hits and verifies 56 distinct triples
by forward lookup. Keep the importer's full collision audit as separate
evidence. The Java checks cover the named entries and their incidences.

Check `graph_variant=derived-55-v1`, `mapping_sha256`, `mapped_terms=55`
and `mapped_triples=56` in the reference and `cross_variant=false` in
the candidate receipt. Compare complete typed bags only. The fixture
tests independently materialize a converted graph and check every triple,
constant lookups, shared bindings, joins, OPTIONAL and property paths.

### Public comparison receipts

Use the [offline audit](audit.md) to check campaign completeness, create
public packs without query text or host data and compare full or gate
answers by graph, mode and mapping sensitivity.

### Separate blank-node diagnostic

Add `--isolated-bnodes` to **both** the reference and candidate commands
above, using fresh output directories. Keep these observations separate
from primary coverage. The two receipts must agree on
`blank_node_check=isolated-v1`. Preserve the graph variant, suite and
budgets. Answer checking remains outside the query timer.

The diagnostic accepts a bag only when each row contains at most one
distinct blank node. The same node can occupy several columns and occur
in many rows. For each node the checker sorts its incident rows after
erasing only the blank label. The resulting multiset retains the bound
columns, all other typed values and duplicates. Sort nodes by these
multisets and assign fresh labels by rank before computing the usual
typed bag digest. Tied nodes are interchangeable because their row
multisets are identical and no row links two nodes. This gives a
bijection between corresponding blank nodes across matching answers.

Each newly checkable sample records `blank_nodes`. A row containing two
distinct nodes makes the whole answer `unsupported_bnode`. Partial
results never acquire a digest. The offline tests compare small bags
against exhaustive relabelings and run the same graph with different
blank labels through both Java modes, HTTP and embedded Rust.

## Offline tests

The fixtures use invented patterns and tiny local graphs. The tests
require no network or WDBench files once the dependencies are available.
Use `--fixture-triples N` only for explicitly labelled checks on small
test stores. Build the server and timed ID binary as above, and compile
all Java sources. The following commands also enable the optional
[untimed exporter](spool.md) and its tests.

```sh
cargo build --locked --release --manifest-path "$w/Cargo.toml" --target-dir "$work/build" \
    --features spool --bin wdbench-export
cargo test --locked --release --manifest-path "$w/Cargo.toml" --target-dir "$work/build" --features spool
python3 bench/vldb/test_verify_select.py -v
WDBENCH_HTTP="$http" WDBENCH_IDS="$ids" WDBENCH_REFERENCE="$tool" \
    WDBENCH_EXPORT="$work/build/release/wdbench-export" python3 -m unittest discover -s "$w" -v
```

Run [the delegated Linux checks](cgroup.md#temporary-service-example)
separately. They require an empty cgroup v2 delegation, the HTTP and
timed ID binaries, and a writable scratch directory allowing execution.
Verify that all eight cgroup tests pass without skips.
