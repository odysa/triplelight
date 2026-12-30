# Certified degree histograms for whole-list count plans

`histogram.rs` opens a producer-verified, immutable TLSEG001 numeric graph. For every predicate it reads only the subject sequence S and the exclusive object posting ends E, apart from the container and axis headers. A row is a distinct subject within that predicate. Equal consecutive subjects form one row. A column is a distinct object. Subtract consecutive E values with initial boundary zero to obtain its degree. Subject and object roles stay separate even for the same ID.

The output `hist.tsv` is ASCII with tabs, canonical unsigned decimal fields and LF termination.

```text
frame  side  degree  count
```

Frames are zero-based ordinals in the original ascending native-predicate order. Within each frame all R buckets precede all C buckets. Each side has one line per positive degree in strictly decreasing order. The last field counts vertices with that degree. Absent degrees do not get a line. Every frame is retained, including predicates needing no probes. There are no RDF terms, vertex IDs or predicate IDs in this file. No full adjacency array is built.

`control.tsv` uses the same frame ordinals. It includes edge mass, distinct rows and columns, singleton counts, maxima, sums of squares and the independent weighted count for each frame. Its row and column moments come from the earlier SEG count oracle. That oracle reconstructed incoming degrees by counting forward labels. This extractor obtains them independently from E. The same original numeric generation and SEG axis encoding are shared. The supervisor rejects a changed image, wrong prior transcript, missing frame, mass or moment discrepancy, or nongraphical margin. Gale–Ryser slack is concave across any plateau of equal row degrees. Checking the plateau endpoints suffices without expanding the histograms.

## Run

Use CPython 3.12 and 3.14, rustup with Rust 1.100.0, Bash, `shasum` and 64-bit Apple Silicon Darwin for acquisition. The Rust worker uses the standard library only. The source derives its S/E cursor from `supporttruth1179/seg.rs` (SHA-256 `02b9fed62741eaad9ad127aaca271edb4b075fb3cbd3a08da12d3688f8d25884`). The neutral tiny edge list is identical to `sixtruth1219/tiny.py`. Keep all inputs immutable and use private physical absolute paths with no writable aliases. The supervisor uses shared locks, pre- and post-hashes, identity checks, a per-process deadline, 1 GiB free-space floor, 320 MiB cap per output and Darwin wait4 peak RSS. Polling may add up to roughly 20 ms per completion to the observed interval.

From this directory set `KIT` to the independently trusted hash of `SHA256SUMS`. Set `ROOT` to a fresh, external physical absolute output path. Use the tiny graph from `supporttruth1179/fixture.py write FRESH_DIR`. Supply the exact registered SEG generation plus independent answers and audit from `residualoracle1155` for the full census.

```bash
set -euo pipefail
umask 077
printf '%s  SHA256SUMS\n' "$KIT" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
mkdir -m 700 "$ROOT"
EXE="$ROOT/histogram"
rustc +1.100.0 -vV > "$ROOT/toolchain.txt"
rustc +1.100.0 --edition 2024 -Dwarnings -Coverflow-checks=yes \
  -Ccodegen-units=1 -O histogram.rs -o "$EXE"
shasum -a 256 "$EXE"
```

Record the independent build hash as `BINARY`. Retain each emitted `evidence` digest outside the sealed folder, first as `MINI` then as `REAL`. Run each audit with that exact digest.

```bash
python3.12 -IBS -Werror gate.py run "$KIT" tiny "$EXE" "$BINARY" "$TINY_SEG" "$ROOT/tiny"
python3.14 -IBS -Werror gate.py audit "$KIT" "$ROOT/tiny" "$MINI"
python3.12 -IBS -Werror gate.py run "$KIT" real "$EXE" "$BINARY" "$SEG" "$ROOT/real" "$ANS" "$AUDIT"
python3.14 -IBS -Werror gate.py audit "$KIT" "$ROOT/real" "$REAL" "$ANS" "$AUDIT"
```

Use `ROOT/real/hist.tsv` and its returned `hist` digest as input to the separate planner. The tiny verifier independently sorts and deduplicates the 5,804 edges and checks every degree bucket and weighted count. For the full graph, the trusted anchors are the 8,004,449,712-byte SEG image and the two prior SHA-256 commitments pinned in `sealed.py` and `checks.py`. The checks cover 8,604 predicates, 1,253,567,798 edges, 825,288,511 rows and 369,686,747 columns. The moment comparisons alone do not uniquely determine every histogram or incidence. Trust in the exact S/E traversal and registered image is required.

Keep all rejected outputs, including `INCOMPLETE.sha256` when present. Never admit a partial histogram. A digest mismatch, timeout, malformed record, nonzero exit or unsealed controller interruption disqualifies the run. A new attempt needs a new output folder. Raw diagnostic files are private. The stage does not measure a query or establish a speedup.
