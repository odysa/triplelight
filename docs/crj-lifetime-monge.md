# One frontier for exact release scheduling

In the [dense lifetime model](crj-lifetime-balance.md) a single
column index per row suffices to decide a peak budget and recover
a feasible order. With `q` positive growth cells on an `m×n`
product the cost per decision is

```text
O(n + (m+q) log(2+n)) time and O(n) working words.
```

Storing a word adds `O(m+n)` output space. The input ledger takes
`O(m+n+q)` words. Swapping the two axes and bucketing the ledger
in linear time gives `O((m+n+q) log(2+min(m,n)))` time. Integer
binary search for the exact peak adds a factor `O(log(2+U))` for
total growth `U`.

The same computation also gives a simultaneous extremum. It
maximizes the number of completed columns before **each** nonfinal
row finishes. Its transpose obtains all opposite extrema. Together
the two runs identify every mandatory row-versus-column release
precedence at that budget.

```mermaid
flowchart LR
    subgraph Before
        A[Positive ledger] --> B[Stripe boundaries]
        B --> C[Transfer each empty rectangle]
        C --> D[Recursive witness cuts]
    end
    subgraph After
        E[Positive ledger] --> F[Update column suffixes]
        F --> G[One rightmost reachable column]
        G --> H[One crossing per row]
        H --> I[Suffix minima give the word]
    end
```

## The threshold problem

All row and column clocks see their partners in increasing order.
Every cell is mandatory, including zero-cost cells. Each cell has
nonnegative row and column growth fixed by the two local histories
in every legal interleaving. Charge both before releasing anything.
Each endpoint gets a fixed nonnegative refund of at most its final
charge on its last partner. The rest is permanent. Include no
additional transient or schedule-dependent work.

Use [release normalization](crj-lifetime-activation.md#the-price-of-a-release-word).
From state `(i,j)`, one may buy the remaining cells of row `i`
or column `j`. Here `i,j` count the leading rows and columns already
released and double as the zero-based next indices. Let `g[r,c]` be
total growth at a pair, `a_r,b_c` the row and column refunds.

```text
L(i,j)   = Σ_{r<i or c<j} g[r,c] − Σ_{r<i} a_r − Σ_{c<j} b_c
V(i,j)   = L(i+1,j) + a_i       for entry into row state i+1
H(i,j+1) = L(i,j+1) + b_j       for entry into column state j+1.
```

These edge prices restore the refund of the move just taken to bill
the **pre-refund** peak. Allow the move if its price is at most the
budget `T`. One route runs from `(0,0)` to `(m,n)`. The input omits
zero growth from the ledger, preserving its precedence constraints.

### Why the previous path can be shortened

The mixed second difference is exactly a ledger entry,

```text
L(i+1,j) + L(i,j+1) − L(i,j) − L(i+1,j+1) = g[i,j] ≥ 0.
```

Thus `L` is Monge. Its restriction to the next row plus one
offset per row, namely `V`, is also Monge. For `r<i` and `x<k`,

```text
V(r,k) − V(r,x) ≥ V(i,k) − V(i,x).
```

In particular if the downward edge at `x` is affordable in row
`i` and the one at `k` is blocked, then every earlier affordable
downward edge at `k` is also affordable at `x`.

The last implication is the only shape condition needed on the
vertical edges. At a fixed threshold it rules out the following
pattern in **any** two ordered rows and columns of the downward
edge matrix, with 1 denoting an allowed edge.

```text
0 1
1 0
```

The crossing rule places no shape restriction on horizontal edges.

## The sweep

Start at `(0,0)` and advance horizontally until the first blocked
edge or the end. Let `f` be that rightmost reachable column. Then
process rows `i=0,…,m−1`.

1. Find the greatest `x≤f` with `V(i,x)≤T`. Reject if none exists.
2. Save `x_i=x` for a witness. Move down there and advance
   horizontally on row `i+1` until blocked. Set `f` to this new
   rightmost column.

Accept iff the final `f` is `n`. Negative budgets fail at the start.

**Proof.** Inductively let a path reach `(i,f)`. Replace every
column index `k` along it by `min(k,x)` and remove repeated
vertices. This drops the horizontal steps after reaching `x`.
Any earlier vertical step previously at `k>x` now moves at `x`.
Since `x<k≤f`, maximality of `x` makes `V(i,k)>T`. The implication
above permits the replacement. This proves **reachability at
the chosen crossing**, even if the set of reachable columns on
row `i` has gaps.

Every path to row `i+1` must cross at a position at most `x`. A
path starting farther left cannot bypass the first horizontal
obstruction to the right of `x`. Thus the new rightmost column
is exact. If step 1 fails no crossing is possible. This also proves
the algorithm's rejection test.

For a limit on this abstract rule take four successive levels,
three columns and downward availability

```text
0 0 1
1 0 0
1 1 1
```

Let the top and bottom levels permit every horizontal move, and
both interior levels forbid all horizontal moves. The first
crossing is forced to the last column. The next one needs the
first column, which has become unreachable. The scalar rule would
shorten the prefix illegally and report success. The violating
two-column pattern is invisible to checks of adjacent column pairs.

### Order recovery

Each shortening keeps earlier downward steps at their old position
or moves them to the left boundary of the truncated suffix, whichever
is smaller. After a successful sweep the final crossing positions
are exactly

```text
z_i = min_{r≥i} x_r.
```

They form a nondecreasing sequence. Advance in columns to `z_i`
and issue row `i`, then finish remaining columns after the last
row. This path is feasible by the inductive proof.

Every feasible path crosses row `i` in some column at most `x_i`,
by the exact frontier at that row. Its crossings are nondecreasing,
so it crosses at most at `z_i`. Therefore the recovered word
simultaneously achieves all the greatest feasible row-crossing
positions. These extrema are monotone in the budget because the
feasible sets are nested.

### Mandatory release precedences

To interpret the word for **actual** completion times, the last
row and last column finish together on the last pair. No other
tie is possible. The column order forces every earlier row to
finish before this tie and symmetrically for columns.

For a nonfinal row `i<m−1`, let `u_i=min(z_i,n−1)`. This is the
greatest number of columns that can actually precede completion
of that row. Reading off the real completions gives the upper
bound. Conversely, expand the recovered word. If the last column
would have been released too soon, the forced [tail normalization](crj-lifetime-release.md#billing-and-execution)
turns it into earlier completions of the remaining nonfinal rows.
Their preceding column counts become `n−1`. This attains all
the stated bounds simultaneously.

Transposing gives the greatest feasible numbers `v_j` of rows
before each nonfinal column. Hence the least number of columns
before row `i` is `l_i = |{j<n−1 : v_j≤i}|`, achieved simultaneously.
These counts take one linear merge after the two sweeps.
For `i<m−1, j<n−1`,

| Condition | Possible release orders under the budget |
| --- | --- |
| `j < l_i` | Column `j` finishes before row `i` |
| `j ≥ u_i` | Row `i` finishes before column `j` |
| `l_i ≤ j < u_i` | Either order is attainable |

The comparisons concern endpoint release times. They do not
require walking the intervening product.

**Holes can occur.** In a 2×3 product take the only positive
entries `(row,column,row charge,column charge)` as `(0,1,0,1)`,
`(0,2,1,0)` and `(1,0,1,0)`. Retain nothing. With a budget of
two, row zero can finish after zero columns or two columns.
After exactly one column it would have to pay both of its units
while row one's unit from column zero was still live. The extrema
give exact pairwise precedences even though the intermediate count
is impossible.

## One suffix update per point

The [implementation](../bench/vldb/crj/rectangle_proof/lifetime_monge.py)
stores both prices at each column position `j` of the current row,
using a shared additive offset.

* For deciding where to move **down**, keep the balance `L`
  at that column. Store its minimum over every tree interval.
* For deciding how far to move **right**, keep the same balance
  plus `b_{j−1}` for `j≥1`. Store its maximum. Entry zero in this
  second array is unused.

Initialize the top boundary from whole column purchases and
refunds. To cross row `i`, first add its full purchase cost to
the common offset. For each positive point `(i,c)` subtract
`g[i,c]` from the suffix `j≥c+1` in **both** arrays. These cells
were already bought by the earlier columns. The minimum tree now
finds the rightmost eligible downward move in the prefix `[0,f]`.
After choosing it subtract `a_i` from the common offset. The
maximum tree finds the first incoming column price over budget
strictly to the right.

One descent plus at most one pruned sibling per level suffices
for each constrained search after locating the query boundary.
A suffix update similarly follows one boundary, applies a lazy
offset to each included sibling and recomputes its ancestors.
There are `q` updates and at most `2m+1` searches. The logged
`built` counts the `2n+1` initialized tree nodes per decision,
`probes` counts search-node visits including pruned calls and
`changes` counts lazily shifted or recomputed nodes during updates.
The three Python lists allocate `4(n+1)` slots each. These counts
exclude container overhead, validation, common-offset arithmetic,
the outer scan and storing the answer word.

Given sorted points, the [shared parser](../bench/vldb/crj/rectangle_proof/lifetime_ledger.py)
prices whole rows, columns and refunds in one pass and keeps the
summed positive ledger. Integer search ranges from final retention
to all growth. A comparison, signed sum or word access has unit
price. The cost of learning the profile is separate. In particular,
a retained path product can satisfy this model when every clock
depends on its partner prefix and no global replacement policy
alters charges. Obtaining that profile by a full product traversal
can still take `mn` operations or more.

## Connections

[Shared allocations](crj-lifetime-shared.md) extend this sweep
to a first purchase at any of several triggers and a conditional
refund after the last designated owner retires.

The nonzero entries of the density matrix of `L` coincide exactly
with the positive ledger. This is the core size parameter described
by [Gawrychowski, Gorbachev and Kociumaka](https://drops.dagstuhl.de/storage/00lipics/lipics-vol351-esa2025/html/LIPIcs.ESA.2025.74/LIPIcs.ESA.2025.74.html)
in their work on min-plus multiplication.
The earlier-column preference implication also follows from
total monotonicity for rightmost minima, after changing signs and
reversing both axes in the [matrix-search convention of Aggarwal
et al.](https://hcsoso.github.io/teaching/topology-f21/papers/SMAWK.pdf#page=1).
Those results motivate the shape test. Here the task is reachability
under two edge prices with acquisitions billed before refunds.
The [signed-transfer implementation](crj-lifetime-transfer.md)
gives an independent comparator for this task.

## Validation

The [independent receipt](../bench/results/crj-rectangle-proof/lifetime-monge.json)
combines five checks.

1. All 65,536 binary 4×4 vertex grids are compared to direct
   right/down reachability. All 16,927 satisfying the fixed
   threshold condition agree. The rule makes 2,931 frontier
   errors outside that condition. Those count errors on any row,
   including paths that ultimately fail.
2. Direct edge recurrence at 60,344 budgets agrees on every
   saved crossing and verdict. The successful cases include
   366 adjacent crossing decreases requiring shortening.
3. The [release-word tests](crj-lifetime-release.md#tests-and-transfer)
   check 11,192 optimal profiles against all downsets, with
   physical retirement and delayed word prices. There were 1,637
   backward moves to a smaller crossing and 1,477 of those could
   advance right again after refund.
4. Explicitly enumerating 295,108 complete partner orders across
   8,524 profiles gives the claimed extrema at all budgets.
   The 33,994 feasible cases contain 7,383 forced and 70,420
   flexible nonfinal comparisons in total. The row intervals
   contain 101 unattainable interior counts.
5. Full paired path replay on the 15 small weighted products
   preserves every per-cell event sequence and the total answer.
   It attains the known optimum on each. The four archived
   allocation profiles also give the [same prices](crj-lifetime-release.md#four-archived-allocation-profiles)
   including proof retention. The new words have been checked
   against these model charges only.

For the [generated large ledgers](crj-lifetime-activation.md#checked-prices)
the following costs cover **one successful witness construction**
at the minimum budget. The full receipt prices the independent
binary searches separately. The 32,768² products each represent
1,073,741,824 requests.

| Ledger | Peak | Updates | Search visits | Changed nodes |
| --- | ---: | ---: | ---: | ---: |
| Hub 32,768 | 65,535 | 65,535 | 589,825 | 1,687,540 |
| Diagonal 4,096 | 2 | 4,096 | 159,734 | 69,647 |
| Reverse 32,768 | 32,769 | 32,768 | 589,825 | 704,530 |

Reproduce using the pinned archive for the completion panel.

```sh
work=$(mktemp -d)
commit=9427393b9e2628fa8f863f608416468895324c58
panel=bench/vldb/unified/radical/results/spans/heads/completion.tsv
git show "$commit:$panel" > "$work/completion.tsv"
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_monge_checks "$work/completion.tsv" > "$work/monge.json"
cmp "$work/monge.json" bench/results/crj-rectangle-proof/lifetime-monge.json
```
