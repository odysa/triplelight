# Paired loopback comparisons with Fuseki, Oxigraph or Virtuoso

[http_compare.py](http_compare.py) alternates one TripleLight release with
Apache Jena Fuseki 5.4.0, the [native Oxigraph 0.5.14 CLI](#native-oxigraph-control)
or [native Virtuoso 7.2.17](#native-virtuoso-control)
on a single host. The primary suites are
`bsbm` and `bi11`, the same three synthetic BI requests at 9,207,080 and
101,277,080 triples. They measure synthetic workload shapes. The other six
[source manifests](SOURCES.md) can use the same client with their own fixed
SELECTs. Each suite is a separate experiment. Embedded API measurements
have a different boundary.

## Local run with Fuseki

Use Python 3.12+ on Linux or macOS, a JDK (the local check used OpenJDK 21),
a release directory containing `triplelight`, and a prepared `DATA` directory
as described in [SOURCES.md](SOURCES.md). Set `RELEASE` to that directory
of binaries, `REV` to its full source commit and `WORK` to an absolute scratch
directory. The runner records the declared commit and hashes the executable
it actually launches. Use `--arm main` for an unmodified baseline binary.
The default arm requires support for the stratified index and source values.

Use the existing [Maven dependencies](../yago_http/pom.xml) with a populated
local cache. The classpath also needs Fuseki and Jetty. The smaller
oracle-only classpath is insufficient. The ordered 86-JAR SHA-256 matches
the [YAGO peer control](../yago_http/local_engines.py). It hashes the
concatenated binary SHA-256 digests of each JAR in classpath order.

```sh
set -eu
study=bench/vldb/value_study
mkdir -p "$WORK"
mvn -o -q -f bench/vldb/yago_http/pom.xml dependency:build-classpath \
    "-Dmdep.outputFile=$WORK/fuseki.cp"
for suite in bsbm bi11
do
    output="$WORK/$suite-http"
    python3 -B "$study/http_compare.py" "$suite" "$output" \
        --data "$DATA" --release "$RELEASE" --commit "$REV" \
        --arm stratified-source --classpath "$WORK/fuseki.cp" \
        --threads 4 --memory 4096 --heap-mib 14336 --trials 2 --warm 4
    python3 -B "$study/http_audit.py" "$output" --pack "$output.json.gz"
    python3 -B "$study/http_audit.py" "$output.json.gz"
done
```

Use a new output directory per run. Files may include private paths in local
diagnostic logs. The packed receipt contains the plan and per-start records,
excluding the logs and raw JSON files. To exercise the schedule and failure
checks with no services or datasets, run
`python3 -B -m unittest discover -s bench/vldb/value_study -p test_http_compare.py`.

## Native Oxigraph control

Use the official `oxigraph` executable from [oxigraph-cli 0.5.14](https://crates.io/crates/oxigraph-cli/0.5.14).
The following local build uses the [existing comparison recipe](../oxigraph/README.md)
with the published lockfile, bundled RocksDB, C++20 and libclang. The crate
declares Rust 1.87 or later. To use a fully populated crate cache offline, add
`--offline` to the installation command. The published CLI source archive
has SHA-256 `b1197e8ca52cba698380f29e1f26e791cc6d966285801725e4602d516c1c8dc6`.
Its included `Cargo.lock` has SHA-256
`4921c017bc4cdef2258e785e9789b2696e009a2f0613d48c8ac5f964d58db9f8`.

```sh
cargo install --locked --version '=0.5.14' --no-default-features \
    --root "$WORK/cli" oxigraph-cli
OXIGRAPH="$WORK/cli/bin/oxigraph"
"$OXIGRAPH" --version
```

Use the same prepared `DATA`, `RELEASE`, `REV` and `WORK` as above. The Jena
reference answers remain mandatory. This arm opens the saved answers without
starting Java. Point `--oxigraph` directly at a trusted native binary. The
runner checks its version and records its SHA-256. Those checks alone cannot
attest to compiler flags, provenance or the linked libraries.

```sh
set -eu
study=bench/vldb/value_study
for suite in bsbm bi11
do
    output="$WORK/$suite-oxigraph"
    python3 -B "$study/http_compare.py" "$suite" "$output" \
        --data "$DATA" --release "$RELEASE" --commit "$REV" \
        --arm stratified-source --oxigraph "$OXIGRAPH" \
        --threads 4 --memory 4096 --trials 2 --warm 4
    python3 -B "$study/http_audit.py" "$output" --pack "$output.json.gz"
done
```

The peer uses strict `load --location DB --file SUITE.nt` followed by
`optimize --location DB` and verifies the RocksDB manifest pointer. Each
writer has a separate process deadline. Build time includes both stages and
build RSS is the larger process peak. Only after both writers exit does the
unmodified `serve-read-only` command open the store on `127.0.0.1` with
`--timeout-s 180`. Its `/query` route handles form POSTs directly.
`RAYON_NUM_THREADS` does not cap the CLI's own bulk-loader pool or RocksDB
workers. The CLI receives no JVM heap setting. Leave disk space for
compaction. Keep runs using different binary hashes separate.

## Native Virtuoso control

Use an isolated host with native `virtuoso-t` 7.2.17, the matching `isql`
in the same directory and `lsof` on the path. Both native executable hashes
and release strings enter the receipt. This control is distinct from the
older containerized 7.2.18-dev measurements. Do not start a system service
or point the runner at an existing database.

First exercise the private loader and HTTP endpoint on two triples. This
manual check starts and stops real processes and needs no benchmark input.
The configuration and receipt tests below it use mocks only.

```sh
study=bench/vldb/value_study
VIRTUOSO=/opt/homebrew/opt/virtuoso/bin/virtuoso-t
python3 -B "$study/smoke_virtuoso.py" "$VIRTUOSO"
python3 -B -m unittest discover -s "$study" -p 'test_http*.py'
```

The initial two-triple smoke on native 7.2.17.3243-pthreads loaded both
triples but received HTTP 406 for a JSON-only `Accept` header. Virtuoso
offered only `text/html` for `/sparql`, even with the JSON format in the
URL. The Virtuoso profile now sends
`Accept: application/sparql-results+json, text/html;q=0.1` and retains
`format=application/sparql-results+json`. The repeated smoke verified both
ordered IRIs in the JSON body. The server can label that body as HTML.
An actual HTML page fails JSON validation. Each query still uses one
request per call, with no negotiation retry. Other engines retain the
JSON-only header.

For a single captured suite, set the `DATA`, `RELEASE`, `REV` and `WORK`
variables as above. Use a new output directory.

```sh
suite=watdiv-sf100
out="$WORK/$suite-virtuoso"
python3 -B "$study/http_compare.py" "$suite" "$out" \
    --data "$DATA" --release "$RELEASE" --commit "$REV" \
    --arm stratified-source --virtuoso "$VIRTUOSO" \
    --threads 4 --memory 4096 --trials 2 --warm 4 --timeout 3600
python3 -B "$study/http_audit.py" "$out" --pack "$out.json.gz"
```

The adapter generates three private configurations under a fresh working
directory. It copies the verified input into an isolated import directory
and replaces both built-in passwords with random values before enabling
listeners. Only the bulk loader needs a short-lived local DBA connection.
The native utilities accept ephemeral passwords as command arguments,
which can be visible to local process observers. Use a dedicated host.
The runner saves neither passwords nor command lines in the receipt.

The loader accepts only loopback SQL, checks the built-in anonymous
SPARQL account's SELECT and UPDATE roles, loads the named graph
`http://bench/SUITE` with four workers by default, checkpoints and verifies
the graph count against Jena. The HTTP process starts after the loader
exits, with both SQL sockets disabled. It serves a fresh loopback port
with an empty web root and uses the named graph as `default-graph-uri`.
The controller checks for exactly one expected TCP listener owned by the
child before issuing any request. No accounts or grants are added.

The profile uses 1,000,000 buffers, 750,000 dirty buffers, 4G of query
memory and a configured row limit of 2,000,000. `--threads` applies to
loader workers and threads per query. A configured limit alone cannot
establish a complete response. All answers still pass through the strict
ARQ check. The HTTP query limit is 180 seconds. The build deadline covers
the input copy, offline initialization, loading, graph check and shutdown.
The receipt separates copy time, records the larger supervisor or child
peak RSS, and counts logical store bytes after removing the staged input.
Budget room for this copy as well as temporary files, logs and the growing
database. The 100M BSBM input alone adds about 24.4 GiB of staging.

## Measurement boundary

* Before the schedule, the runner checks graph bytes, SHA-256 and line count,
  query order and text, Jena graph size, response lengths and typed answers.
  The [reference](ArqAnswers.java) and Fuseki use the same Jena version.
  Agreement with ARQ is therefore a consistency check for Fuseki.
* Every start builds a fresh store and launches one server. TripleLight goes
  first in even-numbered trials starting at zero. The order reverses on odd
  trials. The runner removes each store before building the next. Plan for
  scratch capacity beyond the graph size, especially for the large phased
  TDB2 load. The default 1,800-second deadline applies to each build and
  TripleLight verification process separately.
* TripleLight uses the existing four-order builder, verification, statistics
  and a 6,144 MiB serving cache. Fuseki uses `tdb2.tdbloader --loader=phased`
  and stock read-only `FusekiMainCmd --localhost --tdb2`. The receipt captures
  any loader-produced `stats.opt` digest. No separate statistics command runs.
  Readiness uses a TCP connection without a warm-up query for Fuseki and Oxigraph. Virtuoso checks listener
  ownership before use. TripleLight also
  waits for its statistics-ready message.
* Both arms share the [same HTTP client](clients.py). Every call posts a
  form-encoded query on loopback, asks for SPARQL JSON and reads the response
  to EOF. Timing starts before opening the request and ends after the drain.
  Validation and hashing happen outside the interval. The socket timeout is
  180 seconds per blocking operation. Fuseki also sets a 180-second query
  timeout. This is not a common wall-clock deadline.
* Each of two passes visits queries in fixed order with `(warm + 2) / 2`
  consecutive calls per query. The summary separates the first call for that
  query, its second call and the remaining warm calls. A first call can
  benefit from earlier queries, the fresh build and a warm OS cache.
* The report keeps every planned call in `attempts` and `outcomes`. With
  default settings each BI arm has 36 calls across two starts. A load or
  startup failure blocks that start. A timeout blocks all later calls on that
  server. Wrong typed or ordered answers retain evidence and fail the strict
  comparison. The latency and throughput fields use completed calls only.
  Inspect the per-query outcome counts before comparing them. An incomplete
  schedule fails the audit.
* Build RSS uses the foreground child's Unix resource accounting. Server RSS
  is sampled after request groups via macOS `ps` or Linux `/proc`. Thread
  settings control the Rayon pool and Java active processor count. JVM heap,
  native build and cache budgets are engine-specific. There is no hard CPU or
  memory isolation, page-cache eviction or concurrent-load control.

## Captured WatDiv, LUBM and BSBM requests

The four upstream-generated graphs use 74 saved requests from the repository.
The BSBM sets contain 20 Explore SELECTs each with scale-specific parameters.
WatDiv has 20 basic template instances, including seven empty results.
LUBM's 14 queries use concrete classes without inference. This is a comparison
of these captures under the same HTTP schedule. It does not implement an
official test-driver mix or entailment benchmark.

Prepare the four inputs in one `DATA` directory using [SOURCES.md](SOURCES.md)
or mount an existing verified directory read-only. Use the same local classpath
and release as above for Fuseki. For Oxigraph choose a fresh panel directory, use
`--oxigraph "$OXIGRAPH"` in place of `--classpath "$WORK/fuseki.cp"` and omit
`--heap-mib 14336`. For Virtuoso use `--virtuoso "$VIRTUOSO"` instead of
the classpath and heap options. Keep a separate panel for each peer.
Run the four schedules serially on one boot with a fresh
output directory. The largest saved LUBM result exceeds 100 MB and is parsed
in full by the client. Allow additional client memory outside the JVM heap.

```sh
set -eu
study=bench/vldb/value_study
panel="$WORK/captured"
mkdir "$panel"
for suite in watdiv-sf100 lubm100 bsbm-pc28500 bsbm100m
do
    python3 -B "$study/http_compare.py" "$suite" "$panel/$suite" \
        --data "$DATA" --release "$RELEASE" --commit "$REV" \
        --arm stratified-source --classpath "$WORK/fuseki.cp" \
        --threads 4 --memory 4096 --heap-mib 14336 --trials 2 --warm 4
    python3 -B "$study/http_audit.py" "$panel/$suite" \
        --pack "$panel/$suite.json.gz" > "$panel/$suite.summary.json"
done
python3 -B "$study/http_captures.py" "$panel"/*.json.gz > "$panel/comparison.json"
```

[http_captures.py](http_captures.py) rechecks all four receipts against
the manifests and the typed outcome rules. It rejects duplicate or missing
suites, different controls and overlapping schedules. With these settings
each arm has 888 planned calls, including second calls and blocked slots.
The report retains every query's expected row count and outcomes.
`paired_ms` lists each trial's first call and median warm time for both
arms, in trial order. It is null if any call for that query failed or
differed from the reference on either arm. No timing comparison substitutes
a faster subset of successful calls. BSBM ordering ties can cause a strict
mismatch even for legal SPARQL results. Use the per-suite receipts and the
saved mismatches when diagnosing them.
