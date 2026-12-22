# Exact peak from the cells that grow a clock

A weighted product may need all `mn` pairs but change live capacity
on only `q` of them. Given the list of those **positive cells**, a
budget decision for the [dense lifetime model](crj-lifetime-balance.md)
costs

```text
O((m+n+√(mnq)) log(2+m+n)) time and O(m+n+q) words.
```

The optimum integer peak takes another factor `O(log(2+U))` for
`U` the total growth. A repeated-label hub with 32,768 sources and
as many targets has an exact price of 65,535 distinct live arrivals
on a ledger of 65,535 entries. The product has 1,073,741,824 pairs.
This is an **offline price computation** on supplied or generated
charges. Constructing that input by executing every pair can already
take quadratic work.

We can also [recover an optimal release order](crj-lifetime-release.md)
at a feasible budget while keeping the same linear space bound.
The later [Monge frontier](crj-lifetime-monge.md) replaces tiling
with a single sweep and improves the worst-case decision time to
`O(n+(m+q) log(2+n))`. Both implementations remain available for
independent comparison.

```mermaid
flowchart LR
    subgraph Before
        A[All pair charges] --> B[Every release-grid vertex]
        B --> C[Minimum peak]
    end
    subgraph After
        D[Positive cells and retained totals] --> E[Greedy column stripes]
        E --> F[Scan occupied rows]
        E --> G[Transfer empty blocks by boundary]
        F --> H[Feasible budget]
        G --> H
        H --> I[Binary search]
    end
```

## What the input guarantees

Rows and columns have fixed partner order. All `mn` requests are
mandatory, including each zero-growth pair. A pair reveals the same
nonnegative increments `x,y` in every legal schedule. Charge **both**
increments before dropping either endpoint. At its last partner
each endpoint permanently retains any specified amount between zero
and its own total. No other transient allocation enters this price.

The input is the two dimensions, the ordered list `(i,j,x,y)` where
`g[i,j]=x+y>0`, and the two arrays of final retentions. Require
positive dimensions and distinct cells in row-major order. A
source-major iterator can emit just these entries and the two arrays.
For an unordered ledger, account separately for ordering it. Time
bounds use words covering indices and signed sums of charges, with
constant-cost arithmetic.

For deterministic paired traversal, one forward and one reverse
cursor interact on a pair. Their earlier partners determine both
incoming states. Induction gives the same paid history per pair for
every interleaving. If the fee counts distinct newly reached IDs, a
positive cell needs at least one paid round, so `q≤E/2` for `E` paid
events in a strictly paired traversal. Repeated partners must already
have been combined into weights. The condition needs a full grid of
**independent** clocks after any aliasing. Shared replacement,
order-sensitive allocation or removing even the identity demands
can break the model. See the [sparse-support analysis](crj-lifetime-sparse.md)
for absent partners and the possible cost of reintroducing them.

## The price of a release word

Index cells from zero. State `(i,j)` represents `i` completed leading
rows and `j` completed leading columns. Define `rf[r]` as row `r`'s
total `x` minus its retention, `cf[c]` similarly from `y`. The live
balance and trial prices are

```text
L(i,j)     = Σ_{r<i or c<j} g[r,c] − Σ_{r<i} rf[r] − Σ_{c<j} cf[c]
row trial  = L(i,j) + Σ_{c≥j} g[i,c]
col trial  = L(i,j) + Σ_{r≥i} g[r,j].
```

Allow a step to `(i+1,j)` or `(i,j+1)` when its trial fits the
budget. Deduct the refund **after** the trial. Reachability from
`(0,0)` to `(m,n)` is equivalent to feasibility over all schedules.

* Read off the endpoint completions of any schedule. Each side
  finishes in order, by the order on the opposite final clock.
  Serialize the two releases at the common last cell in either
  order. At every trial, the word buys a subset of what has been
  paid by the corresponding real completion, with the same prior
  refunds. The second step of the final tie has zero growth. This
  proves necessity even if the schedule bought interior cells early.
* For sufficiency, run each remaining row in partner order on a row
  step and symmetrically for each column. The earlier strips supply
  all predecessors. Growth within a step is nonnegative, and the
  trial includes the entire batch before its refund. If an actual
  endpoint finishes sooner, as can happen on the last strip, its
  earlier release only lowers the peak. Empty releases on the far
  boundaries are harmless.

This is the same release normalization used for the
[dense comparator](crj-lifetime-balance.md). It also follows from
an offline reduction to the [convex bipartite budget problem of
Gottschau et al., Section 4.2](https://arxiv.org/pdf/1905.13740#page=16).
The issue here is how to evaluate that order constraint without
expanding the dense release grid.

## Stripes and empty rectangles

Process vertical stripes `[lo,hi)` from left to right. Within a
stripe a row is occupied if at least one entry lies in the stripe.
Process occupied rows singly and each maximal run of unoccupied rows
as one block. Carry reachability flags on the left side of the stripe
and the top side of each block.

At the stripe's left side, keep the row sums remaining after earlier
columns. At its top, each column starts with its whole sum. Each
occupied row scans its stripe left to right. At column `j`, merge the
top entry with any horizontal arrival, try the row step and test the
column step on the same incoming balance. On advancing the sweep,
deduct `g[i,j]` from both remaining totals. The horizontal balance
advances by the old column total minus its refund. The next left
balance advances by the old row total minus its refund. Apply no
clipping to these algebraic balances at unreachable positions.
Along the bottom after all rows, every remaining step is free.

In a rectangle where **all interior pair growth is zero**, charges
for a given column are independent of progress through the rows,
and conversely. They can still be positive due to purchases outside
the block. From its top-left balance `L`, form two signed sequences
`X,Y` starting at zero, one for column steps and one for rows.
For each step of remaining cost `a` and refund `b` append the peak
`last+a` and the new balance `last+a−b`. At threshold `T` the
allowed vertices satisfy

```text
X[p] + Y[q] ≤ T − L.
```

Enter and exit **only at even indices on both axes**. A legal word
gives a monotone grid path by expanding each step into a purchase
and its refund. Conversely, execute each refund immediately after
its purchase without changing the purchase order. The refund is
nonnegative and costs on the other axis are independent, so this
can only improve feasibility. No boundary can split a purchase
from its refund. See [the signed transfer proof](crj-lifetime-transfer.md)
for an independent `O((w+h) log(2+w+h))` algorithm on an empty block
of width `w` and height `h`. An entirely free or completely unreachable
block can often be settled with the two extrema and the incoming
flags alone.

### Width without a forecast

For a stripe of width `w` containing `h` distinct occupied rows
use the proxy `m+w(1+h)`. Its `wh` occupied cells are scanned,
and at most `h+1` empty blocks have total perimeter of order this
proxy. Count both axes and let `C` be the sum of proxies. Since
each positive entry is covered, `q≤C`. Bucket entries by column
to determine the stripes and then distribute the original ordered
ledger into stripes. This costs `O(m+n+q)`. The state consists of
these lists, the two live boundaries and linear scratch for one
transfer. Total time is `O(C log(2+m+n))` per decision with
`O(m+n+q)` words.

Grow each stripe until including one more column would make
`wh>m`. A single column always fits. Record each row's last
stripe mark while counting occupied rows. Mark the column that
triggered a split again for the new stripe. Each input entry is
seen at most twice in this construction.

For `s` greedy stripes, `C≤2ms+n`. Merge disjoint consecutive
pairs of stripes just for the analysis. Each such pair has width
`w′` and positive count `q′` with `w′q′>m` by maximality. Therefore

```text
floor(s/2) √m ≤ Σ_pairs √(w′q′) ≤ √(nq).
```

This proves the advertised work bound including `q=0`.

**Comparison with arbitrary stripe choices.** Consider another
partition into `s′` stripes with total occupied-cell charge
`H′=Σ w′h′`. Extend every nonfinal greedy stripe by the next
column. If the extended interval crosses a comparison boundary,
bill `m+wh≤2m` to that boundary. It can be billed only once since
successive extensions overlap by just one column. Otherwise the
extended interval lies in one comparison stripe, so
`m < (w+1)h′ ≤ 2wh′`, and `h≤h′`. Bill `m+wh≤3wh′` to the
original `w` columns, which are disjoint across greedy stripes.
The last greedy stripe uses at most twice the one remaining
comparison base charge. Consequently

```text
C ≤ n + 2s′m + 3H′ ≤ 3(n+s′m+H′).
```

The factor three is sharp for this partition rule. Take `m=n=2d`
with the same `d+1` occupied rows in every column. All greedy
stripes have width one. The best partition uses one stripe since
its total occupied-cell charge is independent of the split. The
ratio tends to three as `d` grows.

The factor compares **partition proxies**. It excludes stopping
early on failed decisions and discounts for uniformly free blocks.

## Checked prices

The [path and permutation receipt](../bench/results/crj-rectangle-proof/lifetime-activation-cases.json)
uses unit charges per distinct new arrival and no retention.
The first three rows below execute a full ordered `p+` product,
with source and target ID weights `1+(s mod 3)` and `1+(t mod 5)`.
Their paths are a single shared hub, a hub between private
intermediate vertices on both sides, and a directed cycle on which
both factors use the same terms. Row order and the dense online
policy agree on every verdict, paid event sequence **per cell**,
and weighted total. All 15 path cases include both threshold checks,
with fixed stripe width up to seven. Sizes 2, 3 and 5 additionally
agree with the complete downset oracle.

| Product | Cells | Positive cells | Paid events | Row peak | Online peak | Optimum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hub 127 | 16,129 | 253 | 506 | 253 | 502 | 253 |
| Bridge 127 | 16,129 | 747 | 1,518 | 628 | 740 | 499 |
| Cycle 127 | 16,129 | 1,904 | 55,648 | 13,940 | 823 | 691 |
| Generated hub 32,768 | 1,073,741,824 | 65,535 | 131,070 | 65,535 | — | 65,535 |
| Diagonal 4,096 | 16,777,216 | 4,096 | — | — | — | 2 |
| Reverse diagonal 32,768 | 1,073,741,824 | 32,768 | — | — | — | 32,769 |

The last three rows construct only the charge ledgers.

* **Hub.** For `n≥2` take `s_i → H → t_j` with increasing
  IDs in each disjoint factor. At `(0,0)` both sides reach `H`.
  At each `(0,j)` for `j>0` the new reverse tape reaches `H`
  in one round. The old forward tape pays one list end when `j=1`
  and otherwise reaches `t_{j−2}`. Transpose for `(i,0)`. Every
  interior pair already shares `H`. The first full strip costs
  `2n−1` before any refund in every order. After row zero retires,
  `n` reverse arrivals remain, the first column can grow by at
  most `n−2` more and each later row needs one. Thus row-major
  attains the bound.
* **Permutation.** Each marked cell grows both clocks by one.
  Alternating the two releases for each diagonal entry gives peak
  two. In reverse order the first `n` releases each buy a fresh mark
  whose other endpoint survives at least until that purchase. In
  particular `n−1` earlier units are still live before the `n`th
  release buys both units. Row-major attains `n+1`.

For the large hub, two stripes suffice. The 17 binary-search
decisions total 1,081,328 occupied-row positions and 1,048,576
empty-block boundary positions. All 16 empty blocks were uniformly
free. The large reverse case instead needs 182 stripes and 362
nontrivial transfers across 16 decisions. Counter totals exclude
the two final boundary checks on each case. No elapsed-time or
allocator comparison follows from these logical counts.

## Reproduce

Run from the repository root using only the standard library.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_activation_checks
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_activation_cases
```

The [independent checks](../bench/results/crj-rectangle-proof/lifetime-activation-checks.json)
compare the signed transfer with ordinary grid reachability over
8,092,633 positions across 89,050 cases. The price checks use 4,000
seeded full products through 6×6, including 981 all-zero profiles,
arbitrary legal retentions, unit dimensions and ties. All fixed
stripe widths and the adaptive partition agree with the exhaustive
downset price at both adjacent thresholds. A separate shortest-path
program computes the optimal partition proxy on these inputs.
Greedy spent 59,289 against 53,036 in total and strictly lost on
1,448 products.
