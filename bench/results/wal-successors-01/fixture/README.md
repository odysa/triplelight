# Thirty synthetic stores for COUNT over durable updates

The builder creates an immutable disk base, commits one batch of changes where needed, closes the writer and reopens the store read-only. Each directory holds the original `base.nt` and a real `db` with its WAL. The Python program independently generates the visible graphs and the expected SPARQL JSON answers. It uses only the standard library.

## Run

Start at the root of a fresh TripleLight source tree with this packet in `fixture`. Use a Unix host, Python 3.10 or newer and the workspace's Rust toolchain. These commands assume fresh output names and the standard release target directory.

```sh
set -eu
(cd fixture && shasum -a 256 -c SHA256SUMS)
mkdir run
python3 -IBS fixture/verify.py prepare run/inputs
python3 -IBS fixture/verify.py inputs run/inputs
python3 -IBS fixture/verify.py expected run/expected
python3 -IBS fixture/verify.py check run/expected --single

mkdir -p crates/triplelight-storage/examples examples
test ! -e crates/triplelight-storage/examples/wal_fixture.rs
test ! -e examples/count.rs
cp fixture/wal_fixture.rs crates/triplelight-storage/examples/wal_fixture.rs
cp fixture/count.rs examples/count.rs
cargo build --release --locked -p triplelight-storage --example wal_fixture
cargo build --release --locked -p triplelight --example count
export RAYON_NUM_THREADS=1
target/release/examples/wal_fixture run/images > run/build.tsv
python3 -IBS fixture/verify.py images run/images
target/release/examples/count run/images run/inputs run/results 0 > run/reader.tsv
python3 -IBS fixture/verify.py check run/results
python3 -IBS fixture/verify.py images run/images
```

The first four Python commands work without Rust. Each `run/inputs/CASE.nt` contains the complete visible graph in sorted N-Triples. A separate SPARQL engine can load it as the default graph and run the four supplied queries. Save one JSON answer per `CASE.QUERY.json` in a fresh directory and use `check DIRECTORY --single` for the same strict comparison. The 120-line `jobs.tsv` gives case, query, graph SHA-256 and query SHA-256 in that order with tabs and LF. Its SHA-256 is `c401056cc1c9eff77de3a6c8dd988f330b90cfbe4fe775a069ec9c8eb7e6c23a`.

The included `count.rs` is unchanged. It selects exactly the 30 `ordered` rows to schedule cases and reads all four query files. The 120 jobs preserve the complete COUNT portion of the input list. Twelve unrelated lexical tests are omitted. The final argument is a zero-based block number that rotates cases and query order. Each invocation requires a new results directory. It uses one read-only store open per case, three passes and four answers per pass. The verifier requires all 360 files named `CASE.QUERY.PASS.json` with passes 0 through 2. Use the same images for any separately built reader variants. This packet validates fixture construction and answers. It supplies no reader optimization or performance conclusion.

## Construction

All positions start at zero. Upper and lower use n in 64, 128, 256, 257, 512 and 1024. Zip, tie, pristine, unrelated, sparse and skew use 128, 257 and 1024. The IRI for role R and rank j is `urn:bench:R:jjjjjjjj` with an eight-digit decimal rank. Predicate ranks are zero. A row (x,p,y) uses subject role x, predicate role p and object role y with the specified ranks.

Predicate q seeds every object from 0 through 4n−1 at subject 0 and every subject from 1 through 258 at object 0. For every i from 0 through n−1, put y = n + 2i. The visible graph has (0,p,y) and (0,r,y) plus any retained skew rows. The table gives the base row displaced by each such visible p row. Unlisted positions keep their visible row.

| Case | Displaced row or exception |
|---|---|
| upper | (0,p,3n+i) |
| lower | (0,p,i) |
| zip | (0,p,y+1) |
| tie | (1,p,y) |
| pristine | No update |
| unrelated | Only (0,r,3n+i) is replaced by (0,r,y) |
| sparse | Modulo 32, zip at 7 and tie at 19 |
| skew | Modulo 64, (258,p,y) at 0 and 9, zip at 15 and 39. Retain subjects 1 through 256 at 0 and 1 through 15 at 9 on the same p and y. |

Each fresh builder uses `DiskBase { workers: 1 }`, forced external construction, an advisory 128 MiB build budget, a 64 MiB cache target and `REQUIRED_ORDERS` (SPO, PSO, POS, OSP). It submits sorted deletions followed by sorted insertions in one commit, except that pristine skips the commit. It checks the pinned old snapshot, the committed snapshot and the reopened snapshot by a complete POS scan. Loading the visible N-Triples directly would erase the history that this exercise needs.

## Independent checks

`expected.tsv` gives base rows, total deleted plus inserted rows, visible p rows, group counts and file sizes in bytes. Every base preserves cardinality after replay. Across all 30 cases there are 91,574 visible triples, 17,772 changes and 2,132,671 bytes of store files excluding the base N-Triples. The image check reconstructs the exact base input and sorted net WAL including the batch length and checksum. It checks generation zero, the WAL fence, empty lock file, exact component lengths and the 170-byte RDFSNAP6 manifest against the five directory checksum trailers in order. These are format-specific layout checks. They do not independently recompute compressed data block checksums.

The query labels are filenames. `ordered` counts matching rows per y, `bag` counts distinct x per y, `set` counts distinct y once and `full` counts rows per x. For each y, distinct x and row counts coincide because the relation is a set at fixed p. Each y has one subject except skew residues 0 and 9, which have 257 and 16. Subject 0 always has n matches. In skew, subjects 1 through 15 occur at both special residues and 16 through 256 occur only at residue 0. At n = 257 this gives five wide groups, four narrow groups and 1,597 p rows. The oracle derives these answers directly and checks exact projection, row order, multiplicity, IRIs, integer lexical forms and datatypes. It ignores JSON object member order and whitespace and rejects duplicate member names.
