# Reuse bridge counts across outer predicates

The slow linked group queries repeatedly recover a bridge object and
look up its degree under another predicate. What if a build can pay for
that composition once? This experiment measures an extra aggregate
index for two fixed predicate pairs. It does not replace the base
adjacency. It uses a standalone Rust kernel over integer projections of
the full 1,253,567,798-triple WDBench HDT.

## Scope and exactness

Let B be a bridge predicate and R an independent outgoing arm. For
each subject s in B order define

    base(s) = |B(s)|
    weight(s) = sum over v in B(s) of |R(v)|
    count(s) = left(s) × weight(s)

Here left is either membership in the class Q5 or the degree of another
independent leaf. Fixing s and v, each left solution combines with each
right solution exactly once. Summing the disjoint choices of v gives
the formula. The kernel omits groups with zero count. The inner sum
must fit u32 (checked), so its product with a u32 left degree fits u64.
The rule excludes shared leaf variables, DISTINCT, OPTIONAL, extra
filters on the bridge endpoint and plans that need its identity.
Projection keys and base row boundaries must come from the same ordered
snapshot. Edits to B or R invalidate this version.

The materialization depends only on B and R. Cases 435 and 144 use
P19 followed by P625 but differ on the left. Their independently built
byte sequences match exactly. Case 151 uses P106 followed by P31.
This is a specialized materialized aggregate, related to join
precomputation. The experiment makes no priority claim for that idea.

## Two encodings

The first version selects, per 256 rows, unchanged base degrees, a
32-byte exception mask with unsigned variable-length replacement values,
or an entire variable-length column. Only 92,420 of 2,794,107 rows
differ from base for P19/P625. For P106/P31 the number is 4,460,243 of
6,468,378. Branching per row lost to direct probing on 151.

The revision chooses a list of (byte position, replacement) pairs or
128 bytes of packed four-bit weights with larger values patched by
position. One header byte indicates the mode and patch count, with a
second count byte for 127–256 dense patches. A short last block uses
the base row count. The reader reconstructs 256 u32 values in a 1 KiB
buffer. Building reads every bridge edge and every needed right degree.
Ordered scans consume blocks sequentially. There is no seek directory.

## Results

Median milliseconds over all six orders of three methods per process,
Apple M1 Max, rustc 1.100.0, release with rustc -O. Direct scans adjacency
and looks up a dense right degree for every object. Raw scans an
uncompressed precomputed u32 measure. Both builds use the same left
merge and ID checksum. The timed kernel processes all bridge subjects
even if the left side is selective. Each build has its own controls.

| Case | Direct 1 | Raw 1 | Mask 1 | Direct 2 | Raw 2 | Patched 2 |
|---|---:|---:|---:|---:|---:|---:|
| 151 | 38.146 | 15.986 | 40.844 | 39.404 | 15.529 | 24.133 |
| 435 | 34.830 | 16.946 | 23.754 | 34.352 | 17.327 | 22.178 |
| 144 | 32.496 | 16.716 | 22.523 | 32.224 | 16.130 | 20.591 |

| Extra bytes per pair | Raw | Mask | Patched | Patched build ms |
|---|---:|---:|---:|---:|
| P106/P31 | 25,873,512 | 5,119,175 | 3,139,720 | 62.4 |
| P19/P625 | 11,176,428 | 440,711 | 189,743 | 24.4–25.8 |

The two patched payloads together add 3,329,463 bytes, versus
37,049,940 bytes for raw u32 columns. Raw is fastest in every case.
The smaller representation wins against direct on all three cases in
the second build. Assuming these medians persist and excluding initial
projection, the marginal build would need five uses on 151 and about
three on 435 or 144 to amortize against direct. This estimate excludes
invalidation, storage traffic and contention. It is not a planner rule.

These are warm kernel measurements. They exclude HDT projection, parsing
SPARQL, opening the graph, reconstructing subject IDs, dictionary decoding
and delivering each result to the application. Neither the observed
milliseconds nor the 1 KiB scratch size is an end-to-end engine result.
Both versions retain uncompressed inputs and the verification harness
also stores complete output vectors. Process peaks include those costs.
The original two-second failures stand.

## Verification

Run `python3 -B bench/results/bridge-degree-residual-01/check.py`.
This checks rotations, aggregate totals, digests and recorded shared
payload hashes, then compiles both codecs for a generated boundary test.
For full replay on a little-endian Mac, use
`bash bench/results/bridge-degree-residual-01/run.sh /absolute/path/wdbench.hdt /new/output/path`
with the [pinned graph](../wd-values-01/README.md). The C++ reader is
specific to the authenticated HDT file. Keep assertions enabled.
Each Rust version compares every precomputed output pair to direct
evaluation outside timing. The replay also compares both versions'
binary outputs and decodes subjects through the original HDT dictionary.
Sorted IRI/count SHA-256 digests must agree with the [earlier independent
audit](../embedded-star-groups-01/decoded.sha256).

Each TSV records case, pass, mode (0 direct, 1 raw, 2 encoded), ns,
emitted groups, sum of counts and a lightweight checksum for timed
iterations. Full equality checks happen separately. See project.log
for extraction cost and each case log for process memory and build time.
