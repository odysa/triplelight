# Balancing sparse retained search clocks

We can keep the [dense factor of two](crj-lifetime-balance.md)
on some ordered **non-Cartesian** demands without visiting any absent
partner. Check that each row's last requested column also occurs in
the next row, and symmetrically for columns. This allows arbitrary
interior holes that respect those links. For more general supports
we give an additive bound in terms of delayed refunds and a structural
limitation. Even with binary endpoint charges on a degree-three
tree, the worst-case ratio of *every* deterministic online rule is
unbounded in this model. See [the tree lower bound](crj-lifetime-tree.md).

An alternative [terminal-chain reduction](crj-lifetime-chains.md)
handles shared objects with sparse demand. Two terminal chains
suffice for an exact offline sweep and a factor two online with
immediate price quotes. This includes an omitted final corner when
the other boundary requests are present.

```mermaid
flowchart LR
    subgraph Before
        A[Full product] --> B[Every cell in partner order]
        B --> C[Retire at final partner]
    end
    subgraph After
        D[Two sorted projections of sparse demands] --> E[Check terminal links]
        E --> F[Jump across absent partners]
        F --> G[Run and bill only real cells]
        G --> H[Retire at last real demand]
        H --> I[Keep scalar charge until virtual strip ends]
        I --> F
    end
```

## Model and implementation

The public support is a subset of an `m×n` grid. Remove empty axes,
combine repeated demands and use one position per distinct clock in
each direction. Each row and column must see **all its real partners
in increasing order**. There are no other precedence constraints. In
particular, an upper-left cell need not precede a lower-right one.
A cell is irrevocable. It reveals its two nonnegative capacity
increments and, at either last use, that endpoint's retention. Count
both increments before either release. Each endpoint drops to its
specified nonnegative retention and stays there. Its refund is the
difference. Permanent output fits the same model by folding it into
one clock and its retention.

The realized increments and retentions at a given cell must be the
same in every legal schedule. For example, deterministic interactions
of just its two endpoint tapes satisfy this property by induction on
the partial order. A shared mutable cache, selection of a second payer
on the fly, or allocation triggered by global arrival order could
break it. The prices below count live endpoint charges. Separately
account for common fixed structures, demand storage, arithmetic, and
any work spent finding those demands.

**Virtual order.** Extend the grid with zero-increment cells at all
absent positions. Defer each refund to the end of its full row or
column. Run the dense external rule on these scalar accounts. For
first unfinished indices `x,y`, pay the corner if missing, then
extend row `x` if

```text
S = prior row retentions    + live column charges right of y
T = prior column retentions + live row charges below x
S ≤ T.
```

Otherwise extend column `y`. A fixed opposite tie direction works
too. Handle full-strip retirement immediately. On the physical
tapes, release at the last **real** partner and remember the final
charge and retention even if the virtual strip runs farther.

**Implementation.** A nonterminal dummy arm step changes neither
score nor the focal endpoints. Thus jump straight to the next real
partner along that arm, or to its terminal dummy when none remains.
The next corner may be empty, and an earlier arm payment can already
have served that corner. Track the next unserved real partner of each
clock in both orientations. A real step increments both pointers and
updates the two capacities and external sums in constant time. The
only dummy dispatches are fresh corners and terminal arm positions,
at most `2(m+n−1)` together. Every virtual arm jump is an index
operation, independent of its span.

Given sorted partner lists the schedule takes
`O(m+n+q)` time and `O(m+n)` words beyond input and endpoint tapes
for `q` distinct cells. A source-major sorted stream can build both
lists by appending projections in order with `O(m+n+q)` words.
A genuinely dense factored product should continue to generate
partners implicitly. This sparse experiment does not claim that
materializing a dense request list is cheap.

## Price of delaying refunds

Let `P` and `L` be the exact sparse and virtual dense offline peak
prices. A *terminal* is an endpoint's last real cell. A prefix set
is any downset of real cells in the sparse precedence order. Look
separately at completed rows and completed columns. A completed
endpoint is *pending* if an earlier endpoint on the same side is
incomplete. Let `W` be the greatest sum of pending refunds over all
prefix sets, counting both sides at the same cut. Then

```text
P ≤ L ≤ P + W.
```

The first inequality follows by projecting a dense schedule to the
real cells and releasing early. For the second, take an optimal
sparse order. After each real payment, record every newly completed
**leading** row and column, in order within each side. In other words,
extend each completed prefix as far as possible. At the very last
real payment, append the remaining rows and columns in order within
each side, reserving the very last of each for a joint release.
Neither side can have completed its entire prefix before that step,
since all remaining cells need both an unfinished row and an
unfinished column.

Realize this release word in the full grid. On a row instruction
fill the remaining row from left to right, and symmetrically on a
column instruction. Each batch is legal because the previously
released strips form its entire predecessor boundary. No opposite
endpoint finishes ahead of its instruction, except for the common
last cell.

For any batch caused by sparse step `p`, all its real cells and
those of earlier batches have been purchased by that sparse payment.
Every prior completed leading refund from step `p−1` or earlier has
already been taken. Extra refunds taken in the sparse order are a
subset of those pending just **before** `p`. Charge the dense batch
at its maximum, after growth but **before** its first refund. Its
cost is therefore at most the charge just after sparse growth at
`p`, also before either refund, plus `W`. Several batches may be
triggered by the same sparse payment. Their intervening refunds only
help the dense order. This argument includes terminal growth,
simultaneous drops and a terminal virtual cell carrying zero growth.
It proves the bound without assuming that a sparse order embeds
cell-for-cell into a dense one.

Combining this with the dense theorem gives the observable policy's
physical guarantee `peak ≤ 2(P+W)`. Neither `P` nor `W` is input
to the rule. A shape with `W=0` retains the sharp dense factor of
two. The dense two-by-two obstruction is among the allowed inputs.

### Computing the risk

Call a row *exposed* if any earlier row terminal fails to precede
its terminal in the sparse partial order. Define column exposure
symmetrically. Let `Γ` sum all exposed refunds. Every pending row
or column is exposed, so `W≤Γ`.

A single forward pass suffices for exposure. Maintain the set of
columns of earlier row terminals with **no later use yet**. On
visiting a row remove each of its columns from this set. Mark the
row exposed if the set remains nonempty, then insert the row's last
column. A surviving terminal has no outgoing edge to a processed
cell. Every removed terminal reaches the terminal of the row that
removed it by first moving along the column and then along that row.
It is thus represented transitively by a newer terminal. This proves
the test in both directions, including repeated use of the same
terminal column. A membership array and a population count make both
passes linear in the input size.

Equivalently, there are no exposed rows exactly when each row's last
column occurs in the next row. A missing adjacent link cannot be
bypassed by returning from a later row. If all adjacent links hold,
transitivity gives all earlier terminals. A symmetric test handles
columns. For instance, ordinary contiguous bands with nondecreasing
left and right ends, overlapping successive rows and covering every
column satisfy both tests. The requirement is only on terminals.

For an exact small-instance price of `W`, mark in each terminal the
bits of all predecessor terminals, including itself and any coincident
terminal. For each choice of unfinished row `x` and column `y`,
sum the refunds of later rows and columns whose masks avoid **both**
bits. Maximize this sum. Every pending set is counted with the
first unfinished indices. Conversely, removing the two terminals
and their descendants leaves a downset where all counted terms are
pending, even if still earlier indices are incomplete. The verifier
compares this calculation with direct enumeration of all sparse
prefix sets. These wider masks and pairwise maximizations have no
role in the linear scheduling pass.

### Sorted identity holes

Suppose each axis has at least two distinct literals in the same
strict global order. Omit exactly those pairs with equal IDs,
as after processing the zero-length case of a star separately.
Then `W` is **at most one endpoint refund**. When the greatest
source `a` is less than the greatest target `b`, every row ends in
the last column. Only the column for `a`, if present after position
zero, can be exposed. It lacks the final row, and its successor
if any is complete, restoring every prior link. Exchange the axes for
`a>b`. If `a=b` only the last row and column are exposed. Both
terminals completed implies all real cells completed, because the
penultimate strips end in those final axes and all prior terminal
links hold. Thus the two can never be pending simultaneously. Either
one can be pending alone. This literal result does not assume that
folding aliases preserves the omitted matching.
The [missing-corner bound](crj-lifetime-identities.md) improves the
peak guarantee when the maxima coincide.

### Clip only what is actually released

An optional rule reduces the effect of short-lived terminal growth.
At an exposed terminal let `g` be the growth on that endpoint and
`d` its refund. Remove `min(g,d)` from **both** the virtual growth
and virtual refund. If its prior fee was `A` and its final residue
is `r`, the new charged endpoint fee is `max(A,r)`. The rule
needs only the already committed payment. It still measures and
pays the full physical growth before any release.

Let `W′` be the pending price using these reduced refunds. Let `H`
be the largest simultaneous omitted growth at a cell, adding both
endpoints when relevant. Then the clipped physical peak is bounded by
`2(P+W′)+H`. The reduced sparse instance has optimum at most `P`,
since only the terminal pre-release price decreases. The scheduling
theorem applies to it. At any physical payment, prior real releases
can only help, and the current payment adds at most `H` beyond that
virtual charge. This explains why the additive term cannot simply be
omitted from the argument.

## One missing link can be expensive

Take `n≥4` columns, first one or two full rows, then `n−1` rows
requesting just columns `0,n−1`. Charge each interior column one
unit on the first full row, and each later two-cell row one unit
at column zero. Everything else is free. Drop fully after each last
use. Only the link from column zero to column one fails. The
`n−2` interior columns are exposed.

Sparse optimum is one. Finish the initial full rows column by column,
then take each remaining row and retire it. Padded optimum is
`n−1`. The real cell at the intersection of the last row and
column zero, and each acquisition on the first row, must all be
charged eventually. If the first row completes first, all `n−2`
interior charges are pinned until column zero completes. Its last
cell bills another unit before dropping.
If column zero completes first, all `n−1` later row charges must
overlap. A full row sweep attains `n−1`. Hence
`L−P=W=Γ=n−2`. The plain online rule itself pays physical
`n−1` for a single full row. Clipping reduces that price to one
or two, depending on ties.

With two initial full rows, the positive interior charges survive
their acquisition and clipping changes nothing. Before completing
the first virtual strip the policy alternates between growing the
row arm by one interior charge and growing the column arm by one
later-row charge. Any zero-cost step on the second full row leaves
the comparison unchanged. Thus at least `n−2` units on **each**
arm have been paid and remain live before the strip can finish.
At `n=32,768` the two tie rules pay 65,532 and 65,533 versus
sparse optimum one. This is a limitation of the particular padded
rule. The [separate lower bound](crj-lifetime-tree.md) rules out
a constant for all deterministic policies in the general model.

## Measured logical work

The finite checker used every nonempty support without isolated axes
through `3×3`. Of 327 domains, 81 passed both terminal-link tests.
Each domain had ten profiles, including nonzero terminal residues.
The unmodified padded optimum exceeded the sparse optimum on 1,018
of the 3,270 profiles. In 39 cases the positive difference equaled
the full exposed-refund sum. Computing the simultaneous pending sum
improved the bound in 1,154 cases and gave 119 positive equalities
with the actual price difference. Clipping reduced the number of strict
padded-versus-corresponding-sparse gaps to 273. The same verifier
checks every subset pair of cardinality at least two over six ordered
IDs for the literal identity-hole statement, 3,249 cases in all.

A width-two band `|i−j|≤2` on `32,768` positions per side has
163,834 requests out of 1,073,741,824 possible cells. Both ties
pay a peak of 103 units in the prescribed synthetic profile.
No full array was built at this size. Smaller profiles were compared
with the literal full-grid policy on its exact projected order and
peak, and both offline optima were checked over all respective
downsets.

### Path and bag transfer

The second checker exercises the existing Python model of guarded
path clocks. It compiles a weighted non-Cartesian request stream.
In the one-relation fixtures it prices a star identity once at
the literal level using active-domain membership, then groups only
remaining weights by endpoint owners. For each side the first
observed literal per owner is fixed, with representatives sorted
by ID. A shared outbound role has identical full forward adjacency,
and an inbound role has identical reverse adjacency. Consequently
positive-length existence is constant across each owner pair, even
when its chosen representatives coincide. This argument would fail
for a zero-length shortcut applied after grouping. The test uses
checked unsigned 128-bit accumulation. A production count must
also enforce its output-width contract.

Each real cell runs forward-first simultaneous BFS with retained
literal meetings, in raw or `Marks` mode. The measured charge is
one unit per distinct positive arrival on that role's tape, released
at its last requested partner by actually dropping the tape. Each
schedule must exactly match the original per-cell event sequence,
truth, increments and weighted answer. A separate directed closure
on raw literals checks the latter. The verifier keeps additional
reference logs and lookup state outside this tariff. The result is
about demand and arrival counts, without a memory-in-bytes or timing
claim for the native operator.

The small sweep used all 512 three-literal digraphs, both modes
and both `+` and `*`. Across 2,048 cases the original row order
summed to 7,002 peak units and the plain rule to 7,015. No uniform
improvement is implied. The larger profiles retain regressions too.

The tagged family joins two weighted endpoint factors on a shared
tag. Each tag contributes each available index from `{k−1,k}` on
both sides, each with two literals and alternating positive weights.
Across tags, equal endpoint pairs add. Each source-twin pair points
to a private intermediate, then a common hub, then a target-private
intermediate with two terminal twins. With grouped roles the support
is the linked band `|i−j|≤1`. Raw IDs separating the two sets of
twins leave gaps between partners. The star family is a directed
ring with all endpoint combinations and equality handled before
scheduling.

| Case at size 127 | Cells | Events | Exposed | Row peak | Column peak | Plain peak | Shadow peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tag, raw | 1,516 | 3,038 | 250 | 764 | 764 | 517 | 518 |
| Tag, grouped | 379 | 1,518 | 0 | 8 | 8 | 8 | 12 |
| Ring, raw star | 16,002 | 54,824 | 2 | 13,736 | 13,760 | 930 | 930 |

These are fixed synthetic examples. The two tagged rows have
different clock populations and different event streams. Only
within-row policy comparisons preserve the per-cell event stream.
None asserts that every sparse capacity profile or the tree
obstruction occurs on RDF paths.

The [tree path experiment](crj-lifetime-hubs.md) constructs
the witness edge lists explicitly and verifies the exact offline
arrival peak for one- and two-hub traversal graphs. Its centroid
policy uses only public support and partner order.

## Reproduction and context

```sh
work=$(mktemp -d)
for kind in checks factors
do
  python3 -B -m "bench.vldb.crj.rectangle_proof.lifetime_sparse_$kind" > "$work/$kind.json"
done
cmp "$work/checks.json" bench/results/crj-rectangle-proof/lifetime-sparse.json
cmp "$work/factors.json" bench/results/crj-rectangle-proof/lifetime-sparse-factors.json
```

See the [dense comparison](crj-lifetime-balance.md#relation-to-prior-results)
for signed peak memory and convex bipartite budget antecedents.
For realized prices, padding is a restriction of the feasible
acquisition and refund order. The new question here is how much
can be lost by enforcing that restriction on a sparse partner
sequence and whether an online choice can exploit its structure.
No unconditional claim about prior sparse scheduling work is made.
