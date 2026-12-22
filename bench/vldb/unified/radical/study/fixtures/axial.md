# Axial runs and ordered access from one grammar

The first F grammar builds rectangles of subjects and (predicate,
object) labels. It works well for shared neighborhoods. A broad
ordered scan still pays random ownership and receiver lookups, and
the reverse-only layout adds a sampled walk. Here a different
grammar stores *each point in exactly one run*, possibly along any
of the three axes. This section gives a storage objective and an
ordering condition that can conflict with it.

```text
Before   subject heads ↔ slot map + samples ↔ labels and OP routes

Now      one SPO source → partition by coordinate highs
                                  ↓
          in each page, choose compatible bonds along axis lines
                                  ↓
             order the runs or record a need for local reordering
                                  ↓
               one stream of fixed coordinates + varying values
                                  ↓
       two stable low-coordinate groupings → any of six orders
```

## Motivation from the scale audit

The historical systematic 100M sample was drawn from 1,253,567,798
WD rows with seed 21764. The sampled SPO digest is
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.
The default grammar image was 2,014,798,995 bytes and the runs-reverse
image 1,918,225,589. The **697-operation panel** had a 360 s phase
limit. Runs-reverse spent 320.55 and 350.01 s just opening for the
two proofs. The second was interrupted after 612 verified records.
The first absent slot, zero-based 612, requests 2,975,397 reverse
neighbors. That earlier prefix does not prove a complete run.

The **58-operation broad scan** had its own 180 s limit per launch.
Both runs-reverse proofs stopped before a header was visible.
Default F opened in 30.70 and 33.07 s. It flushed 53 and 3 operations
respectively, stopping before the first result for the full PSO
scan in the forward packet and the full POS scan in the reversed
packet. Each of the completed full SPO and SOP traversals charged
46,827,405,080 nominal index bytes. Those two counts motivate
an architecture with sequential, local checks and no lookup of
the owner of an expanded triple. Later F validators and point sweeps
are separate programs. None of their structural results constitutes
a repeat of the interrupted proof.

## Prior work and narrower question

[Li, Sun and Vuduc's HiCOO](https://fruitfly1026.github.io/static/files/sc18-li.pdf)
already separates block coordinates from local tensor coordinates for
mode-independent storage. [Nisa et al., §4.1 of MM-CSF](https://fruitfly1026.github.io/static/files/sc19-nisa.pdf#page=5)
already assign disjoint subsets of tensor entries to fibers in
different directions, including dynamic length updates. [Mueller
et al.'s Quesadilla](https://arxiv.org/abs/2005.10427) derives minimal
sequences of partial sorting passes from known sparse tensor order.
[Minimum covering run expressions](https://globals.ieice.org/en_transactions/information/10.1587/e77-d_3_317/_p)
already select horizontal and vertical image runs using bipartite
graph methods. Binary cut optimization has a much wider literature,
including [Kolmogorov and Zabih](https://www.robots.ox.ac.uk/~cvrg/trinity2005/kolmogorov_zabih_pami04.pdf).
The [original F survey](../../../../../../docs/unified-radical.md)
covers the RDF indexing context.

We do not claim new tensor blocking, multi-direction fibers,
bipartite cuts or radix sorting. The question here is whether
a set of **weighted adjacencies on sparse lines** can be stored
as indivisible runs in one order that certifies *all* six RDF
traversals, and what a failure of such a certificate costs.

## Page representation

Split each role ID into an ordered high group and a low coordinate.
A tile contains the points with one triple of high groups. Divide
each tile into consecutive pages in a fixed lexicographic order.
The order inside a page may subsequently change. Every page has
distinct points. RDF duplicates are removed before partitioning.
The argument below also works for any strictly increasing per-role
recoding such as dictionary ranks.

An **axial line** fixes two of the three coordinates. Order the
points of each such line by its remaining coordinate. Call two
successive occurrences on that line a *bond*. Its two values can
differ by more than one. A selected bond turns its second point into
a continuation of the first. A point may participate in two selected
bonds on its own line. It may never participate on two different
axes. Exactly these conditions give a partition into disjoint runs.
Indeed a selected component is a contiguous subpath of one ordered
line. Conversely every partition of the stated kind selects just
the internal consecutive bonds of each path. Leftover points are
singleton productions.

One concrete encoding uses 19, 7 and 20 low bits for S, P and O.
A header packs all 46 bits in POS order and two bits for a singleton
or the varying axis. Every additional coordinate occupies d bytes,
with d=3, 1 or 3 for S, P or O. A run has no fixed length limit.
Use the spare high bits in the first varying field of a chunk.
If q=2^(8d−low_bits)−1, a code in [0,q) indicates code+1 fields
including the first and terminates this run. Code q gives q fields
and requires another chunk. Encode a nonfinal chunk only when
more than q fields remain. Noninitial fields have no high flags.
The chunk capacities are thus 31, 1 and 15. Sorting, counts and
range clipping can skip chunks by their bounds. This simple
layout trades a very small predicate continuation for a flag test
on every such value.

An n-point page therefore costs precisely

    6n − Σ selected (6 − d_axis)

body bytes. The role savings are 3, 5 and 3. No endpoint,
last-chunk or page-boundary correction is implicit. Header costs
outside the body are separate. One must also account separately
for the loss of opportunities when pages are cut.

## Optimizing the body

Make one vertex per potential bond with the corresponding saving.
Two vertices conflict if they share a point and have different
axes. The desired partition is exactly a weighted independent set.
There are at most 3n vertices, at most 12n conflicts and maximum
degree eight. At each point there are at most two incident bonds
of each axis. This sparsity concerns shared points only.

For two axes the graph is bipartite. A source arc of capacity
equal to the saving for each left vertex, an edge of capacity
larger than the sum of all savings for every left-to-right conflict,
and a sink arc of the saving for each right vertex give the exact
answer by minimum cut. Retain left vertices on the source side and
right vertices on the sink side. The finite charge is exactly the
saving abandoned. Equivalently this is weighted bipartite vertex
cover. The calculation is also exact for any bipartite connected
component, regardless of the number of axes present.

Let B be the optimal saving without an execution-order restriction.
Let Vᵢⱼ be the best value restricted to one pair of axes. Summing
the projections of an optimum onto the three pairs counts each
chosen bond twice. Hence

    max Vᵢⱼ ≥ 2B/3     and     B ≤ floor(Σ Vᵢⱼ / 2).

This is a guarantee on the saved bytes relative to the all-singleton
page, with no corresponding ratio claimed for total image size.
A second upper bound is one half the sum over points of the largest
incident saving sum on any one axis at that point. Every selected
bond contributes twice. Further nonconflicting choices on an omitted
axis preserve the bound.

## Which partitions admit one execution order?

For a requested role order A,B,C, visit tiles in high A,B,C
order. In each fixed pair of high A and high B, stably group
the emitted records by low B. Concatenate those groups in order
of high B, then stably group the resulting high-A slab by low A.
Emit in that order. The first stable operation is local to one
pair of high groups and the second is local to one slab.

For two records with equal full A and B, neither operation changes
their relative order. Different high C values are already in order.
Within one tile the original **page sequence** orders any such
pair split across pages, since every lexicographic order agrees on
a line. Therefore the only remaining condition is that equal A,B
pairs within a page appear in increasing C. This condition is also
necessary, since both stable operations preserve a reversed pair.
For all six traversals it is exactly the condition of increasing
values on every axial line. Prefix selection and range clipping
preserve it by taking subsequences. With two bound roles both
stable groupings disappear. A tail can be delivered directly.

Two passes here count coordinate groupings. A physical radix
implementation can take several digit passes per grouping.
Under the narrower primitive of stably sorting one entire low
coordinate at a time, one pass cannot suffice in general. In
one tile the stream (1,1,0), (0,1,1), (0,0,2) respects every
axial line. Sorting A alone or B alone or C alone fails to give
A,B,C order. Sorting B and then A succeeds.

Direct every bond, selected or otherwise, in increasing coordinate
order. Contract selected runs and discard internal arcs. **An
indivisible run order works for all six traversals if and only if
the contracted graph is acyclic.** A valid order respects each
remaining precedence. Conversely a topological order, expanding
every run in increasing order, respects all original line arcs.
All singletons work since the uncontracted arcs increase the sum
of low coordinates. The certificate for a stored order only
needs strict increase on each line, so pages can be checked
independently with one boundary comparison between pages.

Three skew rods already show the tension. In the binary cube omit
000 and 111. Group (0,*,1), (1,0,*) and (*,1,0). The first must
precede the second along S, the second must precede the third
along P, and the third must precede the first along O. Every rod
has length two. For unit savings the two three-bond perfect
matchings both have this defect. A universal order saves only two
bonds. The concrete weights also give a loss, from 11 to 10.
These are skew, disjoint rods, so forbidding geometric crossings in
three dimensions would fail.

If local descriptor reordering is permitted, sort runs by their
minimum C before expanding them. Every occurrence of a fixed A,B
line in a run is either the entire run along C or a singleton with
the same C as its minimum. Two different runs touching that line
therefore have disjoint ordered C intervals, by consecutiveness.
Sorting the minima suffices. The physical payload stays unique.
The extra descriptor collection and sorting must be charged even
when the same page would have worked in another direction.

## A sufficient geometric restriction for one physical order

If the chosen bonds use two axes and no two perpendicular chosen
segments intersect geometrically in the same plane, the contraction
is acyclic. Here segment endpoints are occupied positions, and
the test includes intersections at absent positions. This gives
a separate bipartite cut by adding all such crossing conflicts.
There can be quadratically many. Shared-endpoint conflicts alone
can miss a cycle. In one plane take the six positions

    (0,1), (2,1), (1,0), (1,2), (0,2), (2,0).

Select the two bonds across the missing center. The first must
precede (0,2), which precedes the second. The second precedes
(2,0), which precedes the first.

For the proof, a cycle would have to stay in a single plane
perpendicular to the unused axis, since the unused coordinate
never decreases. In that plane expand a quotient cycle into a
closed rectilinear walk. Each inter-run arc goes east or north.
Connect successive arcs inside a run by walking its chosen bonds
in either direction. Subdivide at all geometric intersections.
Oppositely directed traversals cannot occupy the same open segment.
Inter-run arcs are unselected consecutive bonds. A chosen bond
belongs to only one run in the simple quotient cycle and is used
at most once by the direct connector within that run. Thus the
walk contains a nondegenerate simple directed rectilinear cycle.
Such a polygon necessarily contains a west-to-south or
south-to-west turn, since its total signed turn is a full rotation.
Both west and south segments lie on selected bonds. Their common
point contradicts the assumed absence of a perpendicular crossing.

Unlike the shared-point problem this extra restriction may remove
safe packings. On the six positive and negative unit axis endpoints
around an empty center, all three bonds are independent and the
contracted graph has no arcs. A crossing-free pair can select only
one. With unit savings this example attains the elementary
one-third bound from keeping the best single axis.

## Checks

[The independent verifier](axial_model.py) examines every subset
of the binary cube and of a 3×3 plane, testing every bond mask.
It checks 12,643 and 32,090 masks respectively. Of the 1,881 and
6,620 valid ownership assignments, eight and four respectively
have a precedence cycle. All crossing-free two-axis selections
admit an order. All 51,006 scheduled traversals and 3,072
additional multipage, uneven-width tile orders match independent
lexicographic sorting.

```sh
python3 -B study/fixtures/axial_model.py
```

## Rust format and verification

[The standalone worker](../axial.rs) uses [the experimental
grammar](../../grammar/axial/mod.rs) through the common index
contract. It requires a 64-bit host. All policies share the same
reader and `TLAR0001` wire version. The grammar is fixed at 256
distinct points per page except the last page of each tile.
The low-bit choices above use the known scale panel ranges. They
are fixed here, so a repeat on that panel tests execution and
correctness, not generalization.

| Policy | Construction |
|---|---|
| literal | Keep each 46-bit low word as a six-byte singleton |
| posting | Group every S line in the page |
| single | Take the best single axis by exact saved bytes |
| universal | Start with single. Test all two-axis optima, a crossing-free recut if a strictly improving candidate is cyclic, and disjoint missing-axis bonds on the original candidate. Accept only common physical orders |
| scheduled | As above, allowing cyclic candidates and omitting the recut |

An all-compatible page can take all bonds directly. In any tie the
earlier incumbent stays, with S then P then O for one axis, followed
by SP, SO, PO for pairs. An omitted axis can add successive bonds
on one path, so its compatibility test excludes only the endpoints
of the initial pair selection. The unrestricted guarantee above
applies to scheduled. Universal must save at least as much as
single. It need not attain the best acyclic selection.

The builder takes ascending SPO, removes duplicate triples, counts
tile occupancies and scatters packed low words into a contiguous
array. It sorts each nonempty tile once in low POS order before page
selection. It compares high IDs by binary search in each axis catalog.
The input vector, 8N packed bytes, arrays of lengths and offsets,
and six bytes per point plus metadata reserved for the emitted body
can coexist. No second permutation is sorted or persisted across
tiles. The number of crossing tests and arcs in a page-local cut
can grow quadratically. Their cost belongs to construction. RSS includes allocator
rounding, the page workspace, code and any growth slack.

Let Hᵣ be the number of distinct high bases of role r. Use the full
Cartesian table of T=HₛHₚHₒ entries only for T≤max(4096,N/2) and
pair products at most 2¹⁸. For other geometries a sorted list of T
nonempty high triples replaces the catalogs. The fallback constructs
that list by collecting and sorting all N high triples, then reducing
equal runs. It scans the list at request time and sorts matching
reconstructed triples for emission. It can use much more time and
scratch than the dense implementation, even for a seek.

All scalars below are little endian. Besides its eight-byte
signature the header has five u64 words for N, three high counts
and body length. Counts (T,0,0) with T>0 denote the sparse case.
The dense empty image uses three zero counts. The remaining fields
are the high bases, T counts, T+1 offsets and the exact body.
Each nonempty tile contains a mode byte per page. A tile with more
than one page also has a directory of 14 bytes per page, consisting
of its eight-byte exclusive end and a six-byte copy of its maximum
low POS key. The maximum refers to POS order before rearrangement.
For L pages and M pages belonging to multipage tiles, report

    payload    = high bases + 6N − selected saving
    navigation = 16T + 8 + 8M
    replicas   = 6M
    framing    = 48 + L

The copies are charged even though they only guide searches. They
never emit answers. Every point has just one producing run. The
header, all counts, offsets and modes are charged. Parsing an image
copies the encoded body into resident memory and reconstructs the
arrays from their wire columns. For a sparse image the transient
flat words of the high triples can coexist with the decoded table.
A separate size report iterates the tile sizes to charge the pages
and fences.

Opening checks the catalogs, lengths, offsets, total count and all
chunks, including unused bits and termination. It checks strict POS
for modes 0 (literal) and 1 (S runs). For modes 2 (one physical
order) and 3 (scheduled) it checks strict increase along every line
of each projection using a fixed page-local table with linear probing.
Mode 3 sorts descriptor spans by their first value on that axis for
this check. It verifies page extrema against each other and the
fences. Page scratch includes 256 low words, 256 pairs of u16 and
512 projection slots, 7,168 bytes before stack overhead. These are
local structural and ordering checks, not a checksum. Verify image
identity separately. No answers, full permutation, or global inverse
is rebuilt at open time.

### Traversal counters

In a dense ABC traversal, use the primary high base and retain the
other two high ranks together in the upper 18 bits of an eight-byte
scratch word. Group within each high A,B pair by low B, then within
high A by low A. For a one-term prefix flush after the B grouping.
Two and three fixed terms need no grouping. The scratch vectors hold
at most a primary stripe each, before capacity slack. There are at
most 1,024 bucket cursors. The implementation detects already sorted
groups. Otherwise it uses a stable small sort through 20 records,
then one or two stable radix passes, at most ten bits per pass.

* `read_bytes` charges index fields read, including each inspected
  high-catalog entry, size, offset, fence field, mode, run header
  and continuation. It includes repeat reads, even the two high
  lookups when flushing a buffered point. It excludes scratch,
  CPU instructions, resident vector metadata and cache effects.
* `decoded` counts complete triples reconstructed, including any
  buffered in the sparse fallback. Filtering a local value, reading
  a chunk length or accumulating a count is distinct from expanding
  a full triple.
* `sorted` counts inputs to each nontrivial grouping pass, to a
  fallback sort and to each scheduled descriptor sort.
  `buffered` counts appended records and scheduled descriptors,
  scatter writes and copies back. It excludes internal comparisons,
  bucket counters, allocator movement and internal library-sort
  scratch. A sort and a write may charge the same point.
* Intersection uses the common materialized-left fallback.
  Visit, range and seek preserve the stop signal at emission.
  Constructing a stripe or schedule may precede the first answer.

### Reproduction

Run in `bench/vldb/unified/radical`. Source rows for this standalone
check must be strictly ascending SPO, headerless triples of u64
little endian. The library also accepts duplicates. A build creates
a new path. Open validates without reading the original source.
Check reopens and reserializes the image, compares every output in
all six orders against separately sorted source triples, then tests
the lexicographically first longest length-two prefix of each order.
The tests include count, three lower-bound seeks, membership and
self-intersection.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on --test study/axial.rs -o "$OUT/tests"
"$OUT/tests" --test-threads=1
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on study/axial.rs -o "$OUT/axial"
"$OUT/axial"
"$OUT/axial" build universal "$SPO" "$OUT/image"
"$OUT/axial" open "$OUT/image"
"$OUT/axial" check "$SPO" "$OUT/image"
```

The seven Rust tests include an independent exhaustive optimum for
all two-axis choices on all nonempty subsets of a cube and plane,
the three-axis savings guarantee, the skew-rod cycle, every chunk
boundary, multipage fences, sparse and dense u64 extremes, duplicate
inputs, range clipping, early stop, truncation and invalid headers.
The standalone common validator reports 262 datasets. These tests
exercise the format and logical answers, not scale deadlines.
