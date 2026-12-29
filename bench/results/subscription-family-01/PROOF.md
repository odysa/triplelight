# A connected stream that needs many distinct two-gap rows

## Model and claims

Use the [subscription tariff](../repeated-subscriptions-01/MODEL.md) in
one edition. Start empty. An event requests a column in row order, here
64 copies of word a then one of b. Split the concatenation into batches
of length 1 to 512. Coalesce equal words within each batch. A miss costs
2, a full column costs 3, and a full word row costs width plus one.
Read before writing. Admitting a requested miss costs one. Keeping a
hit and dropping a word are free. A stay between consecutive requests
of the same word occupies one slot on every gap from its source batch
through the gap before its destination. Without prefetch, keeping a
word for less time is unnecessary. Capacity is K on every gap.

A history selects binary stays. The relaxation minimizes expected bill
over distributions on histories, permitting overloads subject to the
following conditions.

* Every expected load is at most K. For each gap there is a distribution
  that always fits it and preserves **each column's entire history
  distribution**. The joint distribution may depend on the gap.
* Impose all first-round joint parity rows. For any integer function
  b of a history bounded pointwise by a constant plus nonnegative
  half-integral multiples of any gap loads, bound its expectation by
  the floor of the same expression at capacity.
* Group incoming stays by destination batch and column. Impose all
  [integer table rows](PRICES.md) on two ordered gaps with nonnegative
  prices summing to at most one. Call these triangle rows.

Write A for this relaxation. The additional rows considered below use
the same two-gap construction without the sum limit. Prices in the row
determine its coefficients and right side. A multiplier is the separate
weight assigned to that completed inequality.

Take n >= 2 blocks and K=2+2r with r >= 1. Write OPT=45n+5r and D=2/7.
The integral optimum is OPT. The value of A is OPT-nD. The best possible
value after adding at most s extra two-gap rows is OPT-D max(n-s,0).
The same formula holds for a nonnegative real budget on the **total
multiplier** in the Lagrangian bound below. These statements concern
one round over A. They exclude unrestricted iterated rounding.

## Actual events

Use six fresh columns Z,X,Y,P,U,V per block. Reuse the same r columns
F throughout all blocks. In the table a bare column means one complete
event. A suffix a emits its first 64 rows and b the final row. Concatenate
the fragments before checking event boundaries. Brackets are individual
batches. A layer of F visits every shared column once in order in
batches of at most seven events. Layer 0 instead places the first
min(5,r) such events alongside Z and then takes groups of seven.
The gaps after the lines are the logical gaps.

~~~
0 [Z F_1 ... F_min(5,r)] [remaining F in blocks of seven]
1 [Z] F [Ya]
2 [Yb Z] F [Xa]
3 [Xb X] F [Y Ya]
4 [Yb] F [P U V Xa]
5 [Xb P Ya]
6 [Yb Y X] F [Ua]
7 [Ub] F [Va]
8 [Vb]
~~~

The stream uses n(18+7r) whole events with batch lengths between 1
and 455. The width is 6n+r. No row has more than seven requests in a
batch, so buying all its misses individually costs at most 14, at most
width plus one. Thus full rows are redundant and the bill adds over
columns. With no retention the local columns cost 55 per block and
the shared ones cost 21r per block.

As a connectivity test take batches as vertices and stays as undirected
edges. The base batches connect through repeated words. Z joins the
first F block. When there is more than one group of shared columns,
the staggered initial partition connects successive groups by overlaps
with the next layer. Repeated F words join consecutive blocks. Below
we also prove the stronger operational fact that every optimum actually
uses all 2r links across each boundary.

## Two couplings

Always carry both Z words from line 0 via 1 to 2. Carry Xa and Yb
from 2 via 3 to 4. Keep **all** stays of F, including every link across
blocks. In the table P denotes both stays from 4 to 5. X and Y are
the terminal pairs ending at 6, their long stays starting at 4 and
short stays at 5. Single words denote stays starting at 4. Add only
the indicated stays. The loads and bills shown are for local columns.

| Multiplicity | Primary | Loads 4,5 | Bill | Alternative | Loads 4,5 |
|---:|---|---|---:|---|---|
| 2 | P | 2,0 | 46 | P + X | 3,2 |
| 2 | X + Y | 2,4 | 43 | Y | 1,2 |
| 1 | Xa + Yb | 2,2 | 45 | Xa + Yb | 2,2 |
| 1 | Ua + Va | 2,2 | 45 | Ua + Va | 2,2 |
| 1 | Ub + Vb | 2,2 | 45 | Ub + Vb | 2,2 |

Both lists have identical distributions of each individual column's
complete history. The only possible overloads are gap 5 for the
primary and gap 4 for the alternative. At intermediate physical gaps
the local load never exceeds two. In particular Z releases its slots
before Xa joins Yb, and the central stays of U,V and P begin alongside
the last use of the incoming Xa. An F column costs five over the
whole stream, three for initial service and two for admission.

For any pair other than (4,5) within one block, choose the appropriate
list per block to fit both gaps simultaneously. For parity use the
primary list. Replace the loads at all non-overflowing positions by K
before rounding, which only loosens the pointwise bound. The remaining
priced deviations are integers of mean zero because the exceptional
loads differ from K by even integers and average K. They cancel after
flooring. This proves every joint parity row.

For a critical pair (4,5), the four triangle vertices have no positive
violation. The fifth vertex has maximum violation D. Here is a short
reproduction independent of block count. Drop all unpriced groups.
The shared columns have deterministic full pairs, so subtract their
loads and use residual capacity two. Those deterministic groups cannot
raise a violation, and choosing their local table to be tight on the
fixed selection retains it. The two unused short-side inputs from
line 3 contribute zero load when selected according to these lists.
The remaining groups have the following weights per stay, written
as occupancy pairs, and subset masses out of seven in bit-mask order.

| Group | Per-stay loads | Masses |
|---|---|---|
| P | (1,0), (1,0) | 5,0,0,2 |
| Each of X,Y | (1,1), (0,1) | 4,1,0,2 |
| Each of Ua,Ub,Va,Vb | (1,1) | 6,1 |

The [residue recurrence](PRICES.md) gives signed maxima in sevenths
of -2,-2,0,0,2 in the [vertex order](PRICES.md). The checker verifies
these signed values on the full packet. The primary expectation
313n/7 + 5r is feasible in A. The last primary assignment is feasible
at all gaps and costs OPT.

## Why these bounds are tight

Subtract the bill from the cost with no retention to obtain saving G.
A hit when one word is requested contributes one, a full pair at a
two-word request contributes one and every pair of consecutive selected
stays on the same word contributes one. Indeed charging one write per
stay cancels the linear part of the two-word saving and leaves one on
singleton hits. Each continuation then refunds an unnecessary write.

First consider only the local columns in one block. Use l_j for load
on logical gap j. Define three kinds of integer table sums.

* H counts the full Z pair from 1 to 2 and the Ya stay from 1 to 3.
  Half price on gap 1 gives H <= 1, using offset 1/2 on Ya alone.
* L=p+c+m. Here p indicates the full P pair, c counts selected
  words among Xa,Yb,Ua,Ub,Va,Vb spanning 4 and 5, and m counts full
  terminal X,Y pairs. At (1/2,3/4) all offsets are zero.
* T_1 through T_6 use (1/2,1/4). Take the floor of each group's price
  plus an offset of 1/4 only for the group of the respective spanning
  word. Their sum is 6p+5m+c.

With capacity two, the L bound is two and each T bound is one. The
following inequalities apply to every local selection even when it
exceeds capacity.

~~~
G <= 1 + l_1 + H + 2 l_3 + L
14 L <= 4 l_4 + 9 l_5 + sum_i T_i
~~~

Z earns at most one initial bonus, a further one counted in H and one
continuation per Z word on gap 1. For X or Y let A and B be the stays
from 3 into 4 and 5, U the long word's predecessor ending at 3, and q
the short word's predecessor ending at 3 (zero on X). Let x and y be its
final long and short stays. The saving is

~~~
Uq + A + B + UA + qB + Ax + By + xy <= 2q + 2A + 2B + x + xy.
~~~

The two q terms are covered by l_1 and H. P and the remaining spanning
singletons contribute their terms in L. The second inequality follows
from l_4 >= 2p+c and l_5 >= c+m.

Now include shared columns **within** the block. Number a shared
column's six transitions 0 through 5 in order. Let a_j be the number
of selected words on transition j, e_j the full pair indicator.
Add e_1 to H, L_F=a_4+e_4 to L, and a_4 to each T. Their right sides
become 1+r, 2+3r and 1+2r respectively. On each shared central pair
the offset is 1/2 for L and for each T. The separate half price on
gap 1 needs no offset there. The additional saving satisfies

~~~
G_F <= 6 + a_1 + e_1 + 2 a_3 + L_F
14 L_F <= 4 + 19 a_4.
~~~

Fill transitions 0,2,5, which are absent from the first right side.
This cannot decrease saving. They give three bonuses. After subtracting
the nonconstant terms on the right, the remaining excess beyond those
bonuses is at most a_1+e_3 <= 3. The second line follows by checking
a_4=0,1,2. Both l_4 and l_5 increase by a_4, explaining the coefficient
4+9+6=19.

Consequently the common part of the expected saving bound under A is
1+6r+3K+(1+r). If only triangle rows are used, add
(13K+6(1+2r)+4r)/14. With the new L row add 2+3r. The resulting bounds
are 10+16r+D and 10+16r. In the latter calculation L counts the full
shared pair bonus as well as its two words. Equal two-thirds prices
with offset 1/3 per shared pair also support exactly the same L row.

Finally let a,b,c denote the preceding internal, bridging and following
internal two-bit masks for one shared column across a boundary. The
exact extra saving from joining the two histories is

~~~
[b is full] + popcount(a AND b) + popcount(b AND c).
~~~

This is at most five, and at most two if a bridge word is missing.
Every gain is counted once. Subtracting the total, including at most
5r(n-1) across boundaries, proves the stated bills and necessity of
every bridge word. Deleting one from the displayed optimum costs three.

## Distinct pairs and multiplier budget

If additional rows target only s critical pairs, use the feasible
integral choice on those blocks and the primary mixture elsewhere. All
shared histories remain fixed. Each added row on a critical pair is
satisfied by integrality there. For other pairs the earlier couplings
still apply. This gives bill OPT-(n-s)D. Adding the single L row at each
of those s pairs attains that bound by the per-block inequalities.

More generally, suppose extra rows are valid on the projected hull
of whole-column history marginals satisfying their specified gap sets
simultaneously. If some block's critical gaps never occur **together**
in any set, leave only that block fractional. For each set one coupling
enforces every capacity it contains. Thus sets of size at most h >= 2
require at least ceil(n / floor(h/2)) rows to close the gap. This is a
necessary condition, with no matching construction claimed for h > 2.

For total multiplier budget T, maximize over nonnegative multipliers
summing to at most T the infimum over A of

~~~
bill + sum_j multiplier_j * (left_j - right_j).
~~~

Use the canonical integer table rows with exact floored right sides.
Post-scaling a completed row changes the meaning of the budget and is
excluded. Every row has violation at most D on the all-primary point,
so the bound is at most OPT-nD+TD and also at most OPT by feasibility.
Conversely put multipliers in [0,1] on the n rows L, totaling min(n,T).
For each block, excess saving over its integral allowance is at most D
by the triangle certificate and at most L-(2+3r) by the local inequality
before imposing that row. Take the convex combination of these two
upper bounds with the block's multiplier. Sum over blocks and include
the bridge allowance. This proves equality at OPT-D max(n-T,0).
Any exact choice must place mass at least one on each critical pair.
Keeping only that block fractional gives bill OPT-D with no violation
elsewhere and violation at most D on that pair.

## Independent replay

[bounds.py](bounds.py) runs over the physical word requests. It rechecks
table offsets and separately computes a lower bound for every subset
of blocks using L. The scan permits every capacity violation. Charge
14 times the first line's loads and H, then either 14L or the weighted
combination of loads and triangle tables on the second line. Subtract
charges from 14 times the saving. Columns are independent. At each
request choose the incoming hit mask and store the previous hit bit
per word. This determines the continuation refund. Unrequested bits
carry through. A third bit marks a missed bridge. Maximize this score
and add back the charged right sides to bound 14 times the feasible
saving. A paired service discount absorbs every positive product in
the charges, which the checker verifies directly. The priced binary
cost therefore remains submodular.

The primary scan maximizes both choices per block after removing
unpriced bridge transitions. It checks the difference of four in
fourteenths independently for every block, then adds at most five per
shared column per boundary. This needs two local evaluations per block.
It certifies the full sequence by support size without enumerating
subsets. On the stored instances the checker also maximizes directly
along unsplit columns for all 2^n subsets and verifies the minimum loss
upon missing any bridge. This second calculation checks the result
without using the analytical split or the individual column inequalities.
