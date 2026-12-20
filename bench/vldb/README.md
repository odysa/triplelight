# Reproducing the development measurements

Use a dedicated Linux host and fresh directories. The deterministic workloads in
`workload.py` stress specific operators. The names describe pattern families.
For generator datasets, use [the evaluation scripts](../eval/) and pass a
directory of SELECT queries such as `bench/lubm` or `bench/watdiv` instead.

Use the [WDBench protocol](wdbench/README.md) for independent coverage
checks of 2,658 query patterns on the HDT-derived Wikidata graph. Those
one-shot observations have separate budgets and graph provenance.

Use the [offline SELECT verifier](verify_select.md) for saved responses
that are expensive to materialize in the client. It computes the same
typed digest in bounded memory and leaves the timed drivers unchanged.

## Build, verify and measure over HTTP

Run from the root of a checkout. Save each revision's binary separately. The
example uses the current revision and the synthetic BSBM-like cases.

```sh
cargo build --release --locked --features server --bin triplelight
bin=target/release/triplelight
work=$(mktemp -d)
python3 bench/vldb/workload.py "$work/input"
(cd "$work/input" && wc -l *.nt && sha256sum *.nt)
time "$bin" build-disk "$work/input/bsbm.nt" "$work/base" --build-external
find "$work/base" -type f -printf '%s\n' | awk '{n+=$1} END {print n}'
time "$bin" verify "$work/base"
python3 bench/vldb/run_queries.py synthetic:bsbm "$work/http.json" \
    --binary "$bin" --store "$work/base"
```

Repeat for `lubm` and `watdiv`. Compare the input checksums with
[the receipts](../results/vldb-wave11/inputs.txt). For the format comparison,
build each revision's own store. Alternate A and B three times for verification
and for statistics. Use `serve STORE PORT --disk --cache-mb=6144` for the latter,
record the time in the server's `statistics ready after` message and stop that
server before launching the next. Check old-store reads with the new binary too.

The HTTP driver starts a single server with statistics off by default. Pass
`--stats` to wait for statistics. It times a loopback POST through the final
response byte, including connection setup. It retains two warm-up times, five
timed samples by default, the median of the latter and Linux process peak RSS
so far. Each distinct body is decoded outside timing. The SELECT checker sorts
variable names and compares typed bindings, preserving duplicates and unbound
positions. It keeps row order for the supplied ORDER BY cases, whose sort keys
break ties. It assumes deterministic SELECTs with stable blank node labels.
Queries with nondeterministic results, order ties or blank node renaming need a
different oracle. A digest difference is grounds to investigate the answers.

Wave 11's original format test used an earlier digest on the first warm-up.
It starts SHA-256 with Python's `json.dumps(head["vars"]).encode()`. For each
binding it forms a tuple of bound entries in projection order, each a tuple of
variable, type, value, datatype and xml:lang, with missing suffixes set to the
empty string. It sorts those row tuples and hashes their Python `repr` in UTF-8
followed by a newline each. Compare digests within the same protocol only.

For a **dedicated disposable** QLever server on loopback, substitute
`--qlever http://127.0.0.1:7001/` for the binary and store. The driver clears the
complete QLever result cache and checks that every cache counter is zero before
each request, outside the measured interval. Filesystem caches remain warm.

## Compare HTTP and embedded Rust

[Six fresh starts per arm](blocks.md) measures one warm suite and one timed suite per
process. It supports paired HTTP and owned Rust comparisons, resource controls and
offline checking. The commands below use repeated calls within each process.

[Cross-engine setup and matching](engines/README.md) covers the generated
LUBM, WatDiv and BSBM inputs. The [Oxigraph runner](oxigraph/README.md)
uses the same owned-result protocol. See the [same-host comparison](../../docs/perf-vldb-wave22.md).

Build both executables together on Unix. Run one workload against a bare
`build-disk` base, for example the one prepared above.

```sh
cargo build --release --locked --features server --bin triplelight --example embedded_bench
python3 bench/vldb/modes.py synthetic:bsbm "$work/base" "$work/all.json"
```

Use `--modes http`, `--modes owned`, or `--modes ids` for one mode. By default
the driver runs all three sequentially and requires matching typed answers.
To measure your own requests, replace `synthetic:bsbm` with a directory of
deterministic SELECT `.rq` files and supply the corresponding disk base.
Use a local filesystem with space in `TMPDIR` for a full copy of the base and
one JSON file per distinct answer. The original base stays read-only.

| Mode | Timed work |
|---|---|
| `http` | Loopback SPARQL POST through the final JSON byte, including connection, query evaluation and server-side formatting |
| `owned` | `Database::query` including parsing, planning, execution, materialization of owned RDF terms and a pass over the rows |
| `ids` | `Database::read().query_ids` including parsing, planning, execution and a pass over the returned rows, normally represented as term IDs |

Each application opens once for the suite. Statistics are ready before the
first request. The block cache target is 6144 MiB for each mode. The embedded
driver copies the same base into a disposable database as its first generation.
Both programs use mimalloc on Linux. There is no prepared-query or answer cache.
The driver runs two warm-ups and `--runs 5` timed repetitions per query.
The first two measurements include any column admission work. These are
first requests on a running process with a warm filesystem, not cold disk reads.

The embedded timer stops before hashing, verification, JSON conversion, file
I/O or freeing the result. Each row slice is passed through `black_box`.
`drop_ms` records destruction separately after verification. A process-local
fingerprint avoids repeatedly writing identical results. Each distinct
fingerprint is exported as SPARQL JSON. The Python driver compares row counts
and the same typed SHA-256 digests as the HTTP runner. A mismatch stops the run.

### Compare two revisions

Add `--baseline PATH_TO_A_RELEASE --release PATH_TO_B_RELEASE` to run A, B,
B, A for **each** mode, one process at a time. Both directories need
`triplelight` and `examples/embedded_bench` for a full comparison. If the older
revision predates this benchmark, copy only the Rust example source into its
checkout before building it. Use the same toolchain, hardware and flags.
Each reported number is the mean of the two process medians for a revision.
The output includes the individual timings, executable hashes, per-query
digests, base manifest hash and Linux boot identifier. Compare like modes.

### Column reuse across parameters

The HTTP-only stress run includes alternative query constants in the same
process after the first three queries. Use the three bases from `workload.py`
and a literal `{suite}` in the store path. The default is statistics off.

```sh
python3 bench/vldb/paired.py "$release_a/triplelight" "$release_b/triplelight" \
    "$work/base-{suite}" "$work/reuse.json"
```

Pass `--small` for just the aggregates and variants or `--stats` for the
statistics-enabled server. See [the report](../../docs/perf-vldb-wave12.md)
for admission latency, peak resident memory and per-mode measurements.
