# Joint degree tables with a residual border

A degree matrix records edge counts by the degrees of their two endpoints. The experiment asks how much storage a paid pair of margins can save, and whether a query can avoid rebuilding the omitted border. It stores no endpoint identifiers, answer cache or per-frame offsets. This table suffices for the specified degree statistics. It cannot recover graph adjacency, RDF terms, arbitrary joins or the provenance of its input.

## Reproduction

Use an isolated working directory `OUT`, installed Rust 1.100.0, Python 3.12 or 3.14 and independently trusted hashes. The Rust sources need only the standard library. Use one CPU job. Run these commands from the packet root.

```bash
set -euo pipefail
umask 077
printf '%s  SHA256SUMS\n' "$PIN" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
shasum -a 256 -c SOURCE.sha256
mkdir "$OUT"
python3.12 -IBS -Werror mini.py | diff -u mini.txt -
flags=(--edition 2024 -Dwarnings -Coverflow-checks=yes -Ccodegen-units=1)
rustc +1.100.0 "${flags[@]}" --test src/main.rs -o "$OUT/tests"
"$OUT/tests" --test-threads=1
B="$OUT/jointwire"
rustc +1.100.0 "${flags[@]}" -O src/main.rs -o "$B"
python3.14 -IBS -Werror mini.py --binary "$B" --out "$OUT/mini" | diff -u mini.txt -
shasum -a 256 "$B"
```

The default `mini.py` computes test vectors with Python integers alone. The optional executable check verifies the same bytes and all five commands, including malformed input and existing-output refusals. Its run invocations validate the interface only. The fixture uses 12 small algebraic matrices, including asymmetric supports, absent and occupied corners, empty, 32-bit degree and 64-bit multiplicity limits, and a cost tie. These are format controls and need not represent a particular simple graph. Rust tests additionally enumerate all 512 supports on an irregular three-by-three domain.

### Holder protocol

The supervising driver authenticates the binary, independent reference, raw input and outputs by SHA-256, excludes concurrent modification and enforces resource limits. Use an immutable absolute path `RAW`. Each output path and the build directory must be fresh. Keep failed artifacts and stderr. Any nonzero exit or missing comparison fails that acquisition. Commands below illustrate the checks and the per-session syntax. The driver selects the order of sessions separately.

```bash
W="$OUT/wire"
"$B" direct "$RAW" "$OUT/raw.tsv"
"$B" build "$RAW" "$W"
cmp "$OUT/raw.tsv" "$W/direct.tsv"
for arm in sparse adaptive; do
    f="$W/$arm.bin"
    "$B" compare "$RAW" "$f"
    "$B" check "$f" "$OUT/$arm.tsv"
    cmp "$OUT/raw.tsv" "$OUT/$arm.tsv"
done
shasum -a 256 "$W"/*
"$B" run "$W/$ARM.bin" "$MODE" "$REPETITIONS"
```

* `build INPUT FRESH_DIR` writes `direct.tsv`, `frames.tsv`, `sparse.bin` and `adaptive.bin`. `direct INPUT FRESH_TSV` scans the raw table. `check WIRE FRESH_TSV` reconstructs and validates every occupied cell. Both TSV paths share the Rust aggregate routine. Use a separately produced reference to audit the source statistics.
* `compare INPUT WIRE` checks every reconstructed cell, both frame headers, exact order after canonical sorting, and end of both streams. This catches a different matrix even when all measured statistics coincide. The first four commands stay silent on success.
* `run WIRE q11|batch REPETITIONS` accepts a canonical decimal count from 1 to 100000. It reads the file once, reconstructs each frame, checks invariants and verifies byte-exact deterministic re-encoding before the clock. Each sweep reparses the in-memory body and writes the per-frame quantities to a reused result vector. Trial 0 is warm-up with initial scratch growth. Trials 1 through R are warm scans. All answers are checked against preflight outside each sweep. Keep every row and failed session. The process wall clock includes preflight. The component clock includes decoding, arithmetic and output-vector writes, excludes loading, independent checking, formatting and interprocess delivery. It measures serial in-memory table scans. No data locality claim about the graph follows.

Run stdout has tab-separated columns `trial mode frames n nnz q11 decode_ns bytes scratch_bytes`. Counts and Q11 are totals across all frames. File bytes include the header. Scratch is the sum of the two retained decoder vector capacities times the native bin size. It excludes the owned file, two summary arrays, stack, allocator, raw build and validation workspace. Trial 1 onward must not grow scratch. Neither resident memory nor build throughput follows from these counters.

## Exact wire

Input is ASCII `TLJDM001`, a little-endian u32 frame count, then frames in zero-based index order. Each has a little-endian u32 index, u32 occupied cell count, u64 edge count and that many strictly lexicographic triples of u32 d, u32 e and u64 h. Occupied cells are positive. Row mass must be divisible by d and column mass by e. Empty frames have zero edges. There are no omitted indices or trailing bytes.

Both wire formats start with eight ASCII bytes, `TLJDS001` for sparse or `TLJDA001` for adaptive, then the same four-byte frame count. Each frame starts with its occupied count. A zero count ends that frame. All remaining integers, including the occupied count itself, use minimal unsigned LEB128. Indices are implicit and n follows from the edge counts.

1. Full sparse cells use the token `4 * column_gap + 2 * (h > 1) + new_row`. A new row adds a positive row gap. It resets the column base to zero. A nonsingleton adds h minus one. Both gaps are positive and the first cell must start a row. A one-byte token with no extra fields is possible. Because the token is at least four, its first encoded byte cannot be 0 or 1.
2. For a nonempty adaptive frame, a leading byte 0 or 1 after the occupied count selects a paid margin pair. Each axis begins with its number of distinct degrees. In sorted order emit `2 * degree_gap + (endpoint_count > 1)` and, when the flag is set, the endpoint count minus one. The endpoint count is the edge mass divided by that degree. Both sums of decoded masses must agree. Let a and b be the minimum row and column degrees. Remove row a and column b.
3. Marker 0 stores the occupied interior count and the full sparse codec on translated coordinates `(d-a, e-b, h)`. Marker 1 stores every interior h including zeros in row-major order over the two lists of degrees excluding the minima. The frame carries no stored query answers.

For each frame the builder materializes the full sparse and sparse-interior encodings. It materializes the dense candidate if the prefix plus the area can win. Every value, including zero, costs at least one byte. This test cannot discard a strict improvement and avoids expanding a large sparse rectangle. Choose the smallest physical candidate, breaking ties by full sparse, sparse interior, dense interior in that order. Full sparse bytes work directly in the adaptive wire with zero selector surcharge. Both files have exactly twelve bytes of global overhead. Therefore the adaptive wire never exceeds its matched sparse baseline. There is no optimality claim over other pivots or codes.

`frames.tsv` reports frame, n, nnz, row and column class counts, occupied interior cells, full sparse bytes, bytes of both margin sections, complete candidate sizes, selected bytes and label. Numeric costs include the frame occupied count and any tag and margins where applicable. The separate margins column is already included in both pivot candidates. A dash means the candidate is absent or pruned. Empty frames use exactly one byte in each wire. Verify the physical files with `12 + sum(sparse)` and `12 + sum(adaptive)`. Auxiliary reports are reproducibility artifacts outside both payloads.

## Correctness and scope

After subtracting all interior masses, each nonpivot row has only column b available and each nonpivot column only row a. Emit each positive remainder once and charge it against the corresponding pivot axis. Both remaining corner masses must agree and be nonnegative. Emit the corner only when positive. This establishes existence and uniqueness of the decoded border, even if the original corner is absent. Preflight also checks nnz, canonical bytes, gap and arithmetic limits and trailing data. A syntactically valid changed image requires an external hash or full source comparison to detect.

For a single Q11 scan, let R and C be the masses on both axes. Expansion around the minimum degrees gives

```text
Q11 = n a b + b sum_d R[d] (d-a) + a sum_e C[e] (e-b)
      + sum_interior h[d,e] (d-a) (e-b).
```

Every term is nonnegative. The first three terms are available from the two streamed margins. The last uses only the translated interior coordinates. No border needs reconstruction in this mode. Sparse-interior Q11 needs no per-axis vector. Dense Q11 retains the axes for coordinate lookup. The batch mode reconstructs the border for support-dependent predicates and the maximum. It consumes sparse-interior cells through binary searches of the sorted axes. This extra work can lose on latency even when the wire saves bytes.

Each completed batch includes `qij = sum h d^i e^j` for 11, 21, 12 and 22, `sum h (d-1)(e-1)`, masses for d=e, d<e and both degrees at least 16, and the maximum occupied product with empty maximum zero. Multiplicities matter in every sum. Products of two u32 degrees and one u64 mass fit u128. Larger products and sums are checked. Exceeding the batch arithmetic domain fails even the preflight for Q11. Frame n is u64. The run-wide Q11 sum must fit u128.

With k occupied cells and r,c degree classes, pivots store both axes. Sparse-interior batch work is O(r+c+k log(r+c)), dense batch work is O(r+c+(r-1)(c-1)). The dense area of a selected frame is below the size of that frame's full sparse encoding. Single scans have linear work in encoded bytes. Sweep scratch is O(max r + max c) across frames. Build and preflight additionally hold per-frame cells, ordered maps and candidate byte vectors. The tool admits at most 65,536 frames, 8,388,608 occupied cells per frame, 131,072 classes per axis and 512 MiB per wire. These are format tool limits. They do not enforce an OS memory budget or timeout. Use separately supervised processes on trusted files.
