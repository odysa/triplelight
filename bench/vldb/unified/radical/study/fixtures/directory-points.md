# Orienting a point permutation for later requests

This design changes the question raised by the [fixed-trace
counterexample](../../results/staircase/window-points.md). The builder
is given a frequency profile, followed by an arbitrary stream of
lookups. The profile can assign mass to slots never requested later.
A later request can target any slot, with no trace position available
to retrieve a precomputed answer. No profile accuracy assumption is
needed for correct decoding.

```text
Before   fixed trace → plan → instructions → only those requests

Now      profile → group, line and directory costs → minimum cut
                    ↓                                   ↓
         immutable sample marks ← reversed interiors → compact map
                    ↓                                   ↓
                     arbitrary direct and inverse lookups → restore
```

## Compact orientation directory

Keep the [gap reversals](turn-points.md), including the previous-mark
shortcut for every terminal. Every source in one gap has a common
direction bit. At direct slot x consult x. At an inverse target y
consult y if unmarked and its previous mark A if marked. In each case
the consultation location is independent of every direction bit. In
particular, future request frequencies can change the preferred
orientation without invalidating the map.

Partition the N source slots into leaves of 64. Group consecutive
leaves into groups of eight and continue for a fixed number h of
internal levels. The last group at each level may be incomplete.
A node is mixed if its covered slots have both directions. Store
a four-byte code for each root. Code 0 or 1 tells the shared bit.
Any higher code is two plus an index. For a mixed internal node the
index points to a contiguous sequence of child codes. For a mixed
leaf it points to the leaf's eight-byte word. Child and word offsets
are relative to separate arrays. Pad the final word with zero but
ignore the padding for the mixed test.

Every ancestor of a mixed node is mixed. Hence every mixed node is
reachable in this pruned representation. A lookup reads one root
record, one more four-byte record for each mixed internal ancestor
of its slot and one eight-byte payload exactly when its leaf is mixed.
All these charges are additive against the *full* tree, even though
the reader only sees the pruned directory. No rank directory, visits
to another gap or test of the whole group are needed.

Uniform and mixed bitmap blocks are established methods. For example,
[Zombit, §3](https://onlinelibrary.wiley.com/doi/full/10.1002/spe.70019)
uses compact uniform flags and packed mixed blocks. The direct offsets
and finite hierarchy here give a cost expression suited to *choosing*
the bits under a permutation constraint. Recursive spatial subdivision
also has extensive precedent, including the
[k²-tree](https://lbd.udc.es/research/k2tree/).
No novelty is claimed for uniform-block compression.

## Exact deployment price for a supplied forecast

Use nonnegative integral frequencies of forward and inverse slot
requests. The following accounting describes an excursion from an
already validated canonical point image, with a compact directory
available during service and restoration after it. A forecast charges
a location once per request. In addition, restoration charges one
consultation at each origin of a gap with length greater than two.
The existing restoration loop tests whether that gap must change.
No other operation during either transition consults compact codes.
Let T be the total and Tᵥ the number charged in the subtree of v.

The initial movement constructs dense tags using the existing
[whole-image algorithm](place-points.md). Convert them postorder
and emit compact records in level order. W is the number of dense
64-bit words, V the number of nodes in the full forest and U the root
count. Use a temporary byte per node for classification.

1. Read W dense words. Write one byte per node and read one byte
   per nonroot child to summarize its parent. Count mixed leaves and
   children of mixed parents to size the two output vectors.
2. Scan levels in root-first order. Read each classification and
   each nonroot's parent code once, including the suppressed ones.
   Emit the root records and child records of mixed internal nodes.
   For a mixed leaf reread and copy its dense tag word. Discard the
   dense tags and classifications before serving.

Let ρ be an optional nonnegative price per resident compact byte.
A zero price still charges the writes to construct those bytes.
The constant for conversion, lookup and residence is

    8W + 4V − 2U + 4U(1 + ρ) + 4T.

The additional charge for each **mixed** node v is

    internal with d actual children     4d(1 + ρ) + 4Tᵥ
    leaf                                8(2 + ρ) + 8Tᵥ.

The two leaf transfers include the dense reread and the compact write.
Directory arrays use fresh private allocations. The line accounting
applies to the existing packed permutation and its dense scratch tags,
with no simulated invalidations for the newly created directory.

Keep the original general planner's common transition charges.
For each group let A and B be its two local prices *without* consulting
the direction map. The unreversed price includes the extra unmarked
test of the mixed reader on an inverse query. The reversed price
includes changed fragments and dense tag updates. Include ordered path
discovery in both movements. The prior dense key for k > 2 is replaced
by its charged restoration lookup above. Let L_g be the set of payload
lines changed by group g. The variable part of the objective is

    Σ_g (A_g if ordinary else B_g)
       + 144 |⋃_{g reversed} L_g|
       + Σ_{v mixed} charge(v).

Costs for discovering the profile, constructing the network, solving
it and verifying the result must be reported separately. Exactness
concerns this forecast objective. It does not imply that it pays for
the optimizer, predicts subsequent demand, or minimizes measured time.

## One linear-size cut, even with nested levels

Create a variable node for each group. Put reversed choices on the
source side. Standard unary arcs charge A or B, and one implication
from each group to each changed line with a 144-capacity line-to-sink
arc charges exactly the union.

For each node v of the full forest create vertices aᵥ and bᵥ and the
finite arc aᵥ → bᵥ of capacity charge(v). A leaf receives an infinite
arc g → aᵥ and an infinite arc bᵥ → g for each of its source slots
belonging to group g. For an internal parent p and child c use just

    a_c → a_p               b_p → b_c

of infinite capacity. A capacity larger than the all-ordinary cost
suffices. By induction, any reversed slot under v forces aᵥ to the
source side, and any ordinary slot forces bᵥ to the sink side.
Both implications hold on every path from a slot to its root.
Every mixed node therefore pays its finite arc. The assignment
putting aᵥ on the source side iff *some* reversed slot occurs and
bᵥ on that side iff *all* slots are reversed satisfies every
implication and pays exactly those charges. No nonempty node outside
the forest is required. Reachability after maximum flow selects the
inclusion-minimal optimal set of reversed groups.

This is the [Lawler hyperedge gadget](https://link.springer.com/article/10.1007/s41109-022-00483-x)
for all-or-nothing splitting, with shared implications between nested
edges. See also [Veldt et al.](https://epubs.siam.org/doi/10.1137/20M1321048).
The application identifies which slot a query consults and prices
every omitted or retained level before knowing the chosen map.
The nesting uses at most 2N + 2(V−U) implication arcs for the
directory, independent of slot-to-root path lengths. The number
of group-to-payload-line incidences is at most 2N. With one unary
difference arc per group after subtracting its lower local cost,
the network has at most N + 2V + L + 2 vertices and
5N + 3V + L − 2U forward arcs for L possible payload lines.
A direct residual representation is still expensive at large N.

It is unsafe to remove nonpositive local gains as in the previous
closure. Two groups sharing a block can have (A,B) = (100,0) and
(0,8), with a mixed charge 32. Reversing both costs 8. Deleting the
second offer forces at least 32. More generally, unrequested groups
can be necessary for uniformity and cannot be discarded merely because
their profile is empty.

## Independent exact checks

[The verifier](directory_cut.py) enumerates every partition of one
through seven ordered slots, with six deterministic price and incidence
instances per partition. Tiny binary directory levels exercise incomplete
groups and repeated slot occurrences. It compares the value and least
group assignment against explicit enumeration of all direction choices
with directly evaluated mixed indicators. All 6,930 cases and the
unfavorable-local-price example agree.

```sh
python3 -B study/fixtures/directory_cut.py
```

## Prototype interface and memory

The gated [forecast worker](../points/directory.rs) accepts
`forecast IMAGE N S P K PROFILE LIMIT FORMAT RENT`. Formats are
`posting`, `subject`, `dense` and `forest-0` through `forest-3`.
The first two commit to uniform directions without planning. Dense
allows any gap direction with a full bitmap. Forest chooses both
the directions and pruned codes by the cut above. RENT fits u16.
The histogram file contains exactly K little-endian u32 triples
(slot, direct frequency, inverse frequency). Duplicate histogram rows
add. K, N, total frequency and subsequent request count each fit u32.
All scores and feasible flows fit u64 under these limits. The largest
term is the resident price, bounded by 65,535 times fewer than
one billion directory bytes. Each of the O(N) physical visits
touches a bounded number of at most 16-field paths.

Only after installation does the process print and flush
`ready=1` and begin reading stdin. Each request has two little-endian
u32 slot numbers for the source and expected target plus a direction
byte (zero direct, one inverse). Input ends at EOF. The profile
contains no target values, and any valid request sequence is allowed.
Restore and verify the canonical byte image even if checking a
future request reports an error. The installed map is private and
transient. Serialization is rejected until restoration.

With W, U and V as above, L possible payload lines and D =
8 ceil(L/64), let J be the numbers of network nodes and E the forward
arcs bounded above. The optimizing planner reserves

    12K + 8N + 16W + 8V + 24J + 48E

bytes. Include one profile vector, two directional counts per slot,
visited and final selection bitmaps, hit totals and all residual arrays.
For Dense set U=V=0 and use E=3N+L. In addition to 12K retained input
bytes, budget at most 24W+D for installation. Forest conversion uses
8W dense bytes, V temporary labels and at most 4V+8W compact bytes.
Restoration uses the resident map plus 8W+D. These phases are
sequential. Compare their maximum with the established 8W opening
workspace before adding image bytes and the 16 MiB fixed allowance.
The histogram is released before serving and no query list is retained.
The full solver's vectors remain too large for a billion-row deployment.

`applied` includes the two moves, selector, conversion, query traffic
and resident price. Add `planner_reads` and `planner_vectors` to
obtain a total with optimization. Common input, validation and
restoration comparison traffic stay separate. `forecast` is the cut
objective and should equal `applied` only when actual and forecast
access prices agree. Physical tests compare both directions on
all slots, the ordered weighted estimate against actual counters,
minimum and least assignments against exhaustive switching, every
strict RDF order on 256 tiny graphs and one larger graph, invalid
histograms and exact restoration.

## Registered profile and future request comparison

[The driver](directory_points.py) pins source
`723ec3c0bf4967f0dcac1aa8eb1bcddb9d95f1a6` and the six formats
Posting, Subject, Dense, Forest-0, Forest-1 and Forest-2 before
examining the [12 synthetic cases](directory_design.py). Rent is
one byte per resident byte, charged to all deployed direction maps.
This is one deployment followed by restoration. Keep every outcome
including failures. Require 15 GiB free, one low-priority worker,
16 MiB maximum file size, two GiB observed RSS and 180 s per call.
Each graph uses one construction and all six independent readers.
There are no real graph inputs and no tuning from future requests.

Use the empty and singleton controls and one matching-profile calibration.
Else hold out every requested (slot, direction) pair from the supplied
profile. This is a split within a synthetic permutation, including
adversarial direction changes. It is neither independent graph transfer
nor a claim about database workload frequencies. In the 1,024-slot
examples, adjacent groups, congruent cycles and shifted preferences
exercise both uniform and mixed directory regions. Also use incomplete
leaves, one long cycle and random permutations. Placement depends on
a separate profile file. The request bytes on stdin are consumed only
after the worker has printed its ready marker.

[The independent oracle](directory_model.py) uses raw permutation
cycles, full group-to-ancestor incidence sets and individual edge prices.
It checks the forecast and measured costs with all movements, resident
charges, selected counts and capacity bounds. Include two uniform
choices and, separately, an optimistic immutable mapping cache. Give
the cache the exact future workload and as many mappings as the
direction bytes would fit at ceil(log₂ N) bits each, at least one bit.
Each chosen mapping answers both directions. Ignore keys, lookup costs,
cache preparation, hits and rent. Grant the full deployment cost of
the selected uniform direction, without charging any optimization.
Compute the cheapest such uniform choice after removing the most
expensive mappings. This is a strong comparison with simple mapping
caches only. It is no lower bound on arbitrary compressed structures.

Report gain as the cheaper uniform service minus actual deployed
service. For net and cache comparisons charge the optimized policy
for every compiler vector and packed read, even though the baseline
gets free selection and perfect demand. Uniform rows use zero as a
placeholder in the cache column. Profile parsing and standard input
are shared external costs. The optimization bill does include the
worker's validation scan of the profile.

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
  --cfg 'feature="orientation"' --cfg 'feature="placement"' \
  --cfg 'feature="directory"' --cfg 'feature="footprint"' \
  study/points.rs -o "$OUT/forecast"
python3 -B study/fixtures/directory_points.py "$OUT/forest.jsonl" --worker "$OUT/forecast"
```
