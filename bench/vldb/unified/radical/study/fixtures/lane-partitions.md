# Shared interval compression under an orientation budget

The [direction directory](directory-points.md) compresses the chosen
bits but retains the original permutation. Its lanes control has
a different symmetry. Groups of adjacent slots return to the same
relative positions on **every** permutation step. This allows one
shared interval partition to compress both the original fields and
the marked cycle structure. The partition can also force conflicting
direction choices to agree. This note derives that tradeoff.

```text
Before   posting slot → full cycle permutation + tags → local slot

Now      slot → shared interval rank + offset
                        ↓
               representative cycle + direction
                        ↓
         same partition select + unchanged offset → opposite slot
```

## Relation to prior work

[Barbay and Navarro, Theorem 4](https://barbay.cl/Publications/2013-TCS-OnCompressingPermutationsAndAdaptiveSorting-BarbayNavarro.pdf#page=9)
already collapse maximal strict ascending runs with a source bitmap,
its image and a smaller permutation supporting both directions.
Here we impose a further restriction. Both sides must use the *same*
interval starts, so the stored cycles retain their lengths and the
same offsets throughout the marked walk. A one-step cyclic shift of
N > 2 slots has only two strict runs but admits no nontrivial shared
partition. Two distinct bitmaps are often the better approach.

The condition that all powers translate an interval is also familiar
from periodic components of interval exchanges. See
[Guelman and Liousse, §2](https://msp.org/agt/2026/26-7/agt-v26-n7-p07-s.pdf#page=8)
and [Lapointe on discrete interval exchanges](https://dmtcs.episciences.org/en/articles/4951).
There is no claim of priority for strict runs, periodic components
or ordinary sequence segmentation. The question here concerns the
admissible shared representations of one RDF slot permutation, the
synchronization of its sample marks and its exact directional budget.

## All admissible partitions

Let π be the permutation on N numerical slot indices, where direct
and inverse interpret slot numbers in different RDF orders. An interval
partition is admissible if π maps each entire interval onto one entire
interval in order. A deleted boundary j joins j and j+1. Let D be the
deleted boundaries. Then the complete criterion is

    j ∈ D  ⇒  π(j+1) = π(j)+1 and π(j) ∈ D.

Necessity follows from a unit translation within every interval. For
sufficiency π injects D into itself, so also maps D onto itself. Thus
interior adjacent pairs correspond in both directions, giving a
bijection on the connected intervals. It follows that D is exactly
an arbitrary union of entire π-cycles C satisfying

    for every j in C,  j+1 < N and π(j+1) = π(j)+1.

These cycles are independent binary choices. A cycle with this
property has a successor cycle C+1, translated element by element.
They are distinct since the minimum increases by one, so they are
disjoint. A cycle has at most one such predecessor and one successor.
The cycles therefore form disjoint chains. Call the cycles within
a chain its lanes, in increasing order of minimum slot. A chain of
width w and period L occupies L runs of w adjacent slots. Its
admissible partitions are precisely the consecutive segmentations
of those w lanes, repeated on all L runs. The coarsest shared
partition is unique. Deleting every eligible boundary produces it.

Inspect cycles by increasing minimum slot using a visited bitmap,
testing every required unit rise as each cycle is traversed. A
successful test guarantees that the next lane has minimum one
higher, hence is still unvisited. Discovery takes O(N) probes and
O(N) bits besides the output descriptors. Every partition of a
chain into k segments contributes Lk representative slots. With a
single globally equal width h, the interval arithmetic is just
quotient and remainder. This mode is admissible exactly when h
divides every chain width. All blocks then align from slot zero.

## What survives quotienting

Let sᵣ start interval r, and let σ be the induced permutation on
intervals. For any integer t and valid offset a,

    πᵗ(sᵣ + a) = s_{σᵗ(r)} + a.

One step is the definition, one inverse step follows by bijectivity,
and induction gives the rest. Each segment of lanes induces a cycle
of length L in σ. Its minimum represents the minima of those lanes
because interval ranks preserve order. Consequently the existing
rule of marking every sixteenth slot starting at the minimum on
cycles longer than 16 gives exactly the corresponding marks in
every lane. A gap reversal at a representative reverses the same
interiors on every represented lane. Applying the previous-mark
correction and restoring the offset implements the original logical
permutation or inverse, including terminal and one-slot gaps.
Thus the direction choices of the collapsed lanes are tied **gap by
gap**, while choices on different gaps remain independent.

For a uniformly random permutation, compression by this rule is rare.
For an eligible cycle C of length L, its entries form a nonadjacent
subset of [0,N−2], since C and C+1 are disjoint. There are
binom(N−L,L) possible subsets. For each, choose one of (L−1)!
cyclic orders. Its translated order is forced and the remaining
N−2L points can be permuted arbitrarily. The expected number of
eligible cycles of length L is therefore

    binom(N−L,L) (L−1)! (N−2L)! / N! = (N−L)! / (L N!).

The expected number of removed *slots* in the coarsest representation
is the sum of (N−L)!/N! over 1 ≤ L ≤ floor(N/2), asymptotic to
1/N. In particular the chance of any saving tends to zero. Applying
this as a universal replacement would be poorly motivated.

## A fixed-width cost model

Keep the ordered RDF terms and the two external group directories
unchanged. Only the slot mapping is compared. Assume N fits u32.
Write W(x)=ceil(x/64). Let r be the number of representatives and M
the number of marked representatives. A segment of period L contributes
zero to M when L ≤ 16 and ceil(L/16) otherwise. For this specific
layout use u32 successors, 64-bit mark words with u32 rank bases,
u32 previous anchors and optional direction words, one bit per slot.
A variable interval directory uses one starts mask and rank bases on
the raw domain plus explicit u32 selects. This gives the vector formula

    4r                                      successor fields
    + [M > 0] (12W(r) + 4M)                sample marks and jumps
    + [mixed decoder] 8W(r)                orientation bits
    + [variable intervals] (12W(N) + 4r)   shared rank and select.

A variable lookup reads a mask, rank base and two selects for 20
additional bytes. Equal-width arithmetic needs none. This is a
different physical encoding from the packed point image. It must
be compared with uncollapsed, genuinely uniform direct and inverse
representations using the same primitives. In particular a uniform
inverse representation can store π⁻¹ directly and sample that order.
It need not retain the previous physical orientation's marks.

Within a fixed decoder and interval mode, all representative paths
correspond exactly to the raw paths, and every array has fixed-size
entries. The global absence or presence of marks is invariant.
Hence the profile prices of each orientation for a lane and gap
are independent of segment boundaries. Include the per-lookup
directory and direction charges consistently, or omit constants
common to all candidates. The following optimization concerns
resident vector bytes and forecast service, with construction and
planning charged separately. It does not extend to arbitrary packed
width changes, line prices or cache reuse.

## Exact budget optimization

For lane i, gap j, let aᵢⱼ and bᵢⱼ be the two orientation prices under
the forecast. The cost of any segment [l,t) is

    C(l,t) = Σⱼ min(Σ_{l≤i<t} aᵢⱼ, Σ_{l≤i<t} bᵢⱼ).

In particular the loss compared to independent choices equals

    ½ Σⱼ (Σ_{l≤i<t} |aᵢⱼ−bᵢⱼ| − |Σ_{l≤i<t}(aᵢⱼ−bᵢⱼ)|).

It vanishes precisely when in every gap all nonzero differences
agree in sign. Take the longest such prefix, cut and repeat.
This minimizes parts at zero loss. Every valid first segment ends
no later, and removing the consumed prefix from any optimal solution
leaves a valid segmentation using at most one fewer part. The rule
is linear in the number of supplied lane-gap prices. Combining the
minimum counts over all chains minimizes both r and M subject to
zero loss in this model.

For other budgets the last segment of t lanes in k parts starts
at some l. Compute

    D(t,k) = min_{k−1≤l<t} D(l,k−1) + C(l,t),     D(0,0)=0.

Use infinity for other empty cases. Each segmentation has exactly
one such last start. Conversely appending that segment to an optimal
prefix gives a feasible candidate. With g gaps, prefix sums give
O(gw² + w³) work per chain and O(gw+w²) memory. For g=1 an equivalent
two-state segmentation by final direction takes O(w²) for all k
using transitions with or without a cut. Fold chain options by
min-plus convolution on pairs (r,M), dropping dominated alternatives.
Filter by the exact rounded size formula only after addition. This
last step can have many states and is a small-instance exact method.
Compare equal-width divisor modes and both uniform directions separately.

A linear byte price need not recover every budget optimum. Three lanes
with local excess pairs (0,3), (4,0), (0,3) have optimal excess 4, 3
and 0 at one, two and three parts. Two is strictly best under a
two-part limit. It never minimizes excess plus λ times the number
of parts. The example is realizable up to a common factor using
16-cycles with three direct, four inverse and three direct requests
respectively. The mark-free field walk differs by 60 bytes per
request. All three counts fit in one direction word.

## Independent checks

The [verifier](lane_partitions.py) walks every permutation through
seven slots and separately checks all 347,741 possible interval
partitions. Exactly 7,225 are valid. The cycle choices and
the expected-count identities agree with enumeration. Across
2,048 deterministic synthetic price tables, including ties, the
absolute-difference dynamic program and greedy zero-loss threshold
agree with independent enumeration of every consecutive segmentation.

```sh
python3 -B study/fixtures/lane_partitions.py
```

## Exact budget states without a second growing coordinate

For a variable partition, subtract the shared raw interval directory
12W(N) first. The remaining charged size in bytes is

    c(r,M) = 8r + b ceil(r/64) + 4M,

where b=8 if all cycles are short and 20 otherwise. Whether any marks
exist is fixed by the input. Let z be r modulo 64. Appending a segment
choice that contributes x representatives and y marks increases the bill
by **exactly** c(z+x,y)−c(z,0). This follows by subtracting the same
integer number of full words from both rounded terms.

Consequently the interchain dynamic program needs only the minimum
service cost per (current charge, z), a total of at most
64(floor(B/4)+1) states for residual byte budget B. Merge each chain
by considering all its part counts; retain the cheapest predecessor
for equal pairs. No suffix can distinguish two realizations of the same
state. The zero state must use the same global b value as the rest.
All increments are nonnegative, so over-budget states can be omitted.
Two successive layers suffice for computing the optimum. Recovering
the chosen partitions additionally requires saved decisions, rerunning
parts of the program, or a divide-and-conquer traceback. This is a
pseudo-polynomial bound. In this layout charges greater than the cost
with every lane split can be clipped, making B linear in N.

Charge alone does not determine subsequent costs. For example, with
b=20 the two states (r,M)=(61,4) and (62,2) both cost 524 bytes.
They arise by choosing (2,9) or (1,15) segments in two chains of
periods 17 and 3. A further three-slot segment without marks gives
costs 548 and 568. The latter crosses a word boundary.

[An independent check](lane_budget.py) compares the grouped state
recursion against the product of every part count for 700 systems,
with 38,883 attained sizes in total. It covers both kinds of b,
partial final words and several marked-gap counts.

```sh
python3 -B study/fixtures/lane_budget.py
```
