# Balancing retained search clocks without a size forecast

A product of persistent forward and reverse searches can have a
different peak footprint under different interleavings, even when
each endpoint sees exactly the same partners in the same order.
The policy below is **2-competitive for peak live charges** on a dense
ordered product with monotone, prefix-determined endpoint capacities.
The factor is best possible for deterministic policies without advance
size information. Only the first unfinished row and column need to
compete for the next step.

For an offline comparison the [Monge frontier](crj-lifetime-monge.md)
uses a sparse ledger of positive growth and final retained totals.
It recovers an optimal order and every forced row-versus-column
release precedence at the given budget.

```mermaid
flowchart LR
    subgraph Before
        A[Two partial strips] --> B[Compare whole arm loads]
        B --> C[Extend cheaper arm]
    end
    subgraph After
        D[Two partial strips] --> E[Remove each focal clock's own growth from score]
        E --> F[Extend smaller external liability]
        F --> G[Charge before retirement]
        G --> H[Transfer residual bytes and promote]
        H --> D
    end
```

## Exact model

Let rows be `0,…,m−1` and columns `0,…,n−1`. Every pair must occur
once. Each row sees columns in increasing order and each column sees
rows in increasing order. The offline comparator may use **any** linear
extension, including arbitrary interior steps.

* When `(i,j)` runs, row `i` reaches capacity `a_i(j)` and column `j`
  reaches `b_j(i)`. These sequences start from zero and never shrink
  before retirement. The new values need only be observable at the end
  of that step. Correlation is unrestricted, but the same pair must
  produce the same local prefixes in every legal order.
* Charge the sum of all live capacities immediately after growth,
  **before** releasing either clock. A finishing row then retains
  `r_i∈[0,a_i(n−1)]` bytes through the rest of the query. A column
  has the symmetric residual `c_j∈[0,b_j(m−1)]`.
* A cell may also write `u_ij≥0` bytes that remain until query end.
  These are visible on completion. They can be folded into its row
  by adding all outputs so far on that row to each prefix and adding
  the full row output to the terminal retention. This preserves every
  order's total charges. An equivalent fold into the column or a fixed
  split also works. A rule that assigns a split on revelation can be
  analyzed by freezing the resulting split for all comparison orders.
  The original price of every order is independent of the split.
* A scratch charge at an endpoint's **last** request can be included
  in its final capacity while retaining only the prescribed remainder.
  Earlier temporary growth, eviction, order-sensitive caches and
  uncharged input probes fall outside the theorem.

Use `OPT` for the smallest peak. There are no size predictions or
off-order probes. Static structures common to all orders can be added
as the same constant. This is a model for byte accounting, with no
inference about elapsed time, RSS or unrelated allocator behavior.

## The online policy

First absorb permanent output into endpoint capacities. Let `x,y` be
the first unfinished row and column. Previously completed rows and
columns form two strips. In the remaining rectangle the online policy
has served at most a prefix of row `x` and a prefix of column `y`.
Serve the corner `(x,y)` if absent. Process any retirements immediately.
A newly promoted corner may already have been served. Never pay it twice.

With the corner present let `A,B` be the current capacities of `x,y`,
and `a,b` their capacities captured on that mutual request. Define

```text
S = previous row retentions    + live column charges strictly right of y
T = previous column retentions + live row charges strictly below x

R = S + A − a
C = T + B − b
D = a + b
current live total = D + R + C .
```

These totals include all unfinished clocks, even those that have not
yet participated in the open rectangle. Extend row `x` by one partner
if `S≤T` and column `y` otherwise. Either tie direction is safe. The
comparison omits the current row's own additional growth `A−a` and
the current column's own additional growth `B−b`. They are still
included in the measured peak.

The product order makes the next partner available. To serve `(x,j)`
on the row arm, all earlier rows are complete and only row `x` in the
open rectangle could have advanced column `j>y`. The column argument
is symmetric. A corner on the final unfinished row or column retires at
least one clock immediately, so a choice never points past the boundary.

## Proof

**Release bound.** At any served corner, including the post-growth
instant of a final step before its drops,

```text
D + min(R,C) ≤ OPT .
```

If an optimal order completes `x` before `y`, at that release it
holds at least `A` for `x`, `b` for `y`, all prior row retentions
and all live column charges to the right. Indeed every such column
has then been served through `x` and cannot have retired before `y`.
The online prefix of each is at most that long. Hence `D+R≤OPT`.
If `y` finishes first use `D+C`. A tie occurs only at the common
last request, when the pre-release instant covers both bounds.

**External liability.** Suppose the policy chooses row `x` and serves
`(x,j)`, `j>y`. Let `δ` be the sum of both increments there. Then

```text
A + S + δ ≤ OPT .
```

If offline finishes `x` first, the release bound just proved on the
post-step state includes this amount. Otherwise examine the later
of the two offline instants just after growing `(x,j)` and just
before releasing `y`. All row clocks below `x` remain live at this
instant, including if the later step finishes `x`. They have served
through `y` and dominate their online prefixes. Prior column
retentions have been incurred. These give at least `T`.

At that same instant the focal row pays at least `A` plus its new
increment. If `(x,j)` came first, the new column increment survives
through the release of `y` since `j>y`. If it came second the
increment has just been bought and is counted before any drop.
Neither increment is included in `T`. Thus `A+T+δ≤OPT` on this
branch. Using `S≤T` completes the proof. Exchanging the axes proves
the corresponding bound on a column choice.

**Arm invariant.** At every charged corner, `R,C≤OPT`. Initially
both are zero. On a row step, `R` increases by `δ` and its new
value plus `a` is at most `OPT` by the preceding inequality.
`C` stays unchanged. A column step is symmetric.

If this row step retires `x`, its entire capacity drops to `r_x`.
The next focal row has no post-corner growth. Its prefix covers at
most `y`. After promotion the new row liability is the old external
sum with the new column increment and `r_x`. This is at most
`A+S+δ`. The other arm cannot increase. It loses the promoted row's
current capacity from `T` and any increase of the column baseline at
the promoted corner reduces `B−b`. If that corner is unserved, the
column was exactly at `x`. The next forced payment contributes only
to the new base, not either excess.

If a forced corner itself retires `x` then `y` was the last column.
The successor row liability is just the sum of the completed row
retentions, at most `OPT`. Again the other arm cannot increase.
The symmetric cases and the simultaneous final drop finish the
induction.

Combining the two inequalities before the drop gives

```text
peak ≤ max [D + min(R,C) + max(R,C)] ≤ 2 OPT .
```

The proof never assumes the two online partial arms occur together
offline. They need not, and charging them both to one offline cut
would give an invalid stronger conclusion.

**Sharpness without advice.** On a `2×2` product let the first corner
cost zero. If the deterministic rule chooses the row first, set both
rows to zero. Column zero grows to one only at its last request and
column one costs one throughout. Both drop to zero. The first choice
pins column one when column zero grows. Offline finishes column zero
first. The peaks are two and one. For the opposite choice transpose.
The initial observation is identical, so the instance can be fixed
before running a known deterministic policy. This lower bound makes
no assertion about oblivious randomization.

## Permanent outputs and implementation cost

A second tested implementation keeps outputs separate from the clocks.
Attribute each payment on the row arm to `S` and on the column arm
to `T`. Hold a corner payment in `D`. If an already paid arm cell
becomes the new corner, subtract that output from its arm first. When
the corner retires, move its output to the retiring side. All other
assignments remain as they were. Each output in `S` has row at most
`x`, each output in `T` has column at most `y`. The appropriate
release therefore covers all those fees. In the external bound,
`δ` now includes the next output, and both offline instants also
cover the existing corner output. That additional credit pays for its
later transfer on retirement. At a forced final-column release all
remaining row-side fees and completed retentions persist to query end.
This proves the same invariant for this variant.

With folded output, the policy needs only the two arm ends and running
external sums. On a row step add the **column** increment to `S`.
On row retirement add its retention to `S` and remove the promoted
row's current capacity from `T`. A column step is symmetric. A forced
corner adds nothing to the external sums. Its two mutual capacities
at service time are needed only in the proof. Existing constant-time
clock-size access thus allows constant additional words. Otherwise
record each clock's current size. The separate output variant can
also retain the output at each of at most `m+n−1` outstanding arm
positions for possible transfer. Either implementation uses at most
`O(m+n)` scheduler words and `O(1)` operations per step. The guarantee
prices the supplied clock model. A real allocation cap must reserve
the scheduler and any scratch buffers. The independent replay recomputes
each sum from paid prefixes and inspects the full history for diagnosis.

## Controls and failures

**Balancing the full arms.** Choosing the smaller of `R,C` instead gives
the weaker bound `2 OPT + Δ`, where `Δ≤OPT` is the largest single
joint growth. Before extending the chosen arm, its sum with `D` is
at most `OPT`. After paying, the chosen arm plus its corner costs at
most `OPT+Δ`. That covers retention transfer at promotion and the
other arm cannot increase. Apply the release bound at the **post-step**
snapshot to the smaller arm, and charge the other to `OPT+Δ`.

For `n=L+2`, take rows of zero capacity, column zero of capacity
`min(i,L)` at row `i`, and all later columns of constant capacity one.
Drop everything on the last call. A column sweep costs `L`, which is
necessary. With row-first ties the total-arm policy alternates until
both arms cost `L`. Buying one more column gives `2L+1`. If that last
row-zero cell instead needs an extra `L−1` temporary scratch bytes,
the column sweep still costs `L` but this policy reaches `3L`.

**Interior scratch.** If arbitrary cell scratch peaks are at most `H`
and disappear after each call, ignoring them gives a bound
`2 OPT + H ≤ 3 OPT` for the external policy. Here `OPT` prices scratch.
Removing the scratch can only lower the offline optimum.

That loss is asymptotically sharp for this policy. Use a square with
`n≥3`, no retained residues, clocks numbered zero and one always zero
on both axes, and every other clock costing one from the first request.
Add `n−1` transient bytes only at `(1,1)`. The online rule first
accumulates one fee at a time in the leading row and column. When
one completes, the other is short by one fee and must extend before
the promoted arm. Both leading strips therefore complete before
`(1,1)`, where `2(n−2)` live fees give a peak of `3n−5` including
scratch. This holds for either fixed tie direction. Offline can do
the upper-left two-by-two block first and then finish rows in order.
It has at most `n−2` charged columns and one charged row together.
The scratch alone forces `OPT=n−1`.

**Shrinking clocks.** Set every clock to `1,0,…,0`, with no outputs
or retention. An external score is now the current sum of the other
clocks on that side. The online rule again fills both leading strips,
now with `2n−2` live charges at the end of those strips. The initial
corner requires two. A row sweep starting with an immediate `2×2`
block can extend the two initial rows together column by column,
then finish the remaining rows one by one. No more than two fees
overlap. This violates monotonicity and gives an unbounded ratio.

## Independent verification

The [checker](../bench/vldb/crj/rectangle_proof/lifetime_balance.py)
solves a dynamic program over all nonincreasing vectors of served
row lengths. It derives column heights by counting, reconstructs
live charges from the two prefix arrays and terminal residues,
and tries every cell legal on **both** axes. It minimizes the maximum
of the current pre-release charge and the optimal continuation.
The recursion is finite, independent of the two-arm restriction and
valid even on the reported negative controls.

The [battery](../bench/vldb/crj/rectangle_proof/lifetime_checks.py)
exhausts all binary increments with zero or full terminal retention
on `1×1`, `2×2`, `2×3` and `3×2`. It adds all `4⁶` monotone binary
capacity profiles on `3×3` with zero retention. The seeded series uses
10,000 matrices up to `7×7`, with increments drawn from a common
cell variable, both aligned and opposing correlations, random retained
fractions and permanent outputs. The generated model supplies no
future costs to the decisions. The replay separately checks the
release inequality, the chosen arm's post-step bound, arm promotion,
the sum of resident fees, the accumulated external sums on folded
inputs and both fixed tie directions.

The [receipt](../bench/results/crj-rectangle-proof/lifetime-balance.json)
covers 170,856 matrices, 341,712 schedules, 174,445 snapshots with
both arms extended and 117,149 promotions to an already served corner.
The exhaustive schedules attain twice a positive optimum 1,200 times.
On 13,312 further runs with positive output, folding it into rows
increased 997 peaks and reduced 1,514 relative to the separate-output
policy. Both retain the bound. The exact DP checks the analytic families
through width seven. At 16 and 32 the verifier checks the formulas
against replay without enumerating all orders.

```sh
work=$(mktemp -d)
module=bench.vldb.crj.rectangle_proof.lifetime_checks
python3 -B -m "$module" > "$work/charges.json"
cmp "$work/charges.json" bench/results/crj-rectangle-proof/lifetime-balance.json
```

Where the head-pairs study is present, the following extra comparison
uses its release-prefix lattice. Reduce each terminal refund by its
retention and leave irreversible cell payments in the acquisition
matrix. This comparison agreed on all 170,856 monotone matrices.

```sh
export PYTHONPATH=bench/vldb/unified/radical/study/fixtures/head_pairs
python3 -B -m "$module" --lattice > "$work/lattice.json"
cmp "$work/charges.json" "$work/lattice.json"
```

## Relation to prior results

For fixed realized costs this problem is an instance of the signed
node-sum formulation of [Jin et al., Definition 2.1 and Lemma 4.3](https://arxiv.org/pdf/2312.13526#page=21).
A partner cell buys its nonnegative growth. Finishing an endpoint enables
an immediate refund of its final capacity less the retained amount.

There is also an offline reduction to
[convex bipartite budget minimization, Definition 26 and Corollary 30](https://arxiv.org/pdf/1905.13740#page=16).
Let each row refund require every cell through that row, and each
column refund require every cell through that column. Order refund
vertices by increasing row index then decreasing column index.
The refunds requiring any fixed cell form one interval. Delete zero
refunds, which preserves convexity. Any product order respects these
refund dependencies. Conversely, follow a budget schedule's refund
order, buying just the remaining cells of each required rectangle
in partner order and issuing all available refunds eagerly.
The required rectangles are downsets. Just before each requested
refund the construction has bought a subset of the budget prefix's
acquisitions and made at least its prior refunds. During that batch
the acquisitions are bounded by the same subset. After the last
refund process the remaining acquisitions in order, bounded by the
common final cost. Hence the optimal peaks agree. Offline polynomial
solvability already follows from this prior work.

Related scheduling models include
[Blelloch, Gibbons and Matias on dynamically exposed parallel DAGs](https://www.cs.cmu.edu/~guyb/papers/jacm99.pdf#page=21)
and [Babcock et al. on stream operator scheduling](https://vldb.org/vldb_journal/index.php/component/article_manager/article/905).
The statement studied here compares an online rule learning the two
increments after each committed cell to the best unrestricted
partner-order-preserving interleaving on that same realized product.
There is no claim about unrelated partial orders or general online
peak memory scheduling.
