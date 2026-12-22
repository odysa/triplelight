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
by considering all its part counts and retaining the cheapest predecessor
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


## Two physical directions as a control

The [standalone implementation](../lanes.rs) compares a single
permutation with a control storing two successor arrays without marks
or tags. This control costs 8r bytes with constant width, or
12W(N)+12r bytes with variable intervals. It always reads one field
after any interval lookup.

This comparison rules out an entire family of apparent wins. Let H
be the largest common width. Any other admissible arithmetic width
h divides H and h ≤ H/2. Its one-direction successor array alone
costs at least the entire two-direction array at H. Every query also
costs at least one field. Thus **no proper arithmetic refinement can
improve the two-direction frontier**. Similarly a variable partition
with r ≥ 3r₀/2 representatives, where r₀ is the coarsest possible
count, costs at least the coarsest variable dual and has identical
directory charges. This still leaves room for small local splits
on highly unequal families. It does not rule out duplicated
directions for a subset of the cycles.

## Implementation boundary

```text
Before   raw slots → mathematical cost surface

Now      raw permutation → discover eligible cycles → gap prices
                 │                                           ↓
                 └──────→ emit chosen frame ← budget frontier
                          ↓
                reopen, check both directions → future traffic
```

This worker holds the two external RDF group structures constant.
It only serializes the bijection on slots. One realizable fixture
uses one predicate, a unique subject and a unique object per triple,
and the subject rank in increasing object order as π. All raw slots
are u32. The 32-byte header comprises TLQS0001 and six little-endian
u32 values for N, r, h, M, decoder number and a reserved zero.
The vector cap applies to the exact remainder. In order it contains
starts mask and rank bases, selects, successors, optional duplicate
inverse, marker mask and rank bases, previous anchors and direction
words. Width zero means variable. Decoder numbers in ascending order
are Posting, Subject, Mixed and Dual. Subject is built by scattering
the entire inverse and constructing its marks afresh.

A mixed lookup pays one direction word. In the ordinary orientation
a forward query reads one field. For inverse queries on unmarked
cycles of length L it reads L fields and L masks if any masks are
present anywhere. In a marked gap of length k, the inverse of the
target of the edge at offset i reads k fields, k−i masks and one
eight-byte previous-mark lookup. The walk to the terminal plus the
walk from the preceding anchor use exactly k fields. The driver
retains the first mark test when entering the ordinary inverse walk.

When flipped, an unmarked cycle swaps the long and short walks,
except that a backward lookup checks both its own mark and its
successor's mark when masks exist. A flipped marked gap reads k fields
for a forward lookup. From the anchor it reads k+1 masks. From
offset i > 0 it reads i+1 masks and one previous-mark lookup.
Backward calls read 20 bytes, except at the first interior position
where the displaced terminal correction costs eight extra. Add the
direction word and any interval directory to these field counts.
The worker runs every source forward and every target backward after
reopening and compares both answers against the input. It also
multiplies the measured counts by the supplied profile and requires
exact agreement with the planner before reading the first new request.

### Controls and limits

* `raw` fixes h=1. `aligned` considers all common widths. `variable`
  uses the shared directory. Append `-posting`, `-subject`, `-mixed`
  or `-dual` to force a decoder. `single` takes the best one-direction
  candidate and `all` also considers dual. Primary order is predicted
  bytes, then resident bytes, decoder number and decreasing width.
  Gap ties favor the ordinary orientation. The local DP breaks ties
  at the earliest final cut, and the sorted global recurrence breaks
  ties at the earliest previous state and smaller part count.
* The mixed variable frontier clips each family at the greedy number
  of zero-loss parts, and at the number affordable above the coarsest
  floor even without further word costs. A prior candidate strictly
  below 32 bytes per call rules out this mode. The frontier sorts
  extensions by size and residue, retaining one cheapest predecessor.
  Backtracking retains one layer per family.
* Input lengths are limited to 4,096 slots and total forecast mass
  to u32. This is a small-instance implementation. It can also
  reject plans at four million local square cells, an 80 million
  transition guard per recurrence, 500,000 attempted extensions in
  one layer or 48 MiB of retained decision storage before extension.
  A work guard is a separate error from an infeasible resident cap.
  There is no claim of a bounded total RSS based on these thresholds.
* The worker reports a conservative peak for planner vectors excluding
  the 12N bytes of raw inputs. It includes descriptor growth overlap,
  all stored price tables, live traceback, merge scratch, prefix and
  interval matrices and recovered starts. Build scratch separately
  charges the selected masks, one seen bit per representative rounded
  to words, a full cycle buffer and anchor pairs. The selected starts
  count again in resident bytes. Serialization and parsing each hold
  one frame concurrently with the index. The input remains live
  through verification. A vector upper bound is therefore 12N plus
  the maximum of planner scratch, resident plus build scratch, and
  twice resident plus 32. Fixed struct bytes, stack, command strings,
  allocator metadata and OS buffers are excluded. Service retains
  only the opened arrays and fixed state.
* The planning counters separate source discovery reads, raw forecast
  reads, gap price evaluations, sign comparisons, local relaxations,
  global attempted extensions and retained states. Building reports
  source, representative, mask and jump-ranking reads and the number
  of rewritten successor fields. These counters exclude scratch
  accesses, sorting comparisons, output writes and framing I/O.
  They do not constitute a complete construction byte charge.
  Service reads count every array field including repeated accesses.

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
  --test study/lanes.rs -o "$OUT/lanes-test"
"$OUT/lanes-test" --test-threads=1
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
  study/lanes.rs -o "$OUT/lanes"
```

The command arguments are two little-endian files (u32 successor per
slot and one pair of u32 direct and inverse frequencies per slot), a
new image path, resident limit and mode. When the ready record is
positive, send nine bytes per request on standard input, consisting
of little-endian u32 queried slot, u32 expected slot, then one byte
zero for direct or one for inverse. A resident refusal writes no image.
The structural frame parser requires whole-source validation before use.
The tests check all permutations through seven at every variable
mixed budget boundary by independent enumeration of raw intervals,
long and short cycles together through period 97, every weighted
position of a mixed 65+16 control, cap edges, malformed inputs,
single-bit perturbations and explicit guard failures.
