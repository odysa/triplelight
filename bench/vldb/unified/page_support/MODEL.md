# Cost of complete two-key reports under a copy budget

## What the checker certifies

Given a set of triples, a count of complete requests for each SP, PO or
SO key, page capacity $B\ge 1$ in distinct items, and at most $R$ extra
occurrences, how many logical page visits must even an optimal layout
serve? Counts include requests in both orders of the same two fields.
Each query may choose a cheapest set of pages after seeing the layout.
This is an integer **reporting** cost. A page can satisfy requests for
different keys and gets charged separately to each.

Every triple occurs at least once. Every reported item needs one actual
occurrence on a visited page. Free answers from summaries, sharing reads
between separate requests, early stopping, joins that bypass full reports
and payloads that generate additional tuples can violate these assumptions.
The model counts logical visits before caching. It provides no byte,
latency, throughput or process-memory guarantee. A fixed byte page with
variable compression requires an independently justified item cap.

## Scores

Use $d_q$ for the number of triples with typed key $q$ and $w_q$ for its
nonnegative integer request count. Use any active price $0\le u_q\le w_q$.
Reserve the rest for a cardinality floor. For three nonnegative coordinates
define

$$
F(v)=\min_{\substack{0<r_i\le 1\\r_1r_2r_3=1/B}}\sum_i r_i v_i.
$$

Every feasible $r_i$ lies in $[1/B,1]$. Thus the gain when one coordinate
increases by $h\ge 0$ is between $h/B$ and $h$. A minimum of these linear
functions is concave, homogeneous and superadditive.

For a triple sort its three active prices as $a\ge b\ge c$. Use

$$
A=F(a,b,c),\qquad D=a/B+F(b,c,0),\qquad E=(a+b+c)/B.
$$

Collect the two discounts $A-D,D-E$ for each triple. Write $H_R$ for
the sum of the largest $R$ discounts, taking all of them if necessary.

**Claim.** The total cost satisfies

$$
C \ \ge\ \sum_q(w_q-u_q)\lceil d_q/B\rceil+\sum_e A_e-H_R.
$$

The code rounds down $BA$ and $BD$ after placing the active prices on
a $2^{-20}$ grid. It computes $BE$ exactly at that scale, subtracts
discounts computed from the rounded scores and rounds the lower bound
up once. A bad price proposal can weaken the answer without invalidating it.

## Proof by assigning each leg independently

Choose one cover for every key. Each matching item assigns that key to
one occurrence in its cover. Assign zero-weight keys arbitrarily. These
assignments suffice because repetitions of the same request can all use
the cheapest cover. The reserved prices pay the first term by capacity.

On a page, let $v_e$ have the three active prices of item $e$, setting
unassigned coordinates to zero. We claim that the active prices of the
distinct assigned keys pay at least $\sum_e F(v_e)$.

First consider any weights $h_q\ge 0$ on the page's distinct keys. For
axis $i$ let $X_i$ sum the weights on that axis. Extending missing
entries by zeros gives the weighted projection inequality

$$
\sum_e \sqrt{h_{sp}h_{po}h_{so}}\le\sqrt{X_{SP}X_{PO}X_{SO}}.
$$

Indeed, for fixed $s,o$ sum the square root of the first two factors over
$p$. Cauchy–Schwarz bounds this by the square root of the product of
their marginal sums. Apply Cauchy–Schwarz over $s,o$ against the remaining
square root. Completing the nonnegative sum can only increase it.
Hölder on at most $B$ items and the arithmetic–geometric mean give

$$
\sum_e 3(h_{sp}h_{po}h_{so}/B)^{1/3}
\le 3(X_{SP} X_{PO} X_{SO})^{1/3}\le \sum_i X_i.
$$

**Local price increases.** For each item independently choose $t_e\ge v_e$
coordinatewise, even on missing legs. Take $h_q$ to be the largest
chosen coordinate for key $q$ on the page. The total $h$ exceeds the
actual assigned prices by at most $\sum_e\|t_e-v_e\|_1$. For each key
the largest increase is at most the sum of the increases. This remains
true for a key with no assignments, whose starting price is zero.
By monotonicity of the last display, item $e$ can therefore claim

$$
3(t_1t_2t_3/B)^{1/3}-\|t-v\|_1.
$$

This expression never exceeds $F(v)$. Apply arithmetic–geometric mean
to $r_i t_i$ and use $r_i\le1$. The following choices attain equality.
Here $a\ge b\ge c$ denote the coordinates on this one page, possibly
including zeros. Test the rows in order.

| Condition | Chosen $t$ | Score |
| --- | --- | --- |
| $a>Bb$ | $(a,a/B,a/B)$ | $a/B+b+c$ |
| $ab>Bc^2$ | $(a,b,\sqrt{ab/B})$ | $2\sqrt{ab/B}+c$ |
| Otherwise | $(a,b,c)$ | $3(abc/B)^{1/3}$ |

For a nonzero triple choose $r_i=(t_1t_2t_3/B)^{1/3}/t_i$.
These are feasible and equal to one at each coordinate that increased.
For the zero vector both expressions vanish. This proves the page claim
for arbitrary mixtures of singleton, pair and complete assignments.

**Copies.** An item assigned to one page earns $A$. Three distinct pages
pay $E$. With two pages the pair earns its score and the lone leg earns
its price divided by $B$. Relative to three singletons the pair surplus
$F(x,y,0)-(x+y)/B$ is nondecreasing in each argument by the slope bound.
Thus pairing the two smallest prices gives the smallest total $D$.

Superadditivity gives $A\ge D\ge E$. The first discount is at least the
second. To prove $A+E\ge 2D$, reduce $a$ to $b$ by the lower slope
bound. It remains to show $F(b,b,c)+c/B\ge2F(b,c,0)$. When $c\ge b/B$,
the right side is $4\sqrt{bc/B}$. Apply arithmetic–geometric mean to
three copies of $(b^2c/B)^{1/3}$ and one of $c/B$. For $c<b/B$ the
right side has slope two while the left has slope at most $1+1/B$,
so the inequality survives. It also survives rounding because $BE$ is
integral on the same grid and $\lfloor BA\rfloor+BE\ge 2\lfloor BD\rfloor$.

Each item consumes at most one discount per extra occurrence. The top
$R$ discounts maximize the loss for the independent item menus under
this single constraint. Ties can place a first discount before its
partner. The maximizing menus may have no simultaneous page realization.
Computing all budgets takes $O(n\log n)$ time and $O(n)$ space under
unit-cost arithmetic.

## Independent improvements and controls

For $B\le3$ replace the three-coordinate score by $a/B+b+c$ everywhere.
At each price threshold keep the assigned keys whose prices reach it.
For each key join its active items by a spanning tree. Each edge saves
one visit relative to paying once per occurrence. Two distinct triples
share at most one key. Three mutually adjacent triples must agree on the
same two fields, since changing different coordinates would put the other
two triples at distance two. Their common tree cannot contain a triangle.
With $m\le3$ active items this is a forest with at most $m-1$ edges.
Thus the page pays at least the number of active legs minus
$m(1-1/B)$. Integrating over thresholds gives the claimed score.
The resulting discounts are $(1-1/B)b,(1-1/B)c$. A two-by-two square
with the common predicate fixed defeats this forest argument at $B=4$.

A separate threshold sweep in the checker starts from $\sum_q d_q w_q$
and upper bounds savings. At each level omit keys with no possible
saving. Consider any subset of $k$ axes. Let $n$ items have at least one
active key there, with $d$ active incidences and per-key savings cap
$U=\sum_q(d_q-\lceil d_q/B\rceil)$ on the subset. Ignore all other axes.

A page containing $m$ such assigned items saves at most

$$
\sigma_k(m)=k m-\lceil k m^{1-1/k}\rceil .
$$

Fill in the $k$ keys of each item on that page, irrespective of their
original assignments. Each addition can only preserve or increase
savings. One projection is nonempty, two jointly identify a triple
and three obey the projection inequality. Applying arithmetic–geometric
mean gives the expression above. Set $\rho=\max_{1\le m\le B}\sigma_k(m)/m$,
also bounding $m$ by relation size. At this level savings are at most

$$
\min\{U,\lfloor\rho\min(n+R,d)\rfloor,\lfloor\rho n\rfloor+R\}.
$$

The middle term counts active occurrences. For the last term keep
each item's most heavily assigned page. With at most three legs, each
other page holds just one assignment for that item. Moving it onto the
kept page loses at most one saving and never enlarges a page. Add the
per-key cap on excluded axes, minimize over the seven nonempty axis
subsets and sum the resulting savings bounds over thresholds. This
certificate uses full demands independently of the active price split.

The original [two-channel check](CHANNELS.md) is retained for comparison.
Using $u=x+y$ dominates it before the threshold improvement. Superadditivity
allows the intact score to pay the triangle with $x$ plus any one pair
with $y$, and any actual two-page assignment pays at least the original
minimum pair. Its two discounts bound the loss for the original menus
even when individual discounted choices cannot be realized. The checker
compares rounded answers for every individual price proposal as well.

## When the bound is exact

On a full grid use axis weights $a,b,c$ in decreasing order, indexed by the
**missing** field of each two-key request. Set active prices to full weights.
If the minimizing widths $1/r_i$ are integers, partitioning the grid into
these boxes attains $A$ per item. A page of widths $h_i$ charges $B/h_i$
keys on axis $i$. For $D$, partition into lines of length $B$ on the
first axis and separately into optimal rectangles in the last two axes.
For $E$ use three line families. This requires grid lengths divisible by
each chosen width. Each route covers every matching item on an assigned
page. The lower bound certifies that no other route can cost less.

At $B=64$ the checker constructs the following examples on a $64^3$
relation. The columns report total weighted visits.

| Weights | Whole box | Pair box | No copies | One extra per item | Two extra per item |
| --- | --- | --- | ---: | ---: | ---: |
| 1,1,1 | 4×4×4 | 1×8×8 | 196608 | 69632 | 12288 |
| 8,1,1 | 16×2×2 | 1×8×8 | 393216 | 98304 | 40960 |
| 64,4,1 | 32×2×1 | 1×16×4 | 1310720 | 393216 | 282624 |

For each row, mix adjacent designs in blocks of $64^2$ items. For the
first transition take coordinatewise least common multiples of the
three participating page shapes. For the second, keep the first-axis
lines throughout and replace the rectangles independently inside
$1\times64\times64$ blocks. Because every item has the same two
discounts and the discounts are ordered, the interpolated costs attain
the bound at all 129 tested budgets per workload. Each representative
block is checked by enumerating items and obligations explicitly.

A restriction to integral rectangles is unsafe in a lower bound for all
layouts. With seven corners of a binary cube and $B=7$, one page pays
12 visits for unit demands. Any integer rectangle of volume at most seven
has sum of reciprocal side lengths at least $11/6$, so applying it to
each item would wrongly demand more than 12 visits. The checker preserves
this counterexample.

It is also unsafe to require $r_i\ge 1/d_{q_i}$ for the active
coordinates in the minimum defining $F$. Consider $000,001,010$ with
$B=3$ and unit requests on SP=00 and SO=00. One page costs two.
With the extra constraints the two outer items earn $1/2$ each and the
middle item earns $2/\sqrt{3}$, exceeding that cost. The two active
keys can save visits on the same page. The separate residual term
handles the cardinality floor without imposing this unsound condition.

## Scope and antecedents

[Hellerstein et al.](https://dsf.berkeley.edu/papers/jacm02-indexability.pdf)
develop the indexing scheme model and access-versus-redundancy question.
[Kumar, Deshpande and Khuller](https://arxiv.org/abs/1302.4168)
optimize average query span under replication. The three projections here
use the triangle case of the [fractional edge-cover inequality](https://arxiv.org/abs/1711.03860).
The unweighted geometry is closely related to
[Lev and Rudnev on minimizing sums of projections](https://arxiv.org/abs/1610.02504).
The items of interest for further comparison are the assignment-specific
price increases, the three resulting scores, the integer copy discounts
and their tight examples for simultaneous RDF reports. These notes
establish the stated model results without asserting historical priority.
