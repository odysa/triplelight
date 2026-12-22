# Exact lifetime peaks with a partial matching of omitted requests

When two ordered domains share identifiers, a reflexive path can
settle the equal pairs before the remaining product runs. If each
axis has one clock per distinct identifier, those omitted positions
form a partial matching in arbitrary orders. This note prices the
remaining clocks under the [fixed object model](crj-lifetime-chains.md).
It permits unequal domain lengths, coincident final events, several
triggers and owners per allocation, and partial refunds.

**Given the omitted pairs and charge records, neither the grid nor
its axes need to be enumerated to compute the exact peak.** For `H`
omissions, `q` objects and `p` total trigger and owner incidences, build
the price projection in expected `O(H+p+q log(2+q))` work. Each budget
test then takes `O((1+q) log(2+q))` work. The stored input, projection
and compressed release witness take `O(1+H+p)` words. The expectation
concerns dictionary operations. The sweep is deterministic. Count
one word per coordinate, index or accumulated charge and take
arithmetic on these words as unit cost. The reference Python code
uses machine-sized sequence lengths.

For [arbitrary omissions](crj-lifetime-scattered.md) there is also
a sparse graph construction. The number of remaining order ideals
then governs the cost of the sweep.

```mermaid
flowchart LR
    subgraph Before
        A[Product minus omissions] --> B[Enumerate actual requests]
        B --> C[General terminal partition]
    end
    subgraph After
        D[Two omission dictionaries] --> E[Two border chains and up to two extra events]
        F[Object triggers and owners] --> E
        E --> G[Price only the affected ranks]
        G --> H[Threshold sweep across subsets]
        H --> I[Compressed release order]
        I --> J[Optional physical replay]
    end
```

## What is fixed

Rows and columns are zero-based, of lengths `m,n ≥ 2`. Every real
cell follows earlier real cells in its row and column. No other
order constraints apply. Each distinct event ending at least one
clock is a terminal. A fixed object costs its full positive size on
the first of its nonempty set of trigger cells. All but its fixed
residue is released after the final terminal of its nonempty set
of owners. Each trigger must reach some owner terminal, possibly
itself. **Charge a cell's purchases before its refunds.** Exact
minimization ranges over all legal physical orders with this ledger.
For integral prices, binary search between total residue and total
purchases uses `O(log(2+total refunds))` budget tests.

This is a conditional scheduling model. If grouping introduces
multiple holes in one row or column, the matching premise needs a
new check. If a different order changes traversal, capacity growth,
sharing or retention, the supplied ledger need not describe the new
run. The result gives no bound on reader time or physical allocator
peaks under such changes.

## An implicit terminal partition

For real cells `(i,j)` and `(u,v)`, reachability needs `i≤u` and
`j≤v`. With equal row or column these inequalities suffice. With both
strict, use either intermediate corner `(i,v)` or `(u,j)`. If both
are missing and there is an intermediate row `w`, that row contains
both `(w,j)` and `(w,v)` since each column has lost its one position.
An intermediate column works symmetrically. The sole exception is an
adjacent square with both off-diagonal cells absent. The remaining
diagonal cells are incomparable, since a path cannot leave their
bounding box and return.

Keep the last column as chain A. Keep the last row except its
corner as chain B. Each is a coordinate interval with at most one
position removed. An interior row terminal occurs only where a
row missed the last column. Its column is `n−2`. Symmetrically an
interior column terminal has row `m−2`. Count a coincident terminal
only once. Use a separate singleton for each of these `h≤2` additional
events. Four chains can be necessary. At `5×5` omit `(1,4)` and `(4,1)`.
Then `(0,4),(1,3),(3,1),(4,0)` form an antichain of terminals.

For A, test the first present row at or after `i`. If the adjacent
square exception blocks this candidate, the next one works whenever
it exists. Apply the same rule on B. Return a chain-length sentinel
when no candidate exists. The omission dictionaries allow these
calculations and owner-to-terminal rank lookup in constant expected
time. Test each extra event separately. A chain may be empty.

## Price projection and compression

A release state consists of completed counts `x,y` on A and B and a
set `S` of completed singleton events. For each object record on each
main chain the minimum reachable rank over all triggers, and maximum
owner rank, using `−1` for no owner. Record the union of reachable
singletons and the set of singleton owners. Each trigger must reach an
owner. This is checked against the maximum owner ranks and owner set
**for every trigger** before taking the combined minimum.

Let `BUY` sum sizes of objects for which any reached rank lies inside
the proposed prefix, including the singleton test. Let `DROP` sum the
refunds whose owners all lie in that prefix. When advancing one
symbol from `p` to `p′` the charge is

```text
BUY(p′) − DROP(p).
```

The [terminal order argument](crj-lifetime-chains.md) applies with
cross-chain precedences. In physical retirement order every trigger
forced by the new prefix has already run by that terminal and no
additional refunds have yet occurred. Conversely, a proposed order
can be implemented by serving each terminal's still-unserved
predecessors and the terminal, in topological order. Purchases are
contained in the new forced set and every prior refund has been
made. A planned letter may implement no physical events if another
letter already forced its terminal. These two comparisons prove
equality of the optimal peaks.

On either chain retain only ranks where a projected minimum or
maximum occurs, excluding sentinels. There are at most `2q` ranks on
each. An erased letter changes neither sum. Its charge equals the
settled charge at that state, bounded by the preceding move's peak
or zero initially. Delete such letters for optimization and insert
their run counts before the next retained letter of the same chain
or at the end. Thus at most `4q+h+2` runs represent a complete word.

## Sweeping a Boolean subset and a chain

Project away B. The remaining coordinates form a short chain in `x`
times the Boolean lattice of subsets `S`. Write `r=(S,x)`. For a
projected move `e:r→r′` at height `y`, write its price

```text
E_e(y) = BUY(r′,y) − DROP(r,y).
```

The following comparison also holds when the two projected moves
advance different coordinates. For an earlier move `d` whose source
and target are dominated by those of `e`, and `j<z`,

```text
E_d(z) − E_d(j) ≥ E_e(z) − E_e(j).
```

Indeed the additional purchases from increasing the B prefix are
those triggered there and still uncovered on other axes. They can
only disappear when the projected target grows. Additional refunds
require all other owners already covered. These can only appear
when the projected source grows. All sizes and refunds are
nonnegative.

This is the [Monge clipping argument](crj-lifetime-monge.md) applied
to multiple incoming directions, following the separate queue
derivation in `docs/vldb/lifetime/README.md` at
`1b3b22a0b3ff29f04de48ca8ebb214fdaa18e06d`. Keep only the greatest
reachable `y` at each projected state, or `−1` if unreachable. For
each incoming move let `f` be its predecessor's greatest height.
Find the greatest `j≤f` with an affordable move. When it exists, clip
the path to `f` at height `j`. For every earlier projected step at
`z>j` the current move is too expensive at `z` but affordable at `j`.
The inequality makes the earlier step strictly cheaper at `j`.
Horizontal steps above `j` vanish. So the clipped path is valid.

Enter at the largest such `j` over all incoming moves, then extend
along B until the first unaffordable horizontal step. Any path
ending higher must also have crossed all those steps. This proves
the recurrence, including empty states and ties. At the origin use
ingress zero. Store the chosen ingress and predecessor. To reconstruct
a path clipped at `z`, emit backwards the horizontal excess over
ingress, followed by the projected move at `min(z,ingress)` and
continue with the predecessor clipped at that height.

### Implementing each layer

For a fixed subset keep a base range tree with even positions for
settled B counts and odd positions for charges on the intervening
horizontal moves. An odd position is at least the next even one
because its refund is still withheld. To price the next A move
apply only the new purchases, test ingress at the rightmost
affordable even position in range, then apply its refunds. To
price a singleton move into this layer keep a separate tree using
the new subset for purchases and the prior subset for refunds. Its
A count must be the same on both sides of the test. After selecting
the best ingress, extend on the settled base tree through the first
unaffordable trial, stopping immediately before it.

In these arrays a purchase at B rank `b` contributes from `2b+1`
and a refund at rank `c` subtracts from `2c+2`. A newly activated
purchase on A covers the whole array, so cancel the old contribution
from `2b+1` onward if it existed. A newly eligible refund changes
one suffix, including the whole array for `c=−1`. Each record
causes only a constant number of suffix updates per tree across a
full A sweep.

The trees are built once per budget for each subset and each
incoming singleton edge, `(1+h/2)2^h` trees in all. For `h≤2` this
is at most eight. Each takes linear construction and logarithmic
time per update and ingress or extension query. A layer's trees
can be discarded once its row of greatest heights is saved.

## Replay

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_holes_checks
```

The [implicit map](../bench/vldb/crj/rectangle_proof/lifetime_holes.py)
and [sweep](../bench/vldb/crj/rectangle_proof/lifetime_layers.py)
are compared with [literal orders](../bench/vldb/crj/rectangle_proof/lifetime_holes_checks.py).
The [recorded output](../bench/results/crj-rectangle-proof/lifetime-holes.json)
covers all 3,346 partial matchings on every rectangle with both
dimensions from two through five. The 1,121,338 reachability
comparisons include 1,046 comparable-coordinate failures. For
rectangles of area at most ten, 2,052 fixed-seed profiles price
27,864 legal physical orders. All 52,159 integral budget tests
through their respective total purchases agree. Each of the 5,354
affordable cases was expanded and priced again on actual cells.

The [scale checks](../bench/vldb/crj/rectangle_proof/lifetime_holes_cases.py)
use the [nominal clock and pair fees](crj-lifetime-chains.md) on
selected roles. Each selected row has one shared fee at its cyclic
successor column, moving one more if omitted. A complete physical
expansion costs `O(mn)` work with row cursors. Only the final case
uses compressed replay alone. That replay independently locates
each trigger and owner by binary search on actual terminal
coordinates and reprices the resulting intervals.

| Shape | Omitted | Priced objects | Retained main ranks | Witness runs | Peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| 32 × 32 | 32 | 96 | 62 | 62 | 146,784 |
| 127 × 128 | 2 | 382 | 252 | 254 | 560,016 |
| 128 × 127 | 2 | 383 | 252 | 254 | 570,896 |
| 512 × 512 | 2 | 1,536 | 1,021 | 1,023 | 2,251,104 |
| 1,024 × 1,025 | 4 | 23 | 19 | 21 | 36,128 |
| `2^40 × (2^40+1)` | 4 | 23 | 19 | 21 | 36,128 |

The final two controls both require 385 tree query visits and
884 update visits for the single witness sweep. These counts
exclude tree construction and the separate search for the optimum.
The larger control represents 2,199,023,255,552 terminal events.
Unselected clocks carry no individual fee in these two controls.
