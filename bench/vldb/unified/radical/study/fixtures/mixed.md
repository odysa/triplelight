# Charging a path against individual points

The [staircase](staircase.md) has one incidence representation for all
six orders. Short staircases can cost more in anchors and search
structures than the cells they replace. Instead of partitioning all
cells into as few paths as possible and dropping short paths afterwards,
optimize a **joint** price before choosing any path.

```text
Before   one dictionary → all cells → paths → row and label sweeps
After    one dictionary → weighted cover ┬→ paths → row and label sweeps
                                       └→ points → one slot permutation
              each axis probe merges both streams in increasing rank
```

## Exact linear tradeoff

There are N occupied cells and three permitted unit steps as before.
Partition them into K nonempty paths and R individual points. Let
C(t) be the minimum R+tK over all partitions. For a per-step charge c,
per-point a>c and per-path opening b≥a the modeled price becomes

    c(N−R−K) + aR + bK = cN + (a−c)(R+tK),    t=(b−c)/(a−c).

This includes boundary transitions once. The model does not account
for changing bit widths, nonlinear directories, repeated reads or
peak RAM. The physical costs below are measured separately.

**Established problem.** At integer h≥1 this is the minimum h-norm of
a path partition of a DAG. Charge a path of length l cells min(l,h),
splitting off every short path as individual points. Conversely retain
the K paths and treat each point as a one-cell path. See
[Herskovics, p. 1](https://egres.elte.hu/tr/egres-13-08_November_2014.pdf#page=2),
[Aharoni and Ben-Arroyo Hartman](https://doi.org/10.1016/0012-365X(93)90561-7)
and the [survey on matching and potential methods](https://www.sciencedirect.com/science/article/pii/S0012365X0600358X).
The budget form maximizes coverage by K disjoint paths, also classical
in [DAG packing](https://research.ibm.com/publications/path-partitions-and-packs-of-acyclic-digraphs).
The proof below states the precise tie policy and executable certificate
for this storage layout. We claim no priority for path packing,
assignment interpolation or matching algorithms.

**Matching.** Make left and right slots per cell. A unit step i→j
gives an edge between outgoing slot i and incoming slot j of weight t.
Add self edges of weight t−1. A matching with m edges and R self edges
gives exactly R points and K=N−m paths. Each self edge reserves both
slots. Each regular edge decreases the path count on the remaining
cells by one since x+y increases. Conversely every legal partition
gives this matching. Thus C(t)=tN−W(t), where W(t) is maximum matching
weight. No path record must exist for an isolated point.

**Certificate.** Give left and right vertices nonnegative integral
potentials. On each edge their sum must cover its weight. Summing
potentials bounds every matching by disjointness. Equality follows if
matched edges are tight and every vertex of positive potential is
matched. The [solver](../../stair/cover/price.rs) begins at price zero
with all potentials zero and the empty matching. Only ordinary edges
are tight. Suppose the certificate holds at h−1.

1. In the current tight graph augment the same matching to maximum
   cardinality. Each augmentation preserves matched status for every
   previously matched vertex and uses only tight edges. Thus the
   certificate still holds at h−1 after every augmentation.
2. In the final alternating forest from unmatched left vertices, take
   all unreached left and reached right vertices. Each reached right
   vertex is matched to a reached left vertex, since there is no
   augmenting path. Every edge of the tight graph is covered. There
   is exactly one chosen endpoint per matched edge and no chosen free
   endpoint.
3. Increase those potentials by one and increase the price by one.
   Previously loose edges had integral slack at least one. Previously
   tight edges gained at least one, with exactly one on matched edges.
   This certifies the same matching at h.

This uses the top-weight layer and vertex-cover idea in
[Kao et al., Theorem 2.2](https://arxiv.org/pdf/cs/0011015#page=3).
The retained matching matters. Starting step 1 again from empty can
leave positive vertices unmatched even with maximum cardinality.
On all 65,536 four-by-four masks and h=2 through 5 this restart
violates saturation 1,304 times, first at mask 741 and h=4 in
row-major bit order. The final verifier checks all dual inequalities,
all matched slots, equality on each chosen edge and saturation.

**All budgets.** Write C_h=C(h) and d_h=C_h−C_{h−1}. The matching
returned at h is optimal throughout [h−1,h] by linearity. It uses
K=d_h paths, the largest optimal path count at h. So the chosen layout
keeps length-h ties. A nontrivial path shorter than h could instead be
all points for lower cost. For h>1 every isolated cell in the matching
with self links removed must have used its positive self edge.
For h=1 there were no self links in the initial tight graph.

The slopes d_h decrease weakly. In the next augmentation stage each
extra edge lowers K by one and increases R by exactly h since
R+hK remains C_h. Thus for every integer K in [d_{h+1},d_h] the
least possible point count equals C_h−hK. For K from d_1 through N,
split paths to achieve R=0. At price strictly above the maximum
path length all cells must be points. This also proves the formula

    R_min(K) = max(0, max_h (C_h−hK)).

For related algorithms see [Rosenmann on all cardinality assignments](https://arxiv.org/abs/2104.04037).
The executable returns one layout and all C_1,…,C_h up to the selected
integer price h≤255. The formula only gives a lower bound for budgets
below its last certified slope unless that slope is zero. There is
no assertion that partitions at successive prices are nested.

All ties are deterministic. Process row-major roots and inspect
successors in order (0,1), (1,0), (1,1), self. Apply shortest
augmentations using that fixed adjacency order, then the existing
FIFO topological order. Tolls up to 255 fit in u16 dual arithmetic.
With h layers the tight graphs have at most 4N edges each. The
Hopcroft–Karp bound and at most N successful augmentations in total
give O(N(h+min(N,h√N))) work and O(N+h) words after cell ranking.
The implementation runs full scans even for layers without gains.
Term assignment, point sorting, event construction and opening are
additional.

**Checks.** The [independent oracle](../../stair/cover/tests.rs) on
every three-by-three mask enumerates legal paths beginning at the
first remaining cell, with a separate point choice. All 2,816
feasible budgets agree with the formula and all 4,608 integer price
checks through 9 agree with the executable. Dropping short paths from
the existing minimum-path cover loses strictly on 215 of the 4,608
checks. Mask 15, toll 2, costs 4 that way and 3 jointly. The three cells
of row zero fit one path. The single cell of row one can stand alone.

## Physical image

Both representations share all term columns including OP order.
The path stream uses the same encoding and activation as before
on N−R cells with K paths. It keeps all 19 columns of Sweep even
when K=0. Its coverage check now includes the occupied residual
coordinates. If R=0 there is no extension and older images are read
without any new columns. If R>0 bit 1 of the final header byte is
set. Bit 0 still indicates Sweep.

[Residual incidence](../../stair/points.rs) uses one permutation of
R slots taking label-major order to row-major order, with both ties
in increasing opposite rank. The permutation is constructed from a
sort of R residual cells and a second sort of their position IDs.
The [sampled inverse](../../incidence/permutation.rs) follows the
same 16-step cycle method as the original F grammar. Its marks
and prefix counts are navigation. Its predecessor samples are
charged as replicas. Full inverse slots are never stored.

Each [axis directory](../../stair/points/directory.rs) has a membership
bitmap on all axis coordinates and another marking group starts on its
ordered slots. They have equal popcount. The start bitmap contains
position zero. A complete bitmap is implicit, indicated by a clear
flag. Bits 2 through 5 correspond in order to row membership, row
starts, label membership and label starts. A live coordinate of
zero-based set rank i has slots between start i and start i+1, with
R as the final sentinel. Conversely a slot j has coordinate
select(live,rank(starts,j+1)−1), with exclusive rank. Each returned
slot on the label side maps directly to the opposite slot. A subject
probe uses inverse. The target directory maps that slot to a rank.

The byte inventory is disjoint. For R>0 the permutation and samples
have four column headers of 17 bytes each. The permutation data cost
8 ceil(R ceil(log₂ R)/64) bytes. Every explicit bitmap of length L
occupies two such headers plus the bit words and their prefix counts.
Its word data are payload and the prefixes navigation. Both are
packed by the measured value range, so the upper bound for data plus
prefixes is 8 ceil(L/64) + 8 ceil((ceil(L/64)+1) ceil(log₂(L+1))/64).
The four lengths are S,R,D,R where S and D are total distinct
subjects and PO labels. A single outlier can thus cost Ω(S+D) bits
in this coding. At 4,096 diagonal cells and one extra top-right
cell, price 4, the exact Sweep is 13,991 bytes and mixed 14,623.
The latter includes 68 bytes for permutation and samples, and 620
for the two explicit directories. This failure remains in the tests.

A query merges ascending path intervals and residual singleton spans
with one pending rank. Against paths alone the added work for z
examined residuals is O((1+z) log(2+N)) for directories and at most
16 permutation hops per inverse, plus marks and prefix accesses.
No materialized second list is needed for this merge. Early stop
discards the pending rank and returns immediately. Existing query
buffers for intersections, heaps and SOP reordering remain chargeable.

**Opening proof.** Validate the permutation by regenerating all cycle
shortcuts. Check each directory's two popcounts, first start, rank
samples and padding, and strict increase of both residual projections.
Those checks guarantee residual uniqueness. Check both path projections
as before. In a column, path segments arrive highest subject rank first,
each segment in increasing internal order. To check a new segment
starting at x, pop residual rows ≥x in decreasing order. The segment
must stop strictly below both the previous path start and the least
row just popped. A previously popped row is already at or above the
previous start. Any row remaining lies below x. Hence this test
excludes exactly the cross-stream collisions. Finally require the union
of streams to cover every subject and every label. The extra temporary
state includes a pair of slot endpoints per label (16D bytes on
64-bit), cycle workspace and one inspected residual per current
segment plus the consumed slots. There is no retained expanded graph.

The new tests reopen all 512 tiny graphs at six prices and both
navigation choices, including duplicate triples, zero and maximum IDs,
all six orders, clipped ranges, early terminations and intersections.
They also inject residual duplicates, cross-stream collisions, incorrect
headers, damaged samples and bitmap padding. The first development
run had an incorrect test assumption that x modulo 17 gave many
residuals. It actually produced long diagonal pieces. Multiplying
by 6 before reduction forces scattered residuals in the cycle test.
As before, the source is trusted and these checks are not an
untrusted-input resource bound.

## Structural protocol

Freeze the [worker](../stairs/probe.rs) and [audit](mixed.py) before
the first panel. Use all eleven training graphs and the exact same
18 tail packet, full sweeps, hardware-independent work accounting,
modeled caches and Darwin process observer as the
[first panel](../../results/staircase/panel.md). The immutable
reference ledger has SHA-256
`104fe2f7dd513747a10e12b97381fa479661a7fb040870f3744b7eff06c55bc6`.
All four mixed arms use indexed Sweep and tolls 2,4,8,16 in order on
each graph. No fitted policy. All 44 calls attempt all six orders,
with separate opening, query and peak charges. Compare total bytes
and packet read bytes separately with exact-path Sweep and guarded
reverse F on every case. Do not select by elapsed time. These are
shared-host structural checks and the repeated graphs are training
only. Audit monotonic slopes, matching tie policy, term alignment,
permutation width, framing and all successful order and probe counts.
Retain refusals, errors and omissions in the denominator.

```sh
rustc +1.100.0 --edition=2021 --cfg 'feature="footprint"' \
    --cfg 'feature="stair-frontier"' -D warnings -C overflow-checks=on \
    -O study/stairs.rs -o "$worker"
digest=$(shasum -a 256 "$worker" | cut -d' ' -f1)
nice -n19 python3 -B study/fixtures/mixed.py "$ledger" \
    --exe "$worker" --sources "$root" --sha256 "$digest"
python3 -B study/fixtures/mixed.py "$ledger" --sha256 "$digest"
```
