# Unpriced events can determine the entire optimal peak

The [sparse graph construction](crj-lifetime-scattered.md) retains
precedence through positions charging nothing. This distinction
matters even when both axes have known lengths and **every row and
column has a known degree, ordered purchase ranks and terminal rank**.

On a family of ordered products with `n=4g` positions per axis and
`O(n)` real cells, the hidden positions encode `k=floor((g−2)/2)`
independent bits. The optimum is exactly

```text
6g c + (3 + number of one bits) d,     d ≥ 2c > 0.
```

One sorted partner read on either axis can reveal at most one bit.
Even constant-factor estimation has a linear worst-case probe bound
when the fee ratio can scale. A supplied summary of the hidden
positions can change this result. The bound is for point or rank
access and says nothing about a batched physical reader or an
existing aggregate index.

The [positive BFS construction](crj-lifetime-arrivals.md) realizes
the same hidden bits with separate endpoint extensions, identical
paid path observations and a fixed linear-size traversal graph.

```mermaid
flowchart LR
    subgraph Before
        A[Charges and owner ranks] --> B[Discard zero-price cells]
        B --> C[Same estimated price for different inputs]
    end
    subgraph After
        D[Unpriced switch positions] --> E[Identify the forced early purchases]
        E --> F[Exact optimum]
        D --> G[Construct a matching order]
    end
```

## Product and switches

Use zero-based indices, `g≥2`, and put `p=2g−1`, `r=3g−1`.
Keep only the following cells initially.

1. In every row and column, keep its first and last partners as
   in the [two-corner frame](crj-lifetime-blocks.md). The first
   index is `g` below rank `g` and zero elsewhere. The last is
   `n−1` below rank `3g` and `r` elsewhere.
2. Keep `(i,(i+g) mod n)` for every `i`.

Charge `c` from first to last partner in each direction. A cyclic
pair in item 2 buys a ticket of size `d` that lasts through both
endings. Some tickets within the band of rows `g+j` for
`1≤j≤g−2` may be free, with their cells still present. All paid
tickets have the same size. Bill new purchases before any refunds.

For any subset `H` of those offsets `j` add the unpriced cell
`(3g,2g+j)` precisely when `j∈H`. For each offset outside `H` one
may instead add `(r,2g+j)` or omit both positions. Optionally add
one low-column cell `(r,j)` if `j∈H` and `(3g,j)` otherwise.
These positions always lie strictly between existing openings
and endings on both axes.

Let `t` count the offsets in `H` with a paid ticket at row `g+j`.
We prove exactly `6gc+(3+t)d` even allowing all these variations.
Thus the broad version with every low-column addition, every
alternative high-column addition and all tickets paid already gives
identical degrees and different optimal peaks. The adjacent switches
below strengthen the information statement.

## Three possible cuts give the lower bound

As in the two-corner problem, `x,y` count endings of ordinary
indices `0,…,r` on the row and column axes. The late groups starting
at `3g` have ending counts `a,b` in the same order. Each of these
four groups ends in prefix order. The two late groups end on line
`r` of their respective opposite axis. Stop at the first of these
events, counting the current finish for the corresponding threshold.

* `x≥1` and `y≥g+1`.
* `x=2g`.
* `y=2g+1`.

These thresholds are reached by an ordinary index strictly below
`r` and no two occur on the same step. No late index finishes
simultaneously. In particular `a,b≤g−1`. Before this cut no ticket
with row in `[0,2g)` has been refunded. Its two ordinary owners
would have forced the first threshold. A completed late row
requires the purchase at `(p,r)` and all `t` band purchases since
the first such ending is `(3g,r)`. These payments are still present.

### Both directions have reached the first threshold

Put `z=max(x,y−g)` and `s=g−a≥1`. One of `x,y−g` equals one,
hence `x+y=g+1+z`. Every clock has opened because rows and
columns zero and column `g` have finished. There are

```text
8g − (x+y−1+a+b) = 6g + s − z − b
```

live clock charges on the trial. The wraparound tickets on columns
`0,…,g−1` contribute `s`. Late columns that have already finished
contribute `b` more since their ordinary partner rows have yet to
finish. The first `z` ordinary pairs have also occurred.

Set `e=max(0,z−g−1)`. The first `z` pairs include at most `e`
band positions and exclude `p`. Also `z−1≥2e` since `z≤2g−1`.

* If `a>0` count the forced purchases `p` and the `t` band tickets,
  and ignore all band positions in the first `z`. This gives at
  least `s+b+z−e+1+t` tickets.
* If `a=0` there are at least `g+b+z−e` tickets. Here `t≤g−2`.

In both cases the excess over `3+t` is at least `z+b−e−1≥0`,
whose double covers `z+b−s`, the possible clock deficit. The
inequality `d≥2c` proves the desired price.

### The first `2g` rows finish

Now `y≤g`. The `2g` ordinary rows have incurred at least
`2g−(g−2−t)=g+2+t` paid tickets. Each of the `b` completed late
columns has also bought a ticket that still needs its ordinary
partner row. The wraparound pairs have at least `|y−a|` live
tickets since just one of their two owner prefixes has reached
each unmatched index.

If `y>0` all clocks have opened. The live count is
`6g+1−y−a−b`. The excess in tickets is at least
`g−1+b+|y−a|`. Its double covers `y+a+b−1` because `y≤g`
and `a≤g−1`.

When `y=0`, the `4g−b` live columns plus the current row and the
`b` ordinary partners of completed late columns give at least
`4g+1` clocks. If `a+b>0`, or any further ticket has been bought,
the ticket excess is at least `g`, enough to cover `2g−1` clocks.
Otherwise wait until the first purchase of a ticket outside
the first `2g` rows. No column can have closed earlier without
one of those additional purchases. At its own trial all columns
and the purchasing row are still paid, giving the same bound.

### The first `2g+1` columns finish

Here `x=0`. All rows have opened. Tickets for rows `0,…,g` are
paid and each unmatched wraparound pair contributes one ticket.
If `a=0`, this gives at least `2g+1` tickets and `4g+1` clocks.
The ticket excess is at least `g`.

If `a>0`, add the `t` band purchases and the ticket at `p`.
At least `2g+2+t−a` tickets are paid. The first late row ending
required `(0,r)`, so row zero has opened columns `2g,…,r`,
all `g` of which are still charged through this trial. Thus at
least `5g−a` clocks are live. The excess in tickets is at least
`2g−1−a`, whose double covers `g+a` since `a≤g−1`.

## A matching order

The [generator](../bench/vldb/crj/rectangle_proof/lifetime_unpriced.py)
takes one pass through the specified regions. Write each range in
increasing order and skip positions absent by definition.

1. Complete column zero. For each `j=1,…,g−1` serve `(g,j)` and
   its optional low-column event, if present. Then serve row zero
   through `r`. At this point exactly `6g` clocks are paid. They
   belong to rows `0,g,…,4g−1` and columns `1,…,r`. The only tickets
   paid are at rows zero and `3g`.
2. For each `j∈H` in order, serve `(g+j,2g+j)` and
   `(3g,2g+j)`. Serve `(p,r)` then `(3g,r)`. These positions add
   exactly `t+1` paid tickets and no new clocks. This reaches the
   claimed peak. The final step closes row `3g` and refunds its
   ticket.
3. Complete columns `1,…,g−1` in order. After each except the
   last, finish its wraparound row at column `r`. The ticket paid
   on a wraparound pair is refunded before the next one starts,
   except that row `n−1` stays active. Complete column `g`, then
   finish row zero. The column activates rows `1,…,g−1`, after
   the earlier late rows and columns have closed. The row then
   activates the remaining `g` columns. At the trial closing row
   zero exactly `6g` clocks and `3+t` paid tickets are present again.
4. For `i=1,…,p−1` finish column `i+g` then row `i`. A ticket
   already bought in step 2 needs no purchase. Otherwise at most
   one ticket is newly paid, then refunded immediately on row
   completion. Include any alternative unpriced position on row `r`
   before ending the column. Finish column `r` and row `p`,
   releasing the outstanding last wraparound ticket and ticket `p`.
5. For `i=p+1,…,r−1` finish column `i+g` then row `i`. Emit the
   final cell `(r,n−1)`. All clocks were opened by step 3.

These steps obey the sparse partner order. In particular the two
special rows `3g` and `r` process low columns first and their
high-column positions in increasing order. Their positions are
never both present on the same switched high column. Row `3g`
does its high work in step 2, while row `r` handles the remaining
high columns in step 4. Column `r` sees row zero, row `p`, then
every late row in order. The arithmetic bounds on the three cuts
and this witness agree.

## One hidden bit per point read

Pair consecutive offsets `1,2` then `3,4` and so on. For each pair
put its odd offset in `H` on a one bit and its even offset in `H`
on a zero bit. Place the other high-column event on row `r`. An
unpaired offset is always outside `H`, with its event on row `r`.
Omit the optional low-column events. Make the paired even-offset
tickets free. The set of free tickets is fixed across inputs.

Changing a bit swaps two consecutive high columns between rows
`r` and `3g`. Each row has one event in this pair and each column
has one event in the two adjacent rows. No order entry outside
these four positions changes. No switched position is charged or
terminal. Therefore both directional lists have fixed degrees and
every priced trigger and terminal has a fixed rank in its lists.
A direct cell membership or one partner returned at a chosen rank
on either axis is determined by at most one bit. Conversely any
single bit can be read by testing its odd high column on row `3g`.
An inclusive prefix count on one axis can also depend on at most
one bit since the switched intervals are disjoint. An arbitrary
range count can involve two boundaries.

This realizes estimation of `B+td` with `B=6gc+3d`, where `t` is the
number of one bits among `k=floor((g−2)/2)` bits. Give the estimator
all the common metadata above and the full family definition.
In the following results charge one operation per membership
or rank read, with no other graph access. There is no schedule
execution while estimating the peak.

### Exact deterministic depth at any factor

For a two-sided factor `R≥1`, a real-valued estimate of `v` must lie
in `[v/R,Rv]`. The deterministic worst number of probes is

```text
max(0, k − floor((R²−1) B/d)).
```

If `a` ones have appeared and `u` bits remain, a single estimate
covers every completion precisely when
`B+(a+u)d ≤ R²(B+ad)`. Necessity follows from the extreme
completions. Sufficiency follows by returning `R(B+ad)`. For
fixed `u` the hardest transcript has `a=0`. Probe distinct bits
until this condition holds. The all-zero transcript requires the
displayed depth even for adaptive choices.

### Exact worst expected probes at bounded error

For exact peak recovery with error probability at most `ε` on every
input, including any additive tolerance strictly below `d/2`, the
minimum worst expected number of probes is

```text
max(0, k − ε(k+1)).
```

For the lower bound draw `t` uniformly from `0,…,k`, then choose its
one positions uniformly. A bit probe is at least as informative as
a rank probe and repeated bits can be reused. Condition on the
learner's random choices. After any transcript revealing `q`
distinct bits with `a` ones, its posterior on `t` is

```text
(q+1)/(k+1) · binom(q,a) binom(k−q,t−a) / binom(k,t).
```

This also holds at an adaptive stopping time. The transcript
determines which positions were read, and given their answers
there are `binom(k−q,t−a)` possible completions of weight `t`.
The normalizing constant follows because every particular answer
string with `a` ones has probability `1/((q+1)binom(q,a))` under
the prior.
To see this, place a separator uniformly among a random
permutation of the `k` labels and mark the labels before it as
ones. The induced order of the `q` queried labels and separator
is uniform for the fixed query list of that transcript.

The binomial quotient is at most one by counting subsets. Hence
success conditioned on the transcript is at most `(q+1)/(k+1)`.
Taking expectations proves the lower bound. For the upper bound,
read all `k` bits with probability `max(0,1−ε(k+1)/k)` and
otherwise guess `t` uniformly. This attains the bound for every
input. For `k=0` just return `B`.

### Sharp promise lower bound for randomized factor estimates

Take an integer `L∈[1,k]` with `B+Ld > R²B`. An estimator must
distinguish zero from any input with exactly `L` ones. For
`0≤ε<1/2` define the decreasing convex function `f` by linear
interpolation between integers from zero to `k−L+1`, with

```text
f(q) = binom(k−q,L) / binom(k,L).
```

The successive decreases are
`binom(k−q−1,L−1)/binom(k,L)`. The exact worst expected cost
on this promise, hence a lower bound without it, is

```text
(1−ε) f⁻¹(ε/(1−ε)).
```

On the zero transcript, let `G` be the event of a correct
zero-class estimate and `Q` the number of distinct tested bits.
After `k−L+1` distinct misses the promise settles the input, so
we may cap the search there. Couple a uniformly hidden `L`-set to
the same random choices. Avoiding those `Q` tests leaves the same
transcript and gives an incorrect high-input result on `G`.
Thus `Pr(G) E[f(Q) | G] ≤ ε`. Convexity and `Pr(G)≥1−ε`
give the lower bound on expected probes already on the zero input.

For equality on the promise, guess high immediately with probability
`ε`. Otherwise sample distinct positions uniformly in a random order.
Choose the sample limit randomly between the two integer neighbors
of the displayed inverse value, with that mean. Answer high on a
hit and low at the limit. Each hidden set has error `ε` and the
zero input maximizes expected work.

For each fixed `R` take `c=1`, `d=n²` and fixed
`L>3(R²−1)`. The success intervals are disjoint for large `g`.
A union bound `1−f(q)≤qL/k` already forces at least
`(1−2ε)k/L` expected probes. Therefore even a fixed approximation
factor has **linear** worst expected point-query cost at fixed error
below one half. This uses a growing fee ratio. Bounded ratios can
admit a common estimate when the factor is loose.

## Verification

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_unpriced_checks
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_probe
```

The [product checks](../bench/vldb/crj/rectangle_proof/lifetime_unpriced_checks.py)
cover 2,044 primary cases, 341 cases varying the paid band locations
independently and 188 adjacent-switch cases. These include 306
budget decisions by the [general solver](crj-lifetime-scattered.md).
The [output](../bench/results/crj-rectangle-proof/lifetime-unpriced.json)
also verifies every directional rank in the adjacent-switch cases.
Larger runs reprice the full witness directly.

At `n=32,768` the adjacent-switch controls have the same 172,020
event count and 4,095 hidden bits in both price settings.

| Clock fee | Ticket fee | All-zero peak | All-one peak | Deterministic depth for factor 1.01 | Depth for factor 2 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2,192 | 5,440 | 107,757,504 | 130,034,304 | 3,697 | 0 |
| 1 | 1,073,741,824 | 3,221,274,624 | 4,400,194,043,904 | 4,095 | 4,086 |

The [arithmetic checks](../bench/vldb/crj/rectangle_proof/lifetime_probe.py)
compare 192 deterministic factor thresholds to a recursive oracle,
verify 968 conditional population distributions and certify 408
promise values by matching the explicit mixture to a lower bound
from an affine minorant. The [record](../bench/results/crj-rectangle-proof/lifetime-probe.json)
includes exact expected cost `8189/3` probes at error one third
for the 4,095-bit population problem. The second price setting with
`R=2` has `L=10` and requires at least 182 expected probes by the
promise bound. These are estimates of logical work under limited
access. No implementation speedup is inferred.
