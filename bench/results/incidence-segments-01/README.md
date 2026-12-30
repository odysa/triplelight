# Building and reading one predicate at a time

A 1,253,567,798-triple graph occupies 30,085,627,152 bytes as three unsigned 64-bit IDs per row. This experiment reads that stream from a pipe in predicate, subject, object order (PSO). It writes one seekable file. Each predicate keeps the exact old object-star image. The file contains no second copy of the graph in POS order. A caller can select a few predicates for an existing compressed join.

The input is a set of already numbered triples in the right order. A PSO source index, its construction and the term dictionary are outside the writer. This is an offline conversion experiment. It does not replace the RDF importer or change production defaults.

## Before and after

```mermaid
flowchart TD
  subgraph Before
    A[Strict SPO input] --> B[Batches for all predicates]
    B --> C[One TLRECT02 index]
  end
  subgraph After
    D[Strict PSO pipe] --> E[Batch for one predicate]
    E --> F[Adaptive object ranks and packed memberships]
    F --> G[Append TLRECT02 frames and a directory]
    G --> H[PSO or POS in one sequential pass]
    G --> I[Seek selected predicates]
    I --> J[One ordinary TLRECT02 subset]
    J --> K[Existing counts, pages and cycle readers]
  end
```

## Offline reconstruction

Use the unchanged `src13` recovered by the [historical source kit](../incidence-history-01/README.md). Use a POSIX shell, `patch`, `shasum`, Rust 1.100 with edition 2024, and Python 3.12 or 3.14. The Rust program uses the standard library only. Set `WORK` to a private directory outside both trees and choose new output names. Run in this directory.

```sh
set -eu
umask 077
export RUSTUP_TOOLCHAIN=1.100.0 PYTHON=python3.12
sh build.sh "$WORK/history/src13" "$WORK/segmented"
rect="$WORK/segmented/rect"
```

The script checks the source and patch digests, copies only manifest-listed files, applies the patch with zero fuzz, tests, compiles and replays the independent fixture. It records the binary hashes. Alternatively, `sh verify.sh` restores the historical sources from adjacent kits and runs the same steps in temporary storage. To use existing sources, set `SOURCE` to the absolute path of `src13`.

## Stream protocol

All IDs are opaque unsigned little-endian 64-bit integers. The input has no header and consists of exactly `ROWS` triples of 24 bytes each. Each tuple must be strictly greater in lexicographic PSO order than its predecessor. Constructing a graph with a different ID mapping, dropping a repeated row or changing tuple roles is outside the protocol. The command accepts zero rows for an empty graph.

```text
rect [--limits ROWS_IN_ONE_FRAME BYTES_IN_ONE_FRAME CELLS] segment build ROWS TARGET [MAX_FILE_BYTES]
rect [--limits ROWS_IN_ONE_FRAME BYTES_IN_ONE_FRAME CELLS] segment read FILE PSO|POS
rect [--limits ROWS_IN_ONE_FRAME BYTES_IN_ONE_FRAME CELLS] segment check FILE
rect [--limits ROWS_IN_ONE_FRAME BYTES_IN_ONE_FRAME CELLS] segment extract FILE P[,Q...] TARGET
```

An example on a host with the separately verified V5 feed uses a fresh directory in `OUT`. Set `rect`, `feed` and `STORE` to the executable and snapshot paths. Run these commands in Bash.

```bash
set -euo pipefail
umask 077
seg() { "$rect" --limits 300000000 3221225472 300000000 segment "$@"; }
"$feed" "$STORE" PSO --smoke 2>"$OUT/feed.json" |
  seg build 11659405 "$OUT/smoke.seg" 2>"$OUT/build.json"
seg check "$OUT/smoke.seg" >"$OUT/parts.jsonl" 2>"$OUT/check.json"
for order in PSO POS; do
  seg read "$OUT/smoke.seg" "$order" 2>"$OUT/read-$order.json" |
    shasum -a 256 >"$OUT/read-$order.sha256"
  "$feed" "$STORE" "$order" --smoke 2>"$OUT/verify-$order.json" |
    shasum -a 256 >"$OUT/verify-$order.sha256"
  cmp "$OUT/read-$order.sha256" "$OUT/verify-$order.sha256"
done
```

Verify both process statuses and every receipt. The reader emits raw triples to stdout, in physical PSO or POS order. A successful producer supplies independent row counts, order and byte commitments. The writer checks row count and EOF, but cannot see an upstream process exit code. If either side fails, retain and quarantine the attempt. A failed reader may already have written a prefix to its pipe.

For the full planned capture use the snapshot's verified total of 1,253,567,798 rows and omit `--smoke` in all three feed invocations. Pin the source independently. Report file bytes with the directory included, peak RSS of the writer and its producer, elapsed time with the pipe, and available disk. The example only specifies the protocol.

For the compressed pair reader obtain decimal predicate IDs from the source receipt. Mapping a raw property number such as 106 directly to an opaque dictionary ID is incorrect unless the mapping explicitly guarantees it.

```bash
seg extract "$OUT/smoke.seg" "$P106,$P279" "$OUT/pair.tl"
"$rect" pair "$OUT/pair.tl" in_star "$P106" "$P279" jump 1
```

Extraction accepts distinct, present IDs in any order. It writes one ordinary TLRECT02 image in predicate order, retaining the selected relation bodies byte for byte. Ordinary readers use aggregate image limits. Raise those explicitly when the subset exceeds ordinary defaults.

## Boundaries and checks

* Regular files, one immutable snapshot and a 64-bit host are assumed. The writer stages a new file beside the target, flushes it, calls file sync and uses a no-replace hard link after exact row count and EOF. A normal error removes the stage. A killed process may leave a stage. The directory itself is not synced.
* The default per-frame limits are 128,000,000 rows and 2 GiB. The hard maxima are 300,000,000 rows and 3 GiB. The cell budget is a logical scratch or active run count with a default of 12,000,000. A direct PSO scan charges the largest subject run. The file admits at most one million predicates, 4,294,967,295 total rows and 16 GiB. The optional build limit can only reduce the last bound. It is a logical byte cap. Enforce actual free-space, memory, process and physical I/O limits separately.
* A successful command writes one JSON object to stderr with `ok`, `command`, `order`, `rows`, `predicates`, `bytes` and `elapsed_ns`. Order is the output order for `read` and a dash otherwise. Bytes cover the entire input image for `check` and the output for the other commands. Build and extract leave stdout empty. Check writes one JSON object per predicate to stdout, including decimal-string ID, rows, membership counts, both side byte counts, navigation bytes included in each side, offset and length.
* Every frame starts with one 24-byte TLRECT02 header and one 32-byte relation header. It contains eight column headers of 24 bytes each. The subject side has one membership per row, the object side one per distinct object. Their side bytes sum to frame length minus 56. Navigation is a subset of those bytes.
* A sorted directory of four-word entries (predicate, rows, offset, length) follows all frames. The last 32 bytes contain eight ASCII bytes `TLSEG001` followed by predicate count, total rows and directory offset. All words use unsigned little-endian 64-bit encoding. An empty graph consists of its footer. With k predicates the outer overhead is 32(k+1) bytes. The single-predicate headers add 24(k−1) bytes compared with one ordinary TLRECT02 image.
* The reader checks the complete directory first. It rejects gaps, overlaps, reordering, invalid totals, trailing bytes and cap violations. Before allocating a frame, the reader checks its length and nested identity, mode and dimensions. It bounds the frame by 248 + 40 × rows bytes since the adaptive writer needs at most five payload columns of one full word per row. The original TLRECT02 admission checks packed columns, ordered endpoints, exact extents and the stable inverse. Both full operations inspect every frame. Extraction validates the directory and only the requested frames. A successful extraction does not certify the other payloads.
* Reordering equal-predicate rows is unnecessary because PSO and SPO restricted to that predicate both give strict subject-object order. The adaptive encoder receives exactly the same ordered pairs. Ordered subject or object traversal within each frame therefore concatenates in increasing predicate order to the corresponding global stream. The directory and the single look-ahead row allow construction with space proportional to one predicate plus the number of predicates. The buffered baseline still allocates the serialized bytes alongside the packed columns of the current predicate. Reading also has both representations live during admission.

## Evidence and limitations

The [CLI checks](verify.py) compare tiny streams, independent sort orders, the extracted image against the original SPO build and 14 pages against nested loops. They include closed output pipes, malformed envelopes, caps, stale targets, selective access and deliberate failures. The Rust tests include all 512 relations on a three-by-three domain, exact EOF errors, every truncation of one test image and transitions in the adaptive builder.

An initial negative test incorrectly expected a sorted POS stream to be rejected. Interpreted as PSO it is a valid graph with the roles reversed. The final test keeps both this case and a sorted SPO stream as valid inputs with different semantics. Structural checks alone cannot establish source provenance. The receipt and independently generated byte comparisons above are essential. These fixtures establish no large-graph performance claim.
