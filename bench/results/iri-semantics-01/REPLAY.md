# Replay and provenance

## Offline evidence

`sh verify.sh` runs the standard-library verifier in a temporary directory.
`sh verify.sh --extract NEW_DIR` retains the generated `fixture/`,
reconstructed response and plan files, and restored acquisition sources.
Pass `--patch ../iri-lanes-01/first.diff` to also check the prototype
digest. The patch is a sibling artifact and is unnecessary for offline
checking.

- [select.tsv](evidence/select.tsv) has one row per invocation. The
  `answer` column references one of 50 observed JSON documents in
  [answers.json](evidence/answers.json). Empty failed stdout uses `-`.
  `rc` records the process exit code for the CLI and dataset. For ARQ
  each row inherits the successful JVM exit. The original per-query
  status was `ok` for every ARQ answer.
- [explain.tsv](evidence/explain.tsv) identifies each separate invocation.
  [plans.txt](evidence/plans.txt) stores 33 operator trees and 123 trace
  sections, shared verbatim except for ordered `us=~` fields. Substituting
  the recorded `us` integers restores every raw plan. These fields bind
  the original bytes. They have no benchmark role.
- [packet.py](packet.py) reconstructs the original serialization of each
  answer. [receipts.py](receipts.py) checks byte sizes, SHA-256, original
  ledgers and both grader outputs. [observations.py](observations.py)
  checks route labels, driver counts, activation denominators and
  discrepant reference bindings.
- The verifier rebuilds the CLI, dataset, initial ARQ and treatment file
  commitments over 1,868, 24, 50 and 235 entries respectively. The raw
  host-specific stderr and Java class files are represented by their
  original digests. The disk GRAPH error line is preserved separately.
  The verifier cannot independently recover omitted log text or prove
  that a particular executable produced the receipts.
- [input.sha256](evidence/input.sha256) preserves the loading receipt,
  including snapshot hashes. The verifier checks its digest, both count
  output hashes, the captured Oxigraph version and the snapshot
  verification result. Private database files are omitted.
- The two Python acquisition scripts are stored without the original
  final empty line. Extraction restores it before comparison. The two
  Java drivers differ by the treatment block. Extraction removes that
  block to recover the earlier source. The generator is byte-identical
  to the version used in the runs.

## Rebuild for a new run

The original release binaries used Rust and Cargo 1.100.0 on
`aarch64-apple-darwin`. Rebuilding on another system can change binary
hashes, physical order and plans. Keep the new run separate from this
evidence. The stock and candidate reference different source revisions,
so use the candidate's unset configuration for within-build comparisons.

| Role | Source revision | Recorded tree |
|---|---|---|
| Stock | `e2bd37c96d01721388d3878f0d349fba43295bdf` | `6ba4520e290aed681c2b696625ed3139e69e8577` |
| Candidate base | `adb91d49fff6a42568c1b910b3c25a908b6ee5b0` | `3f7d08f10e338dc409340c795df573444ca84173` |

Acquire the source revisions separately. Apply the sibling `first.diff`
only in the isolated candidate source. A suitable build command in each
tree is `cargo build --locked --release --features server --bin triplelight`.
The recorded environment used two build jobs, incremental compilation off
and offline dependencies.

| Input | Recorded SHA-256 |
|---|---|
| Both root Cargo.lock files | `a458d6b3515f7a5609b2824b2881637392b36939f8796003b29a35b3e7d83c5c` |
| Candidate patch | `af8dc3f833f31ec1c85ea3f32a1279ca4b5d0be09810895a8e8ce255e01a501c` |
| Stock triplelight | `d8a7627e8401df384754bf5d2143dd2f6cf46ed2d875c06780e44921789d108a` |
| Candidate triplelight | `07b36440f443786805b3b5d540cb7739649c0656930cfd1e06b5e685b91da093` |
| Oxigraph 0.5.14 | `c16175c93b476022c92152ac58e33678d3fab9e92346d19aa5b90ed81fcc30d7` |

## Command-line acquisition

Start in this packet with `T`, `E` and `O` set to absolute paths to
the stock, candidate and Oxigraph executables. Clear all `TL_*` and
`TRIPLELIGHT_*` variables. Both Python 3.12 and 3.14 must be on PATH
for the historical acquisition driver. Set `B` to a new absolute
workspace outside the packet.

```sh
set -eu
KIT=$PWD
mkdir "$B"
export B T E O RAYON_NUM_THREADS=1
export F="$B/fixture"
cp suite.py "$B/suite.py"
python3.12 -IBS -Werror suite.py generate "$F"
mkdir "$B/input01" "$B/cli01" "$B/dataset01"
(
  cd "$B/input01"
  "$T" build-disk "$F/graph.nt" tbase --parallel-load=1 --build-memory-mb=128
  "$T" verify tbase
  "$O" load --location obase --file "$F/graph.nt"
)
(
  cd "$B/cli01"
  python3.12 -IBS -Werror "$KIT/drivers/cli.py"
)
(
  cd "$B/dataset01"
  python3.12 -IBS -Werror "$KIT/drivers/dataset.py"
)
```

[The CLI driver](drivers/cli.py) uses one fresh process per SELECT and a
second fresh process for each candidate EXPLAIN. It has a 90-second call
limit and 1,200-second overall guard. Each mode records `results.jsonl`
with options, statuses and digests. `stock` and `unset` use no experimental
variables. `ids`, `postings` and `ordered` set only `TL_IRI_IN`. All
hyphenated modes set `TL_IRI_IN=ids`. Their two parts specify
`TL_MERGE_SIP` and `TL_MERGE_STEP`. An `absent` part leaves its variable
unset. The plain `ids` arm covers both absent.

[The separate diagnostic](drivers/dataset.py) reads the default graph
as N-Quads, then a second copy with four statements in graph A. The named
statements contain B, A, A and Q for one new subject. The graph as a set
contains A once. The correct ordered answers are empty on the first
dataset and exactly A and B on the second. These runs do not use `--disk`.

## ARQ check

Use JDK 21 and Jena 5.4.0. [runtime.sha256](drivers/runtime.sha256)
lists the Java tools and jar paths relative to a Java home and a Maven
repository. Set `JENA_CP` to the colon-separated classpath in the listed
jar order. The following reproduces the five treatment invocations using
the graph generated above.

```sh
mkdir "$B/classes"
javac -cp "$JENA_CP" -d "$B/classes" drivers/UnionJena.java
for mode in strict none noexpand noplace both
do
  java -XX:ActiveProcessorCount=1 -Dtreatment="$mode" \
    -cp "$B/classes:$JENA_CP" UnionJena "$F" "$B/$mode" strict \
    > "$B/$mode.out" 2> "$B/$mode.err"
  rc=0
  python3.12 -IBS -Werror suite.py grade "$F" "$B/$mode" \
    > "$B/$mode.grade" || rc=$?
  printf '%s\n' "$rc" > "$B/$mode.grade.rc"
done
```

For the initial strict invocation, compile the extracted
`drivers/initial/UnionJena.java` separately and omit `-Dtreatment`.
Use a fresh output directory. Every Java arm uses a 60-second
per-query limit. Successful engine execution alone cannot establish
agreement with the oracle.
