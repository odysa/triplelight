# Reverse joint-degree oracle

`main.rs` is a standalone Rust 2024 program for 64-bit Unix. Its only inputs are the command `build SEG OUT`, the path of an authenticated immutable TLSEG001 image, and a new private output directory with an existing parent. One successful invocation creates `OUT/joint.bin` and `OUT/direct.tsv`. There is no normal stdout. Accept both files only after successful exit and independent comparison. Any refusal invalidates the entire run. A failure can leave a partial directory. The binary count remains `u32::MAX` until all frames, the input identity check and TSV synchronization have succeeded.

## Independent reduction

The subject axis S is sorted in forward slot order. A bit marks each run's last slot. Two cross-word end positions per 64 slots suffice to recover a subject's original degree by finding the enclosing consecutive boundaries. The E axis gives cumulative posting ends. Within each object posting, visit inverse slots V in order, taking the identity when V is absent. Reject out-of-range or repeated slots, repeated subjects even at distinct slots in one posting, descending subjects and incomplete coverage. Exactly n distinct claims prove a permutation. Canonical identity inverses must be absent. The oracle never reads the forward label payload F.

For an edge, d is its original subject degree and e is its original object degree. One reduction visits every edge and adds integer moments directly. A separate accumulation counts occupied (d,e) pairs. A 64 by 64 cache of partial counts flushes collisions to a sorted map. Re-evaluate all aggregates from the occupied cells and require equality. The grouped wedge check uses `q11 + n - sum_rows d² - sum_columns e²` and verifies both degree moments against the independently scanned axes. A direct term has at most four u32 factors and fits u128. All moment additions and potentially wider grouped multiplications are checked. Other counts are bounded by n and axis squares by n².

The binary layout uses little-endian integers without padding. The first eight bytes are `TLJDM001` followed by a u32 frame count. Each zero-based directory frame has a u32 ordinal, u32 number of cells, u64 edge count and exactly that many positive cells (u32 d, u32 e, u64 frequency) in strictly increasing lexicographic order. The TSV uses LF endings and unsigned decimal integers. For each frame `qij` sums $d^i e^j$ over edges. `wedge` sums $(d-1)(e-1)$. `balanced`, `upper` and `hubs` count edges satisfying $d=e$, $d<e$ and $\min(d,e)\ge16$, respectively. `maxprod` is the largest $de$, with empty maximum zero.

## Reproduction on synthetic inputs

Use a fresh private work directory in `W`. Run from this source directory.

~~~sh
set -eu
umask 077
rustc --edition 2024 -D warnings -O -C overflow-checks=yes --test main.rs -o "$W/unit"
"$W/unit"
rustc --edition 2024 -D warnings -O -C overflow-checks=yes main.rs -o "$W/reverse"
python3.12 -IBS -Werror fixture.py "$W/tiny"
for name in graph unused-f
do
    "$W/reverse" build "$W/tiny/$name.seg" "$W/$name"
    cmp "$W/tiny/joint.bin" "$W/$name/joint.bin"
    cmp "$W/tiny/direct.tsv" "$W/$name/direct.tsv"
done
while IFS="$(printf '\t')" read -r name reason
do
    if "$W/reverse" build "$W/tiny/$name" "$W/$name.out" 2>"$W/$name.err"
    then
        exit 1
    fi
    grep -Fq "$reason" "$W/$name.err"
done < "$W/tiny/refusals.tsv"
if "$W/reverse" build "$W/tiny/graph.seg" "$W/graph" 2>"$W/existing.err"
then
    exit 1
fi
cmp "$W/tiny/joint.bin" "$W/graph/joint.bin"
cmp "$W/tiny/direct.tsv" "$W/graph/direct.tsv"
~~~

The known-edge fixture gives 521 frames, 7,023 edges and 1,539 occupied cells. It includes every nonempty binary three-by-three matrix, literal q22 assignments with replacement, high unsigned term IDs, self-links, a duplicate eliminated by set semantics, length and posting boundaries, both inverse modes, transposes, degree 15/16/17 controls, cache collisions and a switch preserving the margins. Eleven malformed images test active-axis refusals. `unused-f.seg` deliberately replaces F by zero labels while retaining its length. This *invalid* image is exclusively a test of independence from F. Use `graph.seg` for the paired builders.

| Tiny file | Bytes | SHA-256 |
| --- | ---: | --- |
| graph.seg | 191856 | daf7093922e592d5d3487e162197cd76f41fe29fc0324990aef7ad9378d8cbdb |
| joint.bin | 32972 | 1ecb4b19c98402aeb7bb16fd3e34679dde0eae5b58de8ff2c765dd7074ad0e58 |
| direct.tsv | 15713 | c59473e35642d6825bee52dab03cef21a45e1ad9232a650281b7fa590eeed821 |

## Limits and provenance

The supervisor must verify the original graph and exclude writers. File identity checks alone cannot establish authenticity or equality of F and V. Two orientations may agree on all degree cells even if their neighbor lists differ. This oracle checks counts and incidence projections. A full membership comparison remains a separate requirement.

The decoder admits at most 10,000,000,000 file bytes, 100,000 frames, 1.3 billion edges, 300 million edges per nonempty frame and 3 GiB per compressed frame. A zero-frame image yields a header-only TSV and an empty binary directory. Row lookup requests 24 bytes per 64 slots, at most 112,500,000 bytes for one frame. Additional storage includes 4,096 partial bins, a sorted map proportional to occupied pairs, up to two 32 KiB buffers per active cursor, output buffers and allocator overhead. There is no claim of fixed total RSS.

The streaming decoder `seg.rs` derives from `residualoracle1155/seg.rs` (SHA-256 `e54869c2985360d521041e26743f57294082e3982b33022264413e6c924bd526`). Only the F field and its retention were removed. The synthetic encoder `pack.py` is byte-identical to `supporttruth1179/pack.py` (SHA-256 `97395d7553d5504c165e7ff8cee6a6abe96e667e0b3c57dd779f0466c7822bbf`). The reverse lookup, direct and grouped reductions, output writer and known-edge suite are local to this packet.
