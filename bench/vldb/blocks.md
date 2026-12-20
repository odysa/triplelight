# Fresh-process query benchmark

Use this for a paired comparison under the statistical protocol in
[the evaluation plan](../../docs/eval-plan/PLAN.md). The existing
[modes driver](README.md#compare-http-and-embedded-rust) is convenient
for regression tests with repeated queries in one process. Both take
a bare immutable TripleLight disk base and a directory of deterministic
SELECT requests. Run from the repository root.

## One suite in three modes

```bash
cargo build --locked --release --features server --bin triplelight --example embedded_bench
cargo build --locked --release --manifest-path bench/vldb/iri_verify/Cargo.toml
export RAYON_NUM_THREADS=4
mkdir -p "$work/blocks"
for mode in http owned ids
do
  binary=target/release/examples/embedded_bench
  if [ "$mode" = http ]
  then
    binary=target/release/triplelight
  fi
  python3 -B bench/vldb/blocks.py "$queries" "$base" "$work/blocks/$mode" \
    --mode "$mode" --binary "$binary" \
    --verifier bench/vldb/iri_verify/target/release/iri-verify
done
```

Set `queries`, `base` and `work` to your query directory, its matching
base and a writable work directory. Each report needs a new directory.
Omit the optional verifier for the general bounded Python decoder.
For a quick check use a smaller deterministic suite. The driver supports
the repository's synthetic suite names too. Literal `ORDER BY` with a
space, ignoring case, enables sequence comparison. This convention fits
the generated requests. It is a text check and does not parse nested
queries, comments, ties or alternative whitespace. Supply deterministic
queries in the same form and use a total ordering where order matters.

| Arm | Timed work |
|---|---|
| HTTP | New loopback connection, form POST, complete SELECT JSON body including the final HTTP frame |
| Owned | Parse and run the query, materialize owned RDF terms and touch every Rust row |
| IDs | Execute the TripleLight ID API and touch the result slices, with decoding deferred |

Statistics and process startup finish before measurement. HTTP endpoints
receive a readiness ASK. Each timed request uses a fresh connection.
The driver retains the complete body up to 4 GiB. Clients and offline
verification run outside the engine resource group. The embedded runners
use a shared timing function that records result destruction separately.
Every warm and measured result is exported outside timing. File output
between queries can affect cache state. Keep space in `TMPDIR` for a
private copy of the base, both embedded result passes and up to 2 GiB
of verification runs. The embedded TripleLight process opens a database
with a private CURRENT and WAL. The Oxigraph comparator opens its store
read-only. ID timing is never paired with a decoded competitor.

## Controlled Linux comparison

Use a dedicated Linux host with cgroup v2, memory delegation and systemd.
Replace `python3 -B bench/vldb/blocks.py` with
`bash bench/vldb/blocks_linux.sh` for the same arguments. The launcher
asks systemd for a transient service as the invoking user. It moves
the driver to its own child, enables memory accounting and starts a new
cgroup for each engine process tree. The default cap is 24,576 MiB with
swap disabled. TripleLight receives half the cap for its index cache.
Pass an even `--memory-mib` to change it. Without a delegated parent
the driver marks the run uncontrolled and uses a 6,144 MiB cache.
Use the same host, CPU allocation, input bytes and tuning for both arms.
The OS page cache is shared. A fresh start does not imply cold data.

```bash
cargo build --locked --release --manifest-path bench/vldb/oxigraph/Cargo.toml
bash bench/vldb/blocks_linux.sh "$queries" "$base" "$work/blocks/owned-pair" \
  --mode owned --binary target/release/examples/embedded_bench \
  --peer oxigraph --peer-store "$oxdb" \
  --peer-binary bench/vldb/oxigraph/target/release/oxigraph-embedded-bench \
  --reference "$receipt" "$engine_info" "$answers"
```

Build the peer stores from the identical source bytes using
[the engine setup](engines/README.md). For HTTP use
`--mode http --binary target/release/triplelight` with one of these.

| Peer | Store | Executable |
|---|---|---|
| `--peer oxigraph` | Optimized RocksDB directory | `--peer-binary` pointing to the Oxigraph 0.5.14 CLI |
| `--peer fuseki` | TDB2 root with Data-0001/stats.opt | `--peer-binary` pointing to the Fuseki 6.4.0 server script |
| `--peer qlever` | Index basename including directory, before .meta-data.json | Preinstalled pinned image from engines/measure.py |

Specify the store with `--peer-store`. Fuseki gets a 12 GiB heap.
QLever gets its 12G query setting. The index is mounted read-only,
so the server runs with `--no-metrics-log` to avoid writing query
events beside the index. Use the local Docker daemon with
permission to run the pinned image and read the container cgroup.
The driver requests an equal Docker memory and swap limit, checks
effective CPU affinity and reads the container memory counters. Docker
manages its own group cleanup. Each QLever request starts with a
verified empty result cache. Clearing and checking use separate untimed
connections. Structural caches and pages can still be warm.

The pinned QLever server adds a top-level `meta` object. Only its arm
uses the Python stream verifier with this extension enabled, even when
the compact IRI verifier is available. The object must contain a
nonnegative integer `query-time-ms`, an integer `result-size-total`
equal to the number of bindings and an empty list of `warnings`.
An unknown field, duplicate key or missing object fails the arm.
The wire checksum and elapsed time cover the original response.
The server's reported time has no role in the comparison.

The optional reference triple consists of a TripleLight load receipt,
independent engine metadata and typed answer file in the format of
[Wave 22](../results/vldb-wave22). For example, use
`receipt-lubm100.json`, `tuned/info-fuseki-optimized-lubm100.json` and
`tuned/fuseki-optimized-lubm100.json` with the identical store and queries.
The source hash, manifest hash, query hashes, label set and typed results
must agree. Saved reference *timings* are never reused. Record the peer
load independently. Its metadata fingerprint detects a changed version
or statistics file during a run and is insufficient to attest graph
identity by itself.

## Check and interpret

```mermaid
flowchart TD
  subgraph Before
    A[One process] --> B[Repeat each query] --> C[Per-query medians]
  end
  subgraph After
    D[Six blocks in alternating arm order] --> E[Fresh process per arm]
    E --> F[One warm suite] --> G[One measured suite]
    G --> H[Check all typed answers and limits]
    H --> I[Per-query and paired distributions or failure report]
  end
```

Each block contains one fresh start per arm, AB then BA repeated
three times. Requests follow sorted filenames in both passes. A is
TripleLight. Each output contains `manifest.json`, the append-only
`starts.jsonl` and a derived `summary.json`. The verifier includes
projection, typed cells, unbound positions and multiplicity. The cap is
16 million rows. Unsupported terms and oversized results fail the arm.
A process failure retains completed sample records and its outcome.
A mismatched warmup counts as a failure too. Incomplete comparisons
receive no speed ratio. Malformed evidence or a missing start fails
the audit. Recheck offline with the same optional reference arguments.

```bash
python3 -B bench/vldb/block_report.py "$queries" "$work/blocks/owned-pair" \
  --reference "$receipt" "$engine_info" "$answers"
python3 -B bench/vldb/test_blocks.py
```

For a complete run the six observations per query give the median,
inclusive quartiles, IQR and range. Within each block, divide peer time
by TripleLight time on the same request. A ratio above one favors
TripleLight. The report includes per-block geometric means and ratios
of complete suite sums, plus a sensitivity calculation retaining only
the first label for each distinct query text. These six observations
are descriptive. Comparing HTTP to embedded totals across separate
runs cannot isolate transport overhead.

## Four versus six orders

Use the same executable against four-order and six-order bases built
from the same bytes and verified separately. The `six` peer runs twelve
HTTP pairs for the [A5 and B3 layout test](../../docs/eval-plan/PLAN.md).
TripleLight with four orders goes first in even-numbered blocks starting
at zero. Each layout starts first six times. Every server exits after one
warm pass and one measured pass.

```mermaid
flowchart LR
  subgraph Before
    A[Two engines] --> B[Six pairs] --> C[Descriptive ratios]
  end
  subgraph After
    D[One binary and two layouts] --> E[Check every common file]
    E --> F[Twelve HTTP pairs]
    F --> G[Recheck files and binary]
    G --> H[Paired log interval for complete suites]
  end
```

```bash
export RAYON_NUM_THREADS=4
bash bench/vldb/blocks_linux.sh "$queries" "$four" "$work/layouts" \
  --mode http --binary target/release/triplelight --peer six --peer-store "$six" \
  --verifier bench/vldb/iri_verify/target/release/iri-verify \
  --reference "$receipt" "$engine_info" "$answers"
python3 -B bench/vldb/block_report.py "$queries" "$work/layouts" \
  --reference "$receipt" "$engine_info" "$answers"
```

Supply the four-order load receipt. The second store must contain exactly
the same dictionary and four common permutations by length and SHA-256,
plus SOP and OPS. Both manifest digests are recorded. A missing postcheck,
a difference in answers on either pass or a missing server start prevents
an interval. The general driver also allows exploratory runs without
`--reference`. Such runs check only agreement within the experiment.

For each pair divide the six-order sum of measured query times by the
four-order sum. The `layout_interval` field gives the geometric mean
of twelve such ratios and the exponentiated 90% paired t interval on
their logarithms, using eleven degrees of freedom. A value above one
favors four orders. The interval must fall strictly inside [0.90, 1.10]
to pass the numerical check. Inspect each block and the log differences
for model suitability before making any equivalence claim. Retain the
six-block protocol for all other peers.

## Replay a collection of same-boot reports

[block_table.py](block_table.py) checks each recorded summary against
the original starts, queries, source receipt and independent answers.
It also checks that the same host controls, verifier and executables
were used throughout. Supply one reference per dataset and include
all attempt directories. The last path component labels each attempt
and must be unique.

```bash
python3 bench/vldb/block_table.py \
  --reference "$queries" "$receipt" "$engine_info" "$answers" \
  "$work/blocks/http" "$work/blocks/owned" "$work/blocks/ids"
```

Use controlled Linux starts with saved references for this check.
Repeat the four-argument reference option for another dataset. Results
are kept separate per directory. An incomplete pair appears with
failure counts and no time estimates. The command writes the JSON
table and exits with status 1 if any attempt is incomplete. Invalid or
inconsistent evidence raises an error before the table is written.
See [Wave 50](../../docs/perf-vldb-wave50.md) for an example with
three datasets and failed attempts.
