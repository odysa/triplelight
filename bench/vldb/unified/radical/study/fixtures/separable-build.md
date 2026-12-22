# Streaming construction of six-order blocks

The [range theorem](separable.md) applies to one tree. Here we
allow arbitrary input and cut the canonical row stream into blocks.
We give a linear comparison-time compiler with short cut witnesses,
a one-pass memory obstruction and a linear extension for paid
boundaries. The compiler targets binary separable blocks. Greater
fanout in the range theorem does not automatically inherit these
construction guarantees.

```text
Earlier   sort each order → rank permutations → common interval analysis

Here      ascending distinct triples → stack of subtree bounds
                                         ↓
                  minimum number of blocks + obstruction per early cut
                                         ↓
              merge neighboring views → admissible starts → paid cuts
```

## Which splits are legal?

Take distinct points in strict canonical SPO order. For x preceding
y, let c(x,y) denote the directions of the pair in all six
lexicographic orders. Using each order's comparison, a direction
says whether x precedes or follows y. A legal split has the same
c(x,y) for every cross pair x in its left part, y in its right.
Both parts must themselves be legal blocks. A singleton is legal.
Each target order can then be produced just by swapping children
as directed at each node. Deleting any subset preserves legality
after dropping empty children and contracting unary nodes.

Only seven directions occur. Compute the signs of y−x, taking
comparisons to avoid overflow. If all changes are nonnegative,
every order agrees. Otherwise the changes have both signs. In
such a mixed vector a nonzero coordinate fixes the direction of
both orders led by that coordinate. A zero leaves two opposite
directions. Thus every mixed vector can be reconstructed from the
six comparisons. There are three mixed vectors with one tie and
three without, after fixing SPO direction. For a mixed color,
cross pairs must therefore have strictly separated component
ranges in the indicated directions, with a tied role constant on
both sides. For the agreeing color, all left maxima must be at
most the corresponding right minima. The triples are distinct,
so equality on a whole pair is impossible.

Write Ω(A,c) for the set of possible next records q with
c(x,q)=c for all x in A. The tests above express Ω by six scalar
bounds from the component extrema of A. Maintain open and closed
bounds explicitly, or widen the arithmetic by one bit. For a tied
role both bounds must agree, or Ω is empty. Intersections preserve
this box form. Store an attaining point with each active bound.
Failure then yields a witness x, even for repeated coordinate
values. These constant-size operations also work for m fixed
arbitrary total orders if each order keeps its own extrema and
comparisons. No precomputed target ranks are required.

## A stack compiler

**Theorem.** For n ascending triples and an optional cap K≥1, the
minimum number of consecutive legal blocks of length at most K
can be computed in one pass with O(n) comparisons. A binary parse
and a certificate consisting of at most four points per cut can be
emitted in the same bounds. The live stack occupies O(min(n,K))
words for fixed orders. Without a cap take K=n for nonempty input.

Keep the rightmost leaf r separate. A stack from bottom to top
holds disjoint preceding subtrees F in canonical sequence. Its
meaning is the right-associated tree

    (F₁, (F₂, ( … (Fₕ,r) … ))).

A frame stores its subtree, its label a for the displayed split,
the box obtained by intersecting Ω(F,a) over the stack up to that
frame, and extremum witnesses. In particular c(x,r)=a on F.
We maintain one more invariant. For every nonsingleton F,
the color between its first and last leaves differs from a.

To append q let d=c(r,q), and let R initially be the singleton r.

1. While q violates the top cumulative box, inspect the top frame
   F with its label a. If q also violates Ω(F,d), reject the
   extension. Otherwise pop F and replace R by (F,R) with label a.
2. On success push R with label d and its new cumulative box,
   and make q the separate leaf. On failure, finish R with all
   remaining frames in pop order. Emit that block, then start
   anew at q. A full K-leaf block ends without testing the next
   item. Finish the stream with the same closing operation.

Each pop makes a valid old subtree. After success, q agrees
with the prescribed splits of all remaining frames, and every
point in R compares to q with color d. The last frame popped,
if any, had an individually violated old constraint because
the shorter cumulative stack now accepts q. Its label a thus
differs from d. The first leaf of R lies in this frame and the
last is r, proving the extra invariant for the new frame. With
no pops R was a singleton. One frame is pushed per successful
extension and popped once. A group of arbitrary length in the
stack does not need a scan to test its cumulative box. The
parse can be emitted in postfix order as frames close.

### A rejected append cannot be repaired by rebracketing

Let F be the first failed pop. There is an x in F or an earlier
frame with c(x,q)≠c(x,r), from the cumulative violation. There
is a y in F with c(y,q)≠d. Consider the LCA of r and q in any
hypothetical extended parse. Because r and q are the last two
leaves, this node consists of a suffix ending in r and a right
child q. A prior leaf t inside that suffix must have c(t,q)=d.
A leaf outside must have c(t,q)=c(t,r).

If either x or y satisfies neither alternative, that point with
r,q is a three-point obstruction. Otherwise x must be inside,
y outside. If x precedes y, the four points x,y,r,q already
contradict the suffix condition. The remaining case is y<x.
Then both are in F, whose old label a differs from d. Let u,v
be its first and last leaves. If either endpoint violates both
alternatives we again have three points. If u is forced inside,
u,y,r,q contradict the suffix condition. If v is forced outside,
x,v,r,q do so. Finally u can be forced outside and v inside.
This requires c(u,v)=c(u,r)=a, contradicting the additional
invariant. The latter witness is u,v,r,q. Every contradiction
uses only the listed leaves and their order, so it persists
under any parse of a larger interval.

An overflow of K instead certifies a cut by the endpoints of a
K+1-record interval. Every rejected extension or overflow needs
some cut between its extreme witnesses. These gap intervals lie
inside the completed block plus the first leaf of the next one,
hence use disjoint sets of gaps. The greedy cuts attain their sum.
This is a certificate for a global minimum number of blocks,
even when a different optimum cuts at different gaps. The empty
input needs zero blocks.

### A one-pass memory obstruction

Even deciding whether one block suffices can take linear words.
Give the stream strictly increasing subjects, a constant predicate
and the following object sequence. Encode a k-subset of [0,U)
by its sorted values 3i+1, append a larger sentinel 3U+1, then
test j by appending 3j and 3j+2. If j is present, the point for
j, sentinel and probes induce object pattern 2413. No cut of these
four points separates both orders. If absent, split at the end
of all values below 3j. The remaining earlier values are all
larger than both probes, and both groups separately increase.
This is a valid tree, covering all six priorities since P is
constant. Omit any empty group.

Thus a deterministic exact one-pass recognizer without rereading
or an external working tape needs at least log₂ binom(U,k) bits
of state between prefix and probes. For U=k² and word size of
order log U this is Ω(k) words. This family uses growing ID widths
in the asymptotic statement. On u64 the finite version applies
when 3U+1 fits.

## The entire feasible suffix window

Cut counts alone ignore repeated headers. Suppose a nonnegative
charge wᵢ is paid whenever a block starts at i. This includes
physical reset costs when a boundary splits a run. Take zero-based
positions. For j≥1 write

    d = c(j−1,j)
    z = largest i<j with c(i,j)≠d, if one exists.

If there is no z, j can join any legal suffix ending at j−1.
Otherwise call [z+1,j] the final interval. Define x as the
rightmost i≤z whose rank in at least one order is strictly between
the minimum and maximum ranks of this interval, or −1 if none.

**Window lemma.** With no length cap, the earliest legal start
Lⱼ of a block ending at j is max(Lⱼ₋₁,x+1), with L₀=0 and x=−1
when z is absent. A cap adds the term j+1−K to the maximum.

Suppose a candidate starts at or before z. In every valid tree,
consider the frames on the rightmost path to j. Each left sibling
has constant color relative to j. The frame containing z ends
exactly there because all later leaves before j compare to j with
color d. Its right child is therefore precisely [z+1,j]. That
interval must be contiguous in all orders within the candidate.
No earlier retained point can lie strictly between any of its
extremes. Deleting j also preserves legality.

Conversely, the previous suffix was legal. Its final part
[z+1,j−1] is legal and appends j by a single split of color d.
Take the previous suffix restricted to the earlier part through z
and the representative j−1. This restriction is legal. Replace
the representative by the just-built final interval. Every older
candidate compares uniformly with this interval in every order
by the absence of an interleaver, so all splits remain valid.
Starting after z only requires appending by d. This proves
necessity and sufficiency. A shortest conflicting window can
also be certified directly. Take x,z,j and a y in [z+1,j−1]
comparing to x differently from j. In the induced order z remains
the last color change relative to j, so y and j cannot be
separated from each other at x. Collapse x=z if necessary.

## Linear paid segmentation

For minimum total charge use the recurrence

    D₀ = 0
    Dⱼ₊₁ = min over Lⱼ ≤ i ≤ j of (Dᵢ + wᵢ).

The lower bound is nondecreasing. A monotone deque computes all
values in linear time, retaining predecessor starts for recovery.
Any fixed charge per record adds a constant. More general nonadditive
coding costs need a separate optimization. In a tie the checker
keeps the earliest attaining predecessor. A greedy count optimum
can lose when a reset destroys a long run.

Computing all windows by sorting every order and using ordinary
range trees takes O(n log n) time for fixed orders. A linear
comparison-time computation is possible without those sorts.

* For each order sweep with two monotone stacks holding candidates
  for the previous smaller and previous greater rank. At j the
  later of those two, when present, is j−1. The earlier is the
  last comparison differing in that order. Take the maximum
  over all orders to get z, treating absence as −1. Each earlier
  point enters and leaves each stack at most once.
* First parse the greedy blocks. For an endpoint j in block B
  only the preceding greedy block A and B matter. A valid start
  cannot lie before A because then the block would contain A
  and the first leaf of B, which forced a rejection or exceeded
  the cap. No x in B can be a forbidden interleaver, since its
  prefix through j is already legal. The first block has all
  starts at zero.
* For each neighboring pair and order, merge the two tree
  traversals linearly into temporary ranks. Also form the prefix
  counts of A leaves in this merge. For z inside the pair,
  two static range extrema give the ranks of the final interval's
  endpoints in that order. Convert the strict interior into an
  interval of A ranks by two prefix counts. The rectangle predecessor
  of [the range theorem](separable.md#rectangle-predecessor),
  with upper bound min(z,last A), is exactly the latest interleaver
  in A for this order. If z is before A, there is nothing to test.
  Take the maximum answer across orders, then the running window
  maximum with the start of A and the cap.

Static LCA and range maxima need only linear preprocessing.
Each greedy block participates in at most two pairs. There is no
comparison sort beyond any input sort before parsing. The total
is O(n) time and O(n) working words for fixed m, even with arbitrary
ties in individual coordinates. The paid algorithm is offline.
For bounded K, overlapping windows of two K-record chunks suffice
for computing all legal starts for the second chunk. Final
predecessor recovery still needs a log of cuts or a separate
reconstruction strategy.

## Independent checks and limits

The inputs cover every subset in three orientations of the
2×2×3 box, all pairs of permutations of length five after fixing
the first rank, all length-seven one-role permutations and 256
extreme-ID patterns. The tied boxes run with and without an active
length-four cap. There are 44,272 cases in all.

* [The stack test](separable_model.py) checks 87,409 blocks in
  all six orders against direct sorting and an exhaustive dynamic
  program trying every binary split. It verifies 31,596 three-leaf
  obstructions, 6,724 four-leaf obstructions and 4,823 cap cuts.
  The lower-bound test distinguishes every subset of sizes one
  through five from a nine-key universe.
* [The window test](separable_windows.py) compares an independent
  sorted-rank implementation and the deque to exact split and
  boundary enumeration. Charging one per new block plus three
  for cutting an SP run made paid segmentation strictly cheaper
  in 3,969 tied-box cases. In 353 of them the chosen cheaper
  solution used more blocks. This is a stylized price experiment.
* [The neighboring-pair test](separable_ranges.py) checks the
  linear algorithm's window identities against the sorted-rank
  implementation on all cases. It uses explicit small tables
  to exercise the logic of range queries, without demonstrating
  linear running time or the compact representation constants.

```sh
python3 -B study/fixtures/separable_model.py
python3 -B study/fixtures/separable_windows.py
python3 -B study/fixtures/separable_ranges.py
```

This argument does not assert new general permutation separability,
forbidden patterns or common-interval recognition. It concerns
direct compilation from raw tied coordinates, a certificate for the
fewest consecutive blocks, and all admissible starts for paid
boundaries. A graph can force many blocks. Repeatedly concatenate
three-leaf obstructions with disjoint increasing ID bands. Each
obstruction needs an internal cut even if neighboring bands can
merge. All costs of locating and merging multiple blocks must
remain visible in a storage experiment.
