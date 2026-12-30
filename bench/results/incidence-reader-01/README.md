# Bounded decoding of segmented incidence images

A sequential PSO or POS scan needs the packed columns of one predicate. The [previous reader](../incidence-stream-01/README.md) first copied the whole serialized predicate into a byte array. It held that array while assembling and checking the columns. This experiment reads the column words from a fixed 64 KiB window into their final vectors. It preserves the segmented container and the ordinary TLRECT02 representation.

```mermaid
flowchart TD
  A[Checked file directory] --> B[Original reader]
  A --> C[Windowed reader]
  B --> D[Full serialized predicate buffer]
  D --> E[Validated packed columns]
  C --> F[64 KiB prefetch window]
  F --> G[Logical byte limit of this frame]
  G --> E
  E --> H[Physical traversal or checks]
  E --> I[Selected packed relation bodies]
```

## Reconstruct and verify

Use a POSIX shell, `patch`, `shasum`, Rust 1.100 and Python 3.12 or 3.14. Set `SOURCE` to the absolute path of the reconstructed streaming writer source, which is the previous build's `src` directory. Set `WORK` to a fresh path outside this kit. From this directory run

```sh
set -eu
export RUSTUP_TOOLCHAIN=1.100.0 PYTHON=python3.12
sh build.sh "$SOURCE" "$WORK"
```

The build verifies the source digests, compiles the previous executable, applies the patch with zero fuzz and compiles and tests the candidate. Its `previous` and `rect` binaries accept the same commands. For a temporary replay, `sh verify.sh` can recover the required sources if the [history](../incidence-history-01/README.md), [segmentation](../incidence-segments-01/README.md) and [streaming writer](../incidence-stream-01/README.md) kits are installed as siblings.

## What to measure

Keep one prebuilt, frozen image and one set of logical limits for both executables. Record per-process peak RSS, elapsed time, cache state, exit status and every output commitment. Preserve refusals. Run each order with the same consumer. Redirected binary stdout can contain a partial result after failure. Only a clean reader and consumer together supply a valid measurement. The baseline documents the JSON schemas, physical triple order and hard limits.

```sh
for exe in previous rect; do
    "$WORK/$exe" --limits 300000000 3221225472 300000000 segment check "$IMAGE" \
        >"$WORK/$exe.parts" 2>"$WORK/$exe.receipt"
done
cmp "$WORK/previous.parts" "$WORK/rect.parts"
```

The `segment read FILE PSO` and `segment read FILE POS` paths expose decoding followed by a complete scan. `segment check FILE` visits all payloads and emits only the structural report. `segment extract FILE P[,Q...] TARGET` visits only selected payloads. Use the separately committed source-order hashes to validate complete results.

## Admission and memory

Two limits serve different purposes.

1. A full scan shares a single buffer over the concatenated payload bytes with an underlying read limit at the directory. Extraction instead seeks to each selected extent and limits the underlying read to that extent. Prefetch therefore cannot enter an unselected payload in the selective path.
2. Every decoder operates under its own logical limit equal to the validated frame length. It cannot borrow words from the next predicate even when that predicate is already in the full-scan buffer. Exact exhaustion is required. A frame that is one word short or one word too long fails.

The decoder checks the frame's identity, cardinality, mode and requested dimensions before admitting column payloads. It checks the page count and the claimed number of payload words against the remaining frame bytes before allocating page descriptors. The validated page widths and offsets must account for that exact payload. The same structural and incidence checks apply to memory-backed and file-backed reads.

For a full word in the current window the decoder appends its little-endian value to the column's reserved vector. A split word uses an eight-byte temporary. A short source, an invalid field or a failed output stops the operation. Extraction re-emits the admitted headers, page metadata and packed words. It does not recalculate the encoding. The writer requires the exact original body length for each selected predicate.

For a frame of B serialized bytes the earlier reader reserves B bytes of staging space in addition to the decoded column vectors. The new input window is fixed at 64 KiB. The packed column vectors, existing validation scratch, directory, selection metadata and output buffering are separate costs. The bound concerns staging. It does not bound total RSS or imply faster scans.

## Evidence and limitations

The [independent replay](verify.py) assembles a mixed container from ordinary single-predicate images using the previous executable. It includes all five page widths, global frames, unit runs, skew, opaque wide IDs and a final singleton. The [expected results](expected.json) cover 36,875 rows, nine predicates and 316,368 image bytes. Both readers must match independently sorted PSO and POS bytes, the directory accounting and an exact concatenation of four selected bodies.

Both readers must reject 25 malformed images. Two cases move an internal boundary by eight bytes while keeping the directory sorted, contiguous and aligned. The Rust suite additionally forces short and interrupted reads, observes maximum read requests, checks every truncation of a small predicate and verifies byte preservation for every accepted one-bit mutation of a fixture.

A separate key edit changes the graph while leaving a valid structure and the same size report. Both readers must accept that edit and return the changed graph. A structural check cannot authenticate the input. The tests supply no production throughput or RSS measurements.
