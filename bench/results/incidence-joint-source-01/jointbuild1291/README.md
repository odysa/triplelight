# Forward degree-pair census and direct query baseline

This standalone Rust experiment visits the forward incidence stream of an enrolled, immutable TLSEG001 graph. It emits one contingency matrix for each predicate and separately computes nine counts directly on the encountered edges. No intermediate join tuples are expanded. The paired reverse experiment should agree on every output byte.

## Build and exercise

Use a 64-bit Unix host, Rust 1.100.0 with rustup, a POSIX shell and shasum. Use a private fresh physical absolute output directory. Verify the detached source inventory first. Only the paired fixture runner needs Python.

```bash
set -eu
umask 077
printf '%s  SHA256SUMS\n' "$PIN" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
sh build.sh "$BIN"
python3.12 -IBS -Werror ../jointoracle1292/fixture.py "$FIXTURE"
python3.12 -IBS -Werror mini.py "$BIN/jointbuild" "$FIXTURE" "$MINI"
```

The smoke runner accepts the paired 521-frame synthetic generation only. It checks byte equality, the no-overwrite rule, query preflight, repeat determinism, altered controls, malformed S/E/F projections, truncation and invalid repetition counts. Additional Rust unit tests cover wide and sparse degree classes, high moments and overflow, wire ordering and cancellation of per-frame errors in equal global totals.

## Acquisition contract

The outer supervisor supplies and authenticates an immutable graph and control file, checks identities before and after, measures process time and peak RSS, and keeps failures. The executable accepts no network or service input. Use fresh output paths. Do not accept the files of a failed process. Build and check are silent on success.

```bash
X="$BIN/jointbuild"
"$X" build "$SEG" "$NEW"
cmp "$NEW/joint.bin" "$REVERSE/joint.bin"
cmp "$NEW/direct.tsv" "$REVERSE/direct.tsv"
"$X" check "$SEG" "$REVERSE/direct.tsv"
"$X" run "$SEG" q11 2 "$REVERSE/direct.tsv" > "$DEST/q11.tsv"
"$X" run "$SEG" batch 2 "$REVERSE/direct.tsv" > "$DEST/batch.tsv"
```

`build SEG NEW` creates the directory exclusively. It writes `joint.bin` and `direct.tsv` only. Binary integers use little endian. The first twelve bytes contain ASCII TLJDM001 and the u32 frame count. Frames are in ascending native predicate order, identified by zero-based ordinal. Each starts with ordinal u32, nonzero-cell count u32 and edge count u64. Then each occupied cell stores original row degree u32, original column degree u32 and multiplicity u64. Pairs are strictly increasing lexicographically. All three cell fields are positive. There is no padding, end marker or trailing data.

`direct.tsv` has an ASCII LF header and unsigned canonical decimal fields separated by tabs.

```text
frame n nnz q11 q21 q12 q22 wedge balanced upper hubs maxprod
```

For each edge let d be the subject's forward list length and e the object's reverse list length for the same predicate. The qij fields sum d^i e^j. Wedge sums (d−1)(e−1). Balanced, upper and hubs count d=e, d<e and min(d,e)≥16 respectively. Maxprod is the maximum d e, initialized to zero. The registered SEG generation contains only nonempty frames. Scores are updated on each individual edge. Products of four u32 factors fit u128. Every potentially larger sum is checked. The matrix supplies only nnz.

`check SEG DIRECT.tsv` recomputes all nine counts on the original graph with cell collection disabled. It verifies the answer vector per predicate. It checks the syntax and range of nnz. Comparing both builder outputs establishes occupancy agreement separately. Neither direct query path opens a joint matrix.

`run SEG q11|batch REPETITIONS DIRECT.tsv` takes an unsigned canonical repetition count from 1 to 64. Standard output has the following LF-terminated tab-separated columns.

```text
trial mode frames n q11 decode_ns bytes scratch_bytes axis_bytes lookup_bytes
```

Trial zero is an unpooled warmup, followed by 1 through REPETITIONS. Every trial allocates fresh lookup structures, decodes S, E and F for the entire graph, evaluates either q11 alone or the nine scores, and fills a fixed answer array. Each answer is compared with the loaded controls immediately after timing and before writing a receipt. The q11 field reports its whole-graph sum in both modes. A failed trial stops issuance. Retain any preceding lines.

The monotonic interval includes degree reconstruction, incidence validation, query arithmetic, output vector writes and release of frame scratch. It excludes graph opening, catalog inspection, loading controls, allocating the result array, checking that array and serializing receipts. Cache state is uncontrolled. Report precheck and trial zero separately. The bytes field is the entire input file length. Axis bytes cover the packed S/E/F directory and data extents visited in a sweep, excluding column headers. A header-encoded constant can have no body. Neither measure is physical disk traffic. Lookup bytes give the largest per-frame degree table capacity. Scratch bytes include those capacities and concurrent cursor buffers. Neither includes the frame catalog, answers, parsed controls, stack, allocator overhead or transient reallocation. Measure RSS at the process boundary.

## Representation and limits

The projection reader in `seg.rs` derives from `marginreal1264/exec/seg.rs` at SHA-256 `537d4533428a25671e77e666864518ddbd7c03e68ec4687d58f043f90b64a988`. It retains the existing frame and axis bounds, omits the sparse reader and inverse-position handle, and exposes S/E/F byte counts. Its trusted-input contract is unchanged. A catalog inspection checks all axis lengths and boundaries. It does not decode V or the object IDs. The aggregate degree-square cross-check is necessary but cannot certify every per-object incidence. Immutable enrollment and the independent reverse comparison matter.

The E cursor yields positive list lengths by successive differences. Column degree classes are interned as u16, with actual degrees held as u32, giving two bytes per object ordinal plus a small dictionary. The subject cursor counts each consecutive equal-key run before the label cursor consumes exactly that many positions. Only one subject of lookahead is needed, even for a very large row. Within each row labels must be in range and strictly increasing. No subject-to-list lookup, inverse slot array or decoded edge vector is required.

If one side contains R distinct positive degrees, at least R(R+1)/2 edges are needed. The maximum frame size of 300,000,000 therefore permits at most 24,494 classes on either side. This bound also gives R C ≤ 2n for R and C distinct row and column degrees. The builder allocates one u32 counter per degree-class pair, admitting constant-time updates after class lookup. It traverses the counters in sorted-degree order and writes positive occupancies only. The dense in-memory working table can approach eight bytes per edge on pathological frames. Sparse output is not guaranteed to be small. The query-only path uses a unit observer with no such counters.

A joint-degree matrix can answer additive functions of the two endpoint degrees for the same predicate. It discards endpoint identity and cannot replace an RDF adjacency index or support arbitrary joins.
