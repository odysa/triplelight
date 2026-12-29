# Offline checks for directional degree matrices

`check.py` compares a complete `TLPIVOT1` synopsis with one or more `TLGRAM01` artifacts. Run outside all timed scopes. The verifier streams each binary in 64 KiB windows. It needs one build JSONL record per file and no graph, dictionary, workload or third-party package. Success prints one JSON object containing aggregate counts only. A rejection prints a fixed diagnostic and exits 1. Input paths, term identifiers, manifest digests and per-feature results stay private.

## Commands

Use absolute paths for private inputs. Each `--gram` supplies the registered cutoff and core budget independently of the observed artifact. The command below compares the materialized arm and a hybrid arm.

```sh
python3.12 -IBS -Werror check.py \
  --moment "$MOMENT_BIN" "$MOMENT_JSONL" \
  --gram 0 1600 "$EXPLICIT_BIN" "$EXPLICIT_JSONL" \
  --gram 64 1600 "$HYBRID_BIN" "$HYBRID_JSONL" \
  --manifest "$MANIFEST"
```

An independently pinned lowercase `--identity SHA256` can replace or supplement the manifest. Without either option, agreement is relative to the original synopsis. The SHA-256 footer covering each binary body is always checked. To bind the complete files to external commitments add `--moment-sha256 BIN_SHA JSONL_SHA` and one `--gram-sha256 BIN_SHA JSONL_SHA` per arm in the same order. Footer agreement alone provides no external provenance.

```sh
python3.12 -IBS -Werror check.py --moment "$MOMENT_BIN" "$MOMENT_JSONL" --moment-only \
  | cmp - moment-only.json
python3.12 -IBS -Werror tests.py -v
python3.14 -IBS -Werror tests.py -v
```

The archived six-flag synopsis alone yielded 8,604 predicates, 364,795,285 pivots and 48,326 sparse records. The 17,208 diagonal slots sum to 1,863,500,287,392,698. The sum of supports is **1,194,975,258**. A full-scale Gram run remains necessary to check those targets.

## Independent checks

* Require a complete ordered predicate census, common manifest identity, both scan totals, exact dimensions and matching metadata. Fold the sparse records by slot modulo `2P + 2`, where `P` is the predicate count. Both OTHER slots must remain empty. Verify the role, presence flags, cell populations, directional masses and integer support, maximum and square bounds. Compare every folded square to its Gram diagonal and the total support to `diagonal_products`.
* Record the set of occupied cells for each directional feature. Disjoint sets force a zero. Of 148,049,028 strict pairs in the archived synopsis, **69,267,147 must vanish** by this test. Another 20,160 are provably positive because a feature is universal in a cell where its partner occurs. These counts use one transient row of feature bits. Every deferred vector must admit its actual role and flag cell, and deferred counts cannot exceed cell populations. Each explicit entry must share a remaining cell. The verifier requires the implied positives from untouched cells and overlaps forced by residual supports.
* Validate canonical integers, posting rows and degrees, deferred widths and products, residual supports and moments, strict pair ordering, product bounds, tile widths, charged core and file lengths. The memory check targets the tested 64-bit Rust layout with 48-byte moments, 64-byte columns and 24-byte tile slots. Different layouts or capacity rounding may require a separately registered check.
* Compare the five quantities below across arms. For each pivot let `a` and `b` denote total outgoing and incoming mass and `v` the full directional degree vector. The quantities are the strict product operation count and the sums of `a²`, `b²`, `ab` and `(w·v)²`. Deferred contributions come from streamed row sums. Explicit contributions use the residual diagonal plus the strict triangle. A same-side strict entry contributes twice to a square and a cross entry once to `ab`. For the weighted square each strict cell contributes `2 wᵢ wⱼ Gᵢⱼ`.
* A cell with `n` pivots and `s` total feature occurrences has at least the number of strict products obtained by distributing `s` evenly over `n` widths. An upper bound sums the smaller support over each pair, efficiently via sorted supports. These tests constrain explicit work, which the aggregated strict cells cannot reconstruct uniquely. They also enforce the actual peak-width bound.

## Optional stronger equality check

The default weights are one-based feature ranks. `test_cross_arm_limit` retains two distinct matrices with identical role statistics, diagonals and rank projection when `--bits 0` is used. The test includes a different probe that separates them. For a fresh comparison of fixed artifacts, first commit their complete file digests. Then supply `--coefficients FILE` with four independent uniform bytes per directional feature. The program reads unsigned little-endian words and adds one. Keep the file private for replay. For 17,208 slots the file length is 68,832 bytes.

```sh
python3.12 -IBS -Werror - "$NEW_COEFFICIENTS" <<'PY'
import os
import sys
with open(sys.argv[1], "xb") as out:
    out.write(os.urandom(4 * 17208))
PY
```

For two fixed unequal symmetric matrices passing all diagonal checks, the difference of the weighted squares is a nonzero quadratic form. Pick a differing strict entry. After conditioning on all other weights its expression in the remaining two is `Axy + Bx + Cy + D` with `A ≠ 0`. At most one `x` can allow every `y`. Every other `x` allows at most one `y`. For independent uniform choices from `M = 2³²` values the chance of equality is at most `(2M − 1)/M² < 2⁻³¹` for this pair. This bound assumes the matrices were fixed before the draw. It does not cover predictable coefficients or a common implementation error in equal matrices. The check uses exact integers throughout.

## Space and limitations

Binary decoding keeps one cell of sparse moments, feature bitsets, tile indices and a few counters per deferred row. `--state-mib` caps the row arrays separately from interpreter overhead, default 384 MiB. At the archived dimensions these arrays require 20 bytes per deferred row for either probe. Each pivot has at least one feature and each deferred row at cutoff 64 contributes at least 64 extra features. Thus the archived support count limits this arm to 12,971,562 deferred rows, at most 259,431,240 bytes of row state. An over-budget input is rejected before allocation. Metadata is limited to 2 MiB per JSONL record.

Both writers consume a common co-group. Agreement checks the encodings, conservation and matrix consistency. Independent graph or query evidence is still needed for correctness of the shared scan, binding semantics and planner effects. The tiny tests exhaust all 256 two-node, two-label graphs at four cutoffs, cover wide integers, chunk boundaries and anchors, and reject altered censuses, metadata, supports, body checksums and disallowed cell combinations.
