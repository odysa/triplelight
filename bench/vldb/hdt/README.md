# Import a trusted dictionary-coded HDT benchmark

The separate `triplelight-import-hdt` tool reads a four-section,
front-coded dictionary and bitmap triples in SPO order. It supports the
trusted benchmark layout below. Keep arbitrary uploads out of this tool.
The underlying HDT reader can allocate for lengths from file headers.
The Rust crate has its own lockfile. The database and query server have
no dependency on the HDT parser or its query index.

## Compare the archived WDBench inputs

The [full comparison](../../../docs/perf-vldb-wave49.md) reads the raw HDT
dictionary and consumes decompressed source rows once on standard input.
It checks the two sets of decoded fields before constructing a derived base.
Follow the linked commands to check the pinned file hashes and compare
the output against the recorded source digest. The comparison does not
need a TripleLight base or an HDT search index.

## Reproduce the derived WDBench base

Obtain the HDT from the [Zenodo release](https://doi.org/10.5281/zenodo.13741626).
Set `hdt` to its local path and `work` to a directory on a disk with ample
free space. The input alone occupies 13,455,782,866 bytes. Leave space
for the published base, temporary sorted runs and separate verification.
The destination must be new. Use release builds, a 64-bit host and one
worker for the measured configuration.

```bash
set -euo pipefail
export RAYON_NUM_THREADS=4
sha=d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
printf '%s  %s\n' "$sha" "$hdt" | sha256sum -c -
m=bench/vldb/hdt/Cargo.toml
cargo test --locked --release --manifest-path "$m" --target-dir "$work/build"
cargo build --locked --release --manifest-path "$m" --target-dir "$work/build"
cargo build --locked --release --features server --bin triplelight --target-dir "$work/build"
bin=$work/build/release
/usr/bin/time -v "$bin/triplelight-import-hdt" "$hdt" "$work/base" 1 1253567798 --wdbench-13741626
mkdir -p "$work/verify"
sha256sum "$work/base/MANIFEST"
/usr/bin/time -v "$bin/triplelight" verify "$work/base" --scratch="$work/verify" --cache-mb=128
```

With the flag omitted, the ordinary strict parser rejects invalid terms.
The explicit variant hashes the entire opened input and rewinds the same
descriptor. It checks dictionary dimensions, protects the replacement
namespace against collisions and requires exactly one language-tag
replacement and 54 IRI substitutions. See the [one-based object ID
ledger](../wdbench/variant.json). Object IDs in that ledger include the
shared prefix. No triples are dropped. The original and derived graphs
can answer queries differently. Use [the sensitivity protocol](../wdbench/sensitivity.md)
and report the graph label with every measurement.

## How the input flows

The adapter checks front-coded blocks and dictionary sections, maps
overlapping subject and object domains and keeps the predicate
namespace distinct. It checks the SPO order and the declared number of
edges. It reads the boundary bitmaps, predicate IDs and object IDs in
chunks of up to 131,072 values per list. All four lists use the same
seekable file handle, so keep the input unchanged for the entire run.
Each list's checksum is verified before its final chunk is emitted.
The last row must close the last group and subject, with only zero
padding left in each bitmap.
It builds no reverse HDT index or graph-sized N-Triples file.

The [external builder](../../../crates/triplelight-storage/src/external_build/coded.rs)
accepts two iterators. Their contract is independent of HDT.

1. Each successful term has the next zero-based source code. The builder
   completes this pass before reading the first edge.
2. Edge items contain three u32 codes. Each must address an existing
   term in a valid RDF position. Every code must be used. Equal terms
   may have different source codes and duplicate triples collapse.
3. The translation table needs eight bytes and one usage bit per
   source code. If it cannot fit the advisory build budget, the build
   fails before publication. Other index and staging memory is separate.

The [Wave 48 receipt](../../../docs/perf-vldb-wave48.md) pins the
measured tool revisions, binary hashes, counts and costs. For exact
historical timing reproduction build those revisions in separate trees.
Use [the WDBench driver](../wdbench/README.md) for query coverage.

## Reproduce the packed-list controls

Run from a checkout with both trusted revisions, Cargo, Git, tar, Python
3 and a release TripleLight CLI with `verify --scratch`. Set `TL` to that
executable. The example uses four Rayon threads. Use two to repeat
the local macOS diagnostic. No dataset download is needed.

```bash
RAYON_NUM_THREADS=4 python3 -B bench/vldb/hdt/stream.py \
    0ef6c225 6c811a35 "$TL" hdt-controls.json
```

The [driver](stream.py) compiles both adapters with their lockfiles in
temporary source trees. It compiles a separate [test module](stream.rs)
against each reader to check every edge of two synthetic streams. It
then runs the original CLIs on a full synthetic HDT, comparing all files
with a separately generated N-Triples build. The oracle CLI runs a deep
verification after each import. Output must be a new file. The driver
uses `CARGO_TARGET_DIR` when set and a private build cache otherwise.
See [Wave 70](../../../docs/perf-vldb-wave70.md) for the protocol,
tradeoffs and sample data.
