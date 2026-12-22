# A closed-form peak for a sparse frame with two missing corners

Fix positive integers `n≥2g`. Index both axes from zero. Omit the
two squares where both coordinates are below `g` or both are at
least `n−g`. Outside those corners require just these positions.

* Include every remaining position in rows or columns `0,n−g,n−1`.
* Include `(i,g)` and `(g,i)` for every `i<g`.
* Include `(j,n−g−1)` and `(n−g−1,j)` for every `j≥n−g`.
* Include `(i,(i+g) mod n)` for every row `i`.

This frame has at most `6(n−g)+4g+n = 7n−2g` real positions.
All other positions outside the missing corners are optional and
may be chosen independently. Examples include deleting all
equal-block pairs on two identically ordered domains grouped in
blocks of size `g` dividing `n`. For `g=1` this includes the full
off-diagonal product.

### Fixed charges

Each row and column pays `c>0` on its first real partner and
refunds that amount at its final partner. Buy a joint allocation of
`d>0` at each specified cyclic pair in the last bullet. Its two
endpoints must both finish before it is refunded. No other fees
apply. The objective is the smallest possible peak over all
increasing partner orders, with purchases billed **before** refunds
at every event. Every choice of the optional positions gives the
same optimum. This is a fixed logical ledger. It assumes those
lifetimes and fees even for a request evaluated by another order.

The [unpriced-switch family](crj-lifetime-unpriced.md) shows how
removing selected frame positions can change the answer even
when every degree and every paid event rank is preserved.

## Peak formula

For `n>2g` put `u=n−2g` and `e=1` if `g=1`, otherwise `e=0`.

| Regime | Optimal peak |
| --- | --- |
| `d≤c` | `R = (n+1)c + (n−g−1+e)d` |
| `d≥c` | `min(F,T)` |
| Front order | `F = (2n−g−1)c + (g+1)d` |
| Tail bound | `T = (n+g−1+e)c + (u+1)d` |

At equality the formulas agree. For `g=1` the front order wins
throughout `d≥c`. For `g≥2` in that range it wins precisely when
`(n−3g)d ≥ (n−2g)c`, including ties. In particular it wins for
`n≥4g` and `d≥2c`. The switch depends on both the geometry and
the relative charge.

For `n=2g` the optimum is `2c+d` at `g=1`, otherwise

```text
min((g+1)c+(g−1)d, (2g−1)c+d).
```

```mermaid
flowchart LR
    subgraph Before
        A[Missing requests] --> B[General sparse lifetime DAG]
        B --> C[Search order ideals]
    end
    subgraph After
        D[Two missing corners and required frame] --> E[Evaluate the applicable linear costs]
        E --> F[Choose strip order]
        F --> G[Emit actual partners]
    end
```

## Lower bound for `n>2g`

All first and last clocks and all joint purchases are fixed by the
frame. In either direction the first real partner is `g` for
indices below `g`, and zero otherwise. The last partner is
`n−1` for ordinary indices below `n−g` and `n−g−1` for the final
`g` indices, called the late group. Any order restricts to a legal
frame order at exactly the same price. It suffices to prove the
lower bound using those required positions.

Let `x,y` count completed ordinary rows and columns. Their completed
indices are prefixes because they finish on the last column and
row. Within each late group the same prefix property holds on line
`n−g−1`. Inspect the first step at which either of these occurs.

1. At least one ordinary row and `g+1` ordinary columns have closed.
2. Any late index closes.

Check condition 1 first on a tie. No joint allocation has been
refunded **before** this step. Prior ordinary rows use tickets at
columns at least `g`. If any ordinary row is finished then the
ordinary columns already finished number at most `g`. No late endpoint
has finished. All these arguments count endings made at the step
itself only after measuring its charge.

### A row and enough columns

At condition 1 the row-zero and column-zero finishes force all
opposite indices at least `g` to have started. Columns below `g`
have finished or are finishing, and the completion of column `g`
also opens every row below `g`. All `2n` clocks have started.

With `k` prior finishes there are still `2n−k` clock fees and at
least `k` distinct joint fees. Here `g+1≤k≤n−1`. Indeed either the
previous count of columns alone is at least `g+1` or it equals `g`
and at least one row has finished. Each prior ordinary prefix has
length at most `n−g−1` because its final ordinary index also ends a
late partner.

The bill is at least `(2n−k)c+kd`. For `d≥c` this gives `F`.
For `d≤c` it gives at least `(n+1)c+(n−1)d ≥ R`.

### A late endpoint following ordinary finishes

Let `M=max(x,y)>0` just before the first late finish. By then all
ordinary rows and columns have started. For a late column, its
first such finish is column `n−g` passing through all ordinary rows.
Rows zero and `g` in that passage cover the ordinary columns
together. Transpose for a late row. Each already finished ordinary
row also forces all late columns to have started, and each finished
ordinary column forces all late rows. With only one direction of
prior finishes this leaves at least `2n−g−M` live clocks. With
both directions there are `2n−x−y` and `min(x,y)≤g`, giving the same
lower bound.

At least `u+1` joint allocations have been purchased. For the late
column, rows `0,…,u` have reached their assigned columns since
`i+g≤n−g`. For the late row, columns `g,…,n−g−1` have served their
assigned rows and the late row itself has its wraparound purchase
at column zero. There are also at least `M` purchases by the prior
finishes. The bill is at least

```text
(2n−g−M)c + max(M,u+1)d,      1 ≤ M ≤ n−g−1.
```

For `d≤c` this is minimized at the right endpoint, giving `R`.
For `d≥c` its minimum is at `min(u+1,n−g−1)`, giving `T`. The
single-position correction `e` accounts for `g=1`.

### A late endpoint before any ordinary finish

An ordinary finish simultaneous with a late one has ordinary index
`n−g−1≥1`. It cannot be the first ordinary finish since ordinary
endings are in prefix order. Measure instead at the first subsequent
ordinary finish.

Let `a,b` be counts of late rows and columns completed earlier.
Each is at most `g−1` because its last one also closes an ordinary
partner. Put `K=max(a,b)`. All ordinary indices in both directions
have opened by the first late finish. The first ordinary finish
also forces all opposite late indices open, so at least
`2n−g−K` clocks are live. No prior refund of a joint fee is possible
since each late index's partner is ordinary.

When `K>0` there are at least `u+K` joint fees. The earlier late
finishes force the `u` ordinary pairs on columns `g,…,n−g−1`.
Each completed late endpoint adds its own distinct joint fee. Thus

```text
(2n−g−K)c + (u+K)d,       1 ≤ K ≤ g−1,
```

is a lower bound. For `d≤c` its right endpoint is `R+uc` and for
`d≥c` its left endpoint is `T+uc`. Here `g≥2`.

This covers every order. In particular the proof withholds any
refund that coincides with the inspected purchase, even when both
endpoints close on the same event.

## Orders attaining the bounds

Here a strip finishes a row or column in increasing partner order
while skipping real cells already completed. These descriptions
apply to the product containing every position outside the two
missing corners. Deleting any optional cells from the resulting
order leaves a valid order with the same charges.

**Rows, when `d≤c`.** Finish every row in turn. At most one row
and `n` columns are live. Until the final ordinary row, at most
`n−g−1` joint fees have been incurred. The final ordinary row buys
its own ticket at the last position. Before then `g−1` late
columns have completed, each refunding a distinct ticket whose
ordinary row is finished. Thus the maximum number still paid is
at most `max(n−g−1,u+1)=n−g−1+e`. After that row every late column
has finished. At most `n−g+1` clocks and `u+g` joint fees can remain
even after the wraparound purchases. Since `d≤c` this stays within
`R`.

**Front, when `F` wins.** First finish columns `0,…,g−1`.
For each `i=0,…,u−1` finish column `i+g` and then row `i`.
Finish the remaining columns. During the first `g+1` columns at
most `n+1` clocks and `g+1` tickets are live. From the first row
onwards at least `g+1` columns have finished. Each new column in
the loop buys only the current ordinary pair, and the following
row refunds it. No other ordinary fee is bought in that row.
Thus at most `2n−g−1` clocks and `g+1` joint fees coexist.
Column `n−g−1` has then closed all late rows and refunded their
wraparound tickets. The remaining square has at most `2g` clocks
and `g` joint fees, still within `F`. Each column in the loop
can proceed because all smaller columns are complete. Each row
can then finish because all smaller rows are complete.

**Tail, when `T` wins and `g≥2`.** Finish rows `0,…,u`. For the
other ordinary rows, in order, finish their prefixes strictly
before column `n−g`. Then finish column `n−g` itself. Until this
point there are at most `n+g−1` live clocks and `u+1` live tickets.
The prefixes open at most `g−1` rows and buy no new joint fees.
The column refunds the ticket for row `u`.

For `j=n−g+1,…,n−1` finish row `j−g` and then column `j`.
All earlier rows are complete for each such row, and all earlier
columns are complete on the ordinary rows where each such column
has partners. A new ticket lasts only through that column. Now the
late columns are closed and `u` joint fees remain. For `j=0,…,g−1`
finish column `j` then row `n−g+j`. Again one new ticket at a time
lasts through its pair. This final phase touches at most `n` clocks.
The price throughout is at most `T`.

## Two disjoint blocks when `n=2g`

Only two off-diagonal `g×g` squares remain. They share no clocks
or payments. Their separate optima give lower bounds by projection,
and sequential service attains the larger one. In local order each
has aligned tickets `(i,i)` with both extreme rows and columns
present. At `g=1` its only event costs `2c+d`.

At `g≥2` inspect the first step where both directions have achieved
a finish. Earlier finishes are confined to one direction with count
`1≤k≤g−1`. Both first strips have now opened every clock, and no
joint fee was refunded earlier. Thus `(2g−k)c+kd` is a lower bound.
The endpoint `k=g−1` is attained by rows in order. At most `g+1`
clocks are present and by the last diagonal purchase all earlier
pairs have been refunded. The endpoint `k=1` is attained by
alternating column `i` with row `i` in order. Initially there are
at most `g+1≤2g−1` clocks, then at most `2g−1` following the first
column. Only one ticket is paid at a time.

## Checks and cost

The [constructor](../bench/vldb/crj/rectangle_proof/lifetime_blocks.py)
chooses a scheme by constant-size arithmetic. Given sorted partner
lists in both directions it emits an order in `O(n+N)` work and
`O(n)` extra words for `N` present cells. Each list is read at most
twice, counting the extra row prefixes in the tail rule. A row's
last emitted column suffices to skip previously emitted positions.
The frame generator can produce those lists without enumerating
the missing square.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_blocks_checks
```

The [checks](../bench/vldb/crj/rectangle_proof/lifetime_blocks_checks.py)
compare the formula to the [general optimizer](crj-lifetime-scattered.md)
at its threshold and one unit below. They replay each physical
schedule to verify order, complete coverage, purchases and refunds.
The [595 cases](../bench/results/crj-rectangle-proof/lifetime-blocks.json)
include 217 sparse frames, 196 products filled outside the two
corners and 182 irregular intermediate supports. They include
nonmultiples of `g` and both price orders.

Larger sparse controls at `n=32,768` replay only the constructed
orders. No budget search, native allocation or time measurement is
used for these cases.

| Width | Clock fee | Joint fee | Rule | Physical visits | Peak |
| ---: | ---: | ---: | --- | ---: | ---: |
| 1 | 2,192 | 5,440 | Front | 163,831 | 143,661,408 |
| 4,096 | 2,192 | 5,440 | Front | 221,169 | 156,961,968 |
| 13,000 | 2,192 | 5,440 | Tail | 203,361 | 137,144,624 |
| 16,384 | 2,192 | 5,440 | Two blocks | 163,828 | 71,830,704 |
| 4,096 | 5,440 | 2,192 | Rows | 221,169 | 241,110,192 |
