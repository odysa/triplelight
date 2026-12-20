# Oxigraph embedded SELECT benchmark

Compare this driver with the `owned` mode in [modes.py](../modes.py). Both
processes keep complete results in memory and visit every row. The comparator
is its own Cargo workspace with a committed lockfile. TripleLight does not link
to Oxigraph.

## Reproduce

Run from the repository root on a dedicated Linux machine. Use the same Rust
toolchain, release flags, CPU set and memory limit for both executables. The
pinned [Oxigraph crate](https://crates.io/crates/oxigraph/0.5.14) uses bundled
RocksDB, which needs a C++20 compiler and libclang. Both Rust benchmark
executables use mimalloc on Linux.

```sh
ox=bench/vldb/oxigraph
cargo build --manifest-path "$ox/Cargo.toml" --locked --release
cargo test --manifest-path "$ox/Cargo.toml" --locked --release
cargo build --locked --release --features server --bin triplelight --example embedded_bench
```

Use an existing offline Oxigraph store if it contains exactly the same input.
To prepare both stores from scratch, use the
[0.5.14 CLI](https://crates.io/crates/oxigraph-cli/0.5.14). The older harness
in [bench/eval](../../eval/VERSIONS) pins a different release. The CLI installs
a binary named `oxigraph`. Its `query` command reopens the store and serializes
results, so this driver uses the CLI only for loading and optimization.

```sh
work=$(mktemp -d)
cargo install --locked --version '=0.5.14' --no-default-features --root "$work/cli" oxigraph-cli
cli="$work/cli/bin/oxigraph"
"$cli" --version
python3 bench/vldb/workload.py "$work/input"
input="$work/input/lubm.nt"
sha256sum "$input"
"$cli" load --location "$work/oxdb" --file "$input"
"$cli" optimize --location "$work/oxdb"
target/release/triplelight build-disk "$input" "$work/base" --build-external
```

Stop all writers before opening Oxigraph read-only. Running a writer concurrently
is unsupported by `Store::open_read_only`. Run one process at a time, providing
space for materialized rows and for the complete SPARQL JSON exports in
`TMPDIR`. The shared checker also holds decoded JSON and row keys in memory.

```sh
python3 bench/vldb/modes.py synthetic:lubm "$work/base" "$work/triplelight.json" --modes owned
python3 "$ox/run.py" synthetic:lubm "$work/oxdb" "$work/oxigraph.json" \
    --reference "$work/triplelight.json"
```

Use the corresponding inputs for `synthetic:bsbm`, `synthetic:watdiv` or a
directory of deterministic SELECT `.rq` files. Pass `--binary PATH` if the
executable lives outside the default target directory. Alternate process
order over multiple starts for comparisons. The optional reference can come
from an earlier start with the same query text and data. Record the input
checksum alongside both reports. The RocksDB manifest hash identifies a
physical build and cannot establish dataset equivalence across engines.

## Measurement and checks

Each invocation opens one persisted store. A query gets two warm-ups and
five timed repetitions by default (`--runs` changes the latter). Each timed
sample starts before a fresh evaluator parses the query, includes planning,
evaluation, full collection into a vector of owned `QuerySolution` rows and
a `black_box` pass over each row's values, then stops. The timer excludes
database open, query-file I/O, hashing, JSON export, validation and result
destruction. The report records destruction separately in `drop_ms`.
Oxigraph uses its default RocksDB settings. TripleLight's cache target is
6144 MiB with statistics ready. These are native settings under the chosen
host limits. Report them and compare only like modes.

The binary follows [embedded_bench.rs](../../../examples/embedded_bench.rs).
It accepts `STORE owned RUNS OUTPUT QUERY.rq ...`, writes five integers per
sample (`query_index sample_index row_count elapsed_ns drop_ns`) and exports
one complete SPARQL JSON file per distinct process-local fingerprint.
[The shared driver](../modes.py) checks row counts and calls
[canonical](../run_queries.py) on each export outside timing.
`queries[NAME].owned.O[0]` contains warm-ups, timed samples, the median and
drop times. `queries[NAME].answer` holds the row count and typed SHA-256.

With `--reference`, different query texts fail before measurement. Different
answers produce a diagnostic report with `mismatches` and a nonzero exit.
Investigate these before reporting any speed ratios. The checker preserves
multiplicity, unbound cells and term metadata. It preserves order for the
supplied ORDER BY queries and assumes stable ties and blank node labels.
Different numeric lexical forms can also yield different digests.
