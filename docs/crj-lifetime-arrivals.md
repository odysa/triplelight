# Hidden sparse requests and the peak of a retained BFS

Fix one graph for `p+`. Give a scheduler the complete paid BFS
history of **each paid cell**, every partner count, the ranks of
the paid cells on both axes, and the last ranks. Only zero-event
requests vary. How much input is still needed to estimate the
best peak of retained positive arrivals?

A [single-arrival variant](crj-lifetime-gate.md) also fixes
the identities of every last partner and uses linear total
paid work, with arithmetic and full replay at 4,095 bits.

On a family of linear-size tagged inputs the answer is linear,
even for a randomized estimate within any fixed factor at error
below one half. The proof gives a closed form for the optimum,
two explicit schedules, and a sharp threshold for the formula.
The scheduling model uses ordered pairs and permanent removal of
each individual tape at its last demand. All pairs are positive.

```mermaid
flowchart LR
    subgraph Before
        A[Sparse switches] --> B[Joint fee on a cyclic pair]
        B --> C[Last of two endings refunds it]
    end
    subgraph After
        D[One fixed ordered path graph] --> E[Paid endpoint prefixes]
        F[Variable sparse tag positions] --> G[Feasible interleavings]
        E --> H[Separate refunds at the two endings]
        G --> H
        H --> I[Exact minimum retained arrivals]
    end
```

## Two independent charges

Use the [adjacent switches](crj-lifetime-unpriced.md#one-hidden-bit-per-point-read).
For completeness, let `g≥4, n=4g, p=2g−1, r=3g−1, k=floor((g−2)/2)`.
In this section `p` is a row index. Use zero-based ranks on both
axes.

* The first partner of index `i` is `g` if `i<g` and zero otherwise.
  The last is `n−1` if `i<3g` and `r` otherwise. Include all these
  cells in rows and columns.
* Add the cyclic pair `(i,(i+g) mod n)` for every `i`. The only free
  cyclic pairs are those with row `g+2ℓ` for `1≤ℓ≤k`.
* For each of `k` hidden bits put `2ℓ−1` in `H` on a one and
  `2ℓ` in `H` on a zero. For `1≤j≤g−2` include one extra cell
  on column `2g+j`. Use row `3g` when `j∈H` and row `r` otherwise.
  Write `t` for the number of one bits. Exactly `t` nonfree extra
  columns have their switch on row `3g`, where nonfree refers
  to the column's cyclic pair.

Every real cell runs exactly once, with both partner orders
increasing. An endpoint clock costs `c≥0` on its first cell. A
nonfree cyclic pair buys **two** extensions of size `d`, one per
clock. On the trial of each cell count all purchases, then refund
each ending clock and its own extension. All other cells add
nothing beyond any clock openings.

For `d≥(g−1)c` the minimum peak is

```text
P(t) = min(A, B)
A = 6gc + (2t+5)d
B = (7g−2)c + (g+2)d.
```

This remains exact if each clock must first prepare on a separate
one-use partner that itself costs `c` and exits immediately after
the trial. These additional partners have no other demands. For
positive `c` the first term wins except when `g` is even and all
bits are one. With `c=0` this gives the minimum peak number of
individual extensions by setting `d=1`.

## Lower bound

It suffices to ignore extra partners and postpone openings to
first use. The ordinary indices `0,…,r` finish in prefix order
on each axis, and so do the late indices `3g,…,n−1`. Write
`x,y` for the numbers of ordinary endings on rows and columns,
`a,b` for the late endings. The wrap pair of offset `j` is
`(3g+j,j)`, `0≤j<g`.

Stop at the first of four thresholds. For the first three include
the ending on the current trial in the threshold count. Explicitly
retain both endpoints of the trial when billing. All four triggers
are disjoint.

1. `x≥1` and `y≥g+1`.
2. `x=2g`.
3. `y=2g+1`.
4. Both the first late row ending `(3g,r)` and the purchase on
   wrap pair 1 have run. For this threshold count only earlier
   endings, so `a≤1`.

Until the stop, a completed late column leaves one extension on
its ordinary partner row of rank at least `2g`. These `b` extensions
alone cover the loss of `b` clock fees whenever needed.

### Both ordinary prefixes

At threshold 1, wrap pair 1 has run, so `a=0` and all `g` wrap
row extensions remain. Let `z=max(x,y−g)`. One of `x,y−g` equals
one, hence `x+y=g+1+z`. Every clock has opened, leaving
`7g−z−b` on this trial. Among the first `z` cyclic pairs,
at most `e=max(0,z−g−1)` are free. Each other such pair retains
at least one extension, including pair zero on the trial.

The bill reaches `B` if `z≥2` or `b≥1`. Indeed
`z−2≥2e` when `2≤z≤2g−1`, so the `z−e+b−2` extensions above
the required count cover any deficit of `z+b−2` clock fees.
Otherwise `z=1,b=0`. Any other paid extension suffices. If none
is present, the very next ending on any of the four chains needs
a fresh purchase. The two ordinary chains need pair 1, the first
late row needs pair `p`, and the first late column needs pair
`2g`. At that next purchase `7g−2` clocks and at least `g+2`
extensions are billed.

### First `2g` ordinary rows

At threshold 2 we have `y≤g`. The first `2g` pairs have
`2g−k` paid column extensions and row `p` still has its own
extension on this trial. This exceeds `g+2` by
`g−k−1≥2`.

If `y≥1` all clocks have opened. The live count before refund is
`6g+1−y−a−b`, where `a≤1` since a second late row ending
requires wrap pair 1 as well. Apart from `b` the shortfall from
`7g−2` is at most `2g−2`. The extension surplus covers it.

If `y=0` every column has opened. Each of the `b` closed columns
has its own still-live row partner, distinct from row `p`. Thus at
least `4g+1` clocks are present. One more extension than the
first count gives an excess of `g−k≥3`, covering the clock
shortfall `3g−3`. If no extra purchase has happened, wait for
the first one outside the first `2g` pairs. No column can have
finished without such a purchase. The first `2g−k` paid column
extensions remain. The new pair adds two, with all columns and
its own row still present on the trial. Any earlier extra
purchase would already have left an extension here, since its
column is unfinished or its row is at least `2g`.

### First `2g+1` ordinary columns

At threshold 3 we have `x=0` and `a=0`. All rows are present
alongside the current column. The `g` wrap rows, rows `0,…,g`
and the current column give `2g+2` extensions. This exceeds
`g+2` by `g`, enough for `B`.

### First late row and second wrap

At threshold 4 we compare to `A`. Pair `p` and the `t` paid
cyclic pairs on switched columns of row `3g` have all run.
Indeed each switch needs its earlier cyclic purchase, and column
`r` needs pair `p` before the first late row ending. Their column
extensions remain since `y≤2g`. Pair `p` also retains its row
extension. The two wrap pairs 0 and 1 contribute at least two
extensions. If the later trigger is the first late row ending,
both wrap rows are still present on the trial. If it is the
second wrap purchase, that purchase itself gives two. When
`y=0` add the wrap column zero extension as well.

**If `x=0`**, all `t` paid switched row extensions remain.
For `y≤g` both sides of pair zero remain. This gives at least
`2t+6` extensions, one above the target. When `1≤y≤g`,
column zero has opened all rows from `g` onwards. Row zero
has opened all columns from `g` through `r`. Counting row zero
too gives at least `5g+1` live clocks. If `a=1` one of the
rows is gone but the current trial on column 1 supplies that
clock. The surplus extension covers the difference from `6g`.

When `y=0` the two wrap events guarantee that column zero has
at least opened rows `g,…,3g+1`. Include row zero, subtract
at most one late row and include columns `g,…,r` along with
column zero. This gives at least `4g+3` clocks, and the extra
wrap column extension raises the surplus to two. Finally, if
`y>g` the later trigger is the late row ending. All rows are
open and columns `2g,…,r` remain. Pair zero retains only its
row extension but all `g` wrap rows remain, giving a surplus
of at least `g−2` for the at most `g` missing clock fees.

**If `x≥1`**, then `y≤g` and pair zero retains its column
extension. Row zero has opened all `3g` columns from `g` onwards.
Charge any `b` losses there against their additional extensions.
Write `z=max(0,x−g)≤g−1`. If `z=0` the `t` switched row
extensions remain. If `z>0` pessimistically discard all `t`,
but gain `g−1` column extensions on pairs `1,…,g−1`. Their
rows have finished and their columns are still present.
This gives at least one surplus extension for `z>0`, covering
`z` lost row fees.

When `y≥1`, column zero has opened rows `g,…,n−1`. Apart from
the `z` positions already covered only one could have retired,
and then the trial on column 1 replaces its fee. When `y=0`
only rows `g,…,3g+1` are guaranteed open, together with column
zero. The same replacement applies and column zero contributes
the additional wrap extension. That covers the remaining deficit
of at most `g−3`. This proves the lower bound in every case.

## Two matching orders

The [generator](../bench/vldb/crj/rectangle_proof/lifetime_arrivals.py)
inserts a required preparation immediately before first use, row
before column if both are new. During these steps one temporary
clock fee is added to the count of opened clocks. The following
upper bounds include it.

**Delay the low columns for `A`.** Finish column zero, then all
of row zero. There are at most `6g+2` clocks including preparation
and at most three extensions during this opening. After these
endings exactly `6g` clocks and two extensions remain. For every
`j∈H` in order serve the cyclic pair at `g+j` and then its switch
at `3g`. Serve pair `p` and finish the first late row on column
`r`. No new clocks open. There are now `6g−1` clocks and
`2t+3` extensions.

Complete columns `1,…,g−1` consecutively. After each except
the last finish its wrap row on column `r`. At the first wrap
purchase there are exactly `6g` clocks and `2t+5` extensions,
and later such trials use no more. The extra preparation fee
on the opening of each column occurs before its two extensions.
The last wrap row stays active. Complete column `g`, preparing
rows `1,…,g−1` as needed. This uses at most `6g+1` clocks with
at most `2t+4` extensions. On closing the column, `6g−1` clocks
and `2t+3` extensions remain.

For `i=1,…,p−1` finish column `i+g` and then row `i`. Include
any switch still required. Each newly activated pair adds two
extensions at most, both released before the next one. Finish
column `r` and row `p`, then alternate columns `i+g` and rows
`i` up to `i=r−1`. End on `(r,n−1)`. No further clocks open.

**Accumulate the wraps for `B`.** Finish columns `0,…,g` in order.
Up to `g+2` extensions are present and at most `4g+2` clocks,
including preparation. Finish row zero next. This can require
`7g` clocks but only `g+1` extensions. After the row ends,
`7g−2` clocks and the `g` wrap extensions remain. Use the same
alternation as above, serving all switches within the appropriate
columns, finishing all late rows when column `r` is processed.
Each extra pair adds at most two extensions, and pair 1 attains
the claim. In both plans the extra clock or two in a preparation
step fits since `d≥(g−1)c≥3c`.

Both plans respect the partner orders. Only row `3g` receives
the `H` switches and only row `r` the others. Each sees its
columns in ascending order. The two switches never share a column.
Column `r` receives row zero, pair `p`, then all late rows in
order. Every other unmentioned incidence on an alternating
column is an opening or its last partner.

**Sharp threshold.** On the all-zero input with `c>0`,
`A<B`. For `c<d<(g−1)c` one can beat `A`. In the delay plan
move the last `g` openings on row zero until just after column
`g` completes. Through the low wrap purchases the extra row-zero
extension may raise the count to six, but on those trials the
`g` postponed clocks are absent and row zero adds one clock.
The price is at most `(5g+1)c+6d`. The initial openings and
preparations before those purchases have at most `5g+3` clocks
and four extensions. On column `g` there are at most `5g+2`
clocks and five extensions. Finish row zero with at most `6g+1`
clocks and four extensions. Thereafter at most `6g−1` clocks
and five extensions remain on any trial. All the bounds are
strictly below `A`. At integer `d=(g−1)c−1` the new wrap price
is exactly one below `A` whenever `d>c`.

## A common graph realizing every payment

Use the same [positive paired BFS model](crj-lifetime-hubs.md).
Charge one per distinct positive arrival still retained on its
own tape, with the last trial billed before destructive removal.
This models storage of the positive entries alone. It excludes
allocation slack, queue headers, rank lookup work and the receipt
log used by the verifier.

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> ?w .
  ?w <urn:b> ?t .
  ?s <urn:p>+ ?t .
}
```

Each real pair has one private tag `?w`. Include the two tag edges
for that pair only. Give each original source an additional private
target and each original target an additional private source.
Put these auxiliary terms first on each shore, so their pairs
are exactly the required preparations. All roots are distinct.
The tag join has `29g−12` demands including the `2n` preparations.
The four boundary families have six shared positions. Four
cyclic pairs are already on a boundary. The `g−2` switches are
interior. Use the following `p` graph, which depends on `g,d` alone. Set
`c=4` and choose an integer `d≥4(g−1)`.

Take four marker IDs and five distinct two-element subsets of
them. Name the subsets by colors `0,…,4`. Give the original rows
the following colors in priority order.

| Indices | Color |
| --- | ---: |
| `0, 3g` | 0 |
| `r, n−1` | 1 |
| Other indices below `3g` | 2 |
| Remaining indices | 3 |

An original column takes the color of its cyclic row, except
that a column with a free cyclic pair takes color 4. For every
noncyclic real pair the row and column colors differ. This follows
by checking the four boundary lines on each axis and the two
switch rows. Equivalently, replace each column `j` by the row
index `(j−g) mod n` of its cyclic pair. A noncyclic incidence
then has at least one end among `0,r,3g,n−1` or is an edge from
`g` or `p` to a late index. The only equal-color possibilities
among the four exceptional indices would be `0` with `3g` and
`r` with `n−1`. Neither direction occurs. Substitution of color
4 at a free column preserves inequality.

Make two distinct vertices `F,R` first in ID order. Each original
source has as its outgoing neighbors `F`, the two markers of its
color and a private last ID. Each original target has as its
incoming neighbors `R`, the two markers **outside** its color
subset and a private last ID. For each auxiliary partner use
three other filler IDs and the private last ID of its original
partner, in the required direction. These fillers can be shared.
Choose both kinds of private ID after all markers and fillers.

Finally give `F` exactly `d` outgoing neighbors and `R` exactly
`d` incoming neighbors. Use disjoint fresh pools except for the
same new last vertex `H₀`. There are `16n+2d` edges on `p`.
No `p` edge is a direct source-to-target hit.

* During preparation two fresh BFS tapes each pay four rounds
  and meet exactly on their last label. The auxiliary tape exits
  after its four entries have been counted. The original clock
  keeps four entries.
* At any original pair with distinct colors, the two marker
  sets intersect, since they have equal underlying subset size
  and different color subsets. Both endpoints have prepared, so
  this pair requires zero new events.
* A nonfree cyclic pair is the unique equal-color demand of
  either endpoint. Both clocks are still at their original
  four-entry cuts. The two marker sets are disjoint. Each clock
  pays a list end and then `d` positive arrivals on the first
  queued continuation. The first common vertex is `H₀` on the
  last round. Precisely `d` new entries remain on each clock.

All these facts hold in every legal order. Summed over cells
there are exactly `16n+2(d+1)(n−k)` paid events. Every demand is
true and the bag count is the number of tags. The receipt of
each paid pivot is fixed including its two rank coordinates,
individual event IDs, directions and list ends. Different legal
orders may concatenate independent receipts in different orders.
The peak formula counts only the arrivals resident on each trial.

## A point read still exposes at most one bit

Allocate the private tags in row-major order by demand position,
including preparations. Give the estimator the entire `p` graph,
the full `a` relation, all tagged degrees and paid histories
above. A point query can test membership or return one neighbor at
a stated sorted rank in either direction on `b`. No other metadata
or execution observations are available before the estimate. Each
bit swaps two tag destinations on two adjacent rows and columns.
Exactly two outgoing and two incoming rank positions vary for
that bit. These four positions are disjoint from those of every
other bit. An outgoing neighbor of an affected tag reveals the bit.
The same one-bit bound holds for point probes of the joined demand.

With `d=4(g−1)` the total graph size is linear in `g`. The common
paid data may be supplied implicitly. Even supplying it in full
leaves all `k` switches unknown. The previous
[probing bounds](crj-lifetime-unpriced.md#exact-deterministic-depth-at-any-factor)
apply with the following details.

* `P` is increasing and concave on the integers. The final
  increment is `d+(g−2)c` when `g` is even. All other increments
  are `2d`. Thus the deterministic worst depth at two-sided
  factor `R≥1` is `k−max{u : 0≤u≤k, P(u)≤R²P(0)}`.
  After `a` observed ones with `u` unseen, feasibility means
  `P(a+u)≤R²P(a)`. For given `u` the all-zero transcript is
  hardest.
* Recovering `P` exactly is equivalent to recovering `t`. At
  error `ε` on every mask the exact worst expected probe count
  is `max(0,k−ε(k+1))` by the population argument. This remains
  true with any additive tolerance below `d/2`.
* Fix `R` and choose a constant integer `L>11(R²−1)/2`. For large
  enough `g`, `P(L)>R²P(0)` since `P(0)/d` tends to 11.
  Distinguishing zero from a uniformly hidden `L`-set takes at
  least `(1−2ε)k/L` expected probes on the zero input at
  `ε<1/2`. Couple the coins and count the probability that any
  distinct tested bit on the zero path belongs to the hidden set.
  This probability must be at least `1−2ε`. It is at most `L/k`
  times the expected number of tests.

A charged point read in this argument sees a single term. Full
posting transfers, layout statistics and preprocessing aggregates
have different information costs. The result concerns a budget
estimate before execution. It does not bound the time of a query
engine or require it to implement these schedules.

## Verification

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_arrival_checks
```

The [checks](../bench/vldb/crj/rectangle_proof/lifetime_arrival_checks.py)
reprice both schedules with preparations on 1,528 parameter
choices covering `4≤g≤18`. They include 80 independent budget
decisions with the [general solver](crj-lifetime-scattered.md)
on the projected product without preparation overhead. The
adjacent masks verify every rank on both directions of `b`,
including 256 positions that vary.

The [receipt](../bench/results/crj-rectangle-proof/lifetime-arrivals.json)
contains 44 full BFS instances through `g=10`. Each verifies
literal closure and the tag join, then runs row order, column
order and both witness orders through the same retained cursor
model. The verifier compares the paid histories directly and
hashes them in pivot order. The twelve inputs through `g=7` are
also repeated under grouping by exact neighborhood. Seven cases
immediately below the threshold verify a strict improvement over
extrapolation.

For example at `g=6,d=20` all four masks have the same paid
pivot digest and 162 true demands. The optimum ranges from
244 to 320 entries. At `g=8192,d=32764` the **arithmetic**
replays of the two orders on 237,556 real cells give the following
values. The large runs need only the sparse orders and charges.

| One bits | Delay low columns | Accumulate wraps | Optimum |
| ---: | ---: | ---: | ---: |
| 0 | 360,428 | 268,697,584 | 360,428 |
| 1 | 425,956 | 268,697,584 | 425,956 |
| 4,094 | 268,632,060 | 268,697,584 | 268,632,060 |
| 4,095 | 268,697,588 | 268,697,584 | 268,697,584 |
