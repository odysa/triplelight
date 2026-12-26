# Weighted page visits under a copy budget

## Question and scope

How many payload pages must a layout serve to enumerate the requested
two-key prefixes of a ternary set? A certificate uses the actual relation,
prefix frequencies, a cap on distinct items per page and a budget for
additional occurrences. It applies to any layout and to routing chosen
after seeing all requests.

One item is one **distinct** triple. Its three typed prefixes are SP,
PO and SO. Combine frequencies of reversed variants if they demand the
same set. Keys on different axes are different even when IDs coincide.
Write $d_q$ for the number of matching triples and $w_q$ for a nonnegative
integer number of complete enumerations. Omitted frequencies in an explicit
workload are zero. Without a workload every present key has weight one.
Empty prefixes contribute zero.

A page holds at most $B$ items. Every triple occurs at least once and
there are at most $R$ additional occurrences in total. Serving $q$ means
choosing pages whose union contains every matching triple. The cost $C$
is the sum of visited page counts weighted by $w_q$. A repeated request
can follow the cheapest route. We count logical page visits before cache
reuse. Metadata probes, false positives and enforcing order may cost more.
Physical I/O depends on cache and layout.

Each reported item needs one of its occurrences. A navigation summary
that alone returns an answer falls outside the model unless charged as a
payload. Metadata counts, shared reads across requests, early exits,
partial intersections and graph grammars may violate this premise.
A byte budget by itself gives no fixed tuple cap under compression.
Deduplicating a physical relation does not license removing SPARQL
solution multiplicities.

## Three prices for each prefix

Allocate $x_q$ to a three-key claim, $y_q$ to a two-key claim and
$z_q=w_q-x_q-y_q$ to capacity. All are nonnegative. One **key** here
is a full two-column prefix. For an item $e$ with keys $a,b,c$ define

$$
T_e=3(x_a x_b x_c/B)^{1/3},
\qquad P_{ij}=2\sqrt{y_i y_j/B}.
$$

Let $A_e=T_e+\max(P_{ab},P_{bc},P_{ca})$ and
$D_e=\min(P_{ab},P_{bc},P_{ca})$. Set
$L_e=\max(A_e-D_e,A_e/2)$.

Collect two discounts $L_e,A_e-L_e$ per item. Let $H_R$ be the sum of
the largest $R$ discounts, or all if there are fewer. Then

$$
C\ \ge\ \sum_q z_q\lceil d_q/B\rceil+\sum_e A_e-H_R .
$$

Any such prices work. Rounding $T_e$ and each $P_{ij}$ down before
forming the extrema is safe when the discounts are recomputed from
the rounded scores. Round the final lower bound up for integer visits.

## Proof

For each request choose a cheapest cover. Assign each matching triple
to just one selected page that contains it. Assign zero-weight requests
arbitrarily among existing occurrences. Count a prefix at most once per
page. The $z$ contribution pays the first term by cardinality.

**Three keys on a page.** Let $X_i$ be the sum of $x$ over distinct
assigned keys of axis $i$ on this page. Extend each axis's weights by
zero elsewhere. For items whose three assignments are here,
Cauchy–Schwarz gives

$$
\sum_e \sqrt{x_{sp} x_{po} x_{so}} \le
\sqrt{X_{SP} X_{PO} X_{SO}}.
$$

Fix $s,o$ and sum the products of the first two square roots over $p$.
Bound the result by the square root of the product of the two marginal
sums. Apply Cauchy–Schwarz again over $(s,o)$ against $\sqrt{x_{so}}$.
Adding missing combinations only increases this nonnegative sum.
Hölder over at most $B$ items and arithmetic–geometric mean yield
$\sum_e T_e\le 3(X_{SP} X_{PO} X_{SO})^{1/3}\le \sum_i X_i$.

**At least two keys on a page.** Each item with at least two assigned
keys picks one pair. Use the most valuable pair for an item with all
three here. Make a graph on the typed prefix keys, with one edge for
each picked pair. Two keys on different axes determine the entire item,
so the graph is simple. A triangle would have one key on each axis.
Pairwise agreement forces a consistent $s,p,o$ on all three sides. Thus
all three edges would come from one item, which picked only one pair.
This is impossible.

For a triangle-free graph with nonnegative vertex weights totaling $Y$,
the sum of edge products is at most $Y^2/4$. For two nonadjacent vertices
with positive mass, move their combined weight to the one with higher
total neighbor weight. Break ties either way. This never decreases the
edge sum and removes one positive vertex. Finish with a positive clique
of size at most two and apply arithmetic–geometric mean. Taking $y$ as
the vertex weights, Cauchy–Schwarz over at most $B$ picked pairs gives
$\sum P_{ij}\le 2\sqrt{B(Y^2/4)/B}=Y$. This lets all three pair
orientations draw on a single price per key.

**Splitting an item.** When the three assignments coincide the pages
pay $A_e$. With two pages at least one pair stays together, worth at
least $D_e$. Three pages may contribute nothing under these two claims.
The corresponding losses are at most $0$, $A_e-D_e$ and $A_e$.
The two nonincreasing discounts dominate these cumulative losses.
Counting one discount per additional page used by each item spends
at most $R$ discounts. Taking the largest possible discounts can only
increase the amount subtracted. Summing the three price channels proves
the inequality. Unused physical copies cannot invalidate it.

## Choosing prices

The checker needs no optimizer. It checks a nonnegative partition of
each integer demand in units of $2^{-20}$, floors roots with integer
arithmetic and uses half ticks for discounts. Sorting costs
$O(n\log n)$ time and $O(n)$ temporary space for $n$ items under
unit-cost arithmetic. A verifier needing just one small budget could
retain only the largest $R$ values. This implementation sorts all values.

With no copies and no pair price, fix all triangle prices except those
on one axis. For a key on that axis let $m=\lceil d_q/B\rceil$ and
$g=\sum_{e\ni q}(x_b x_c/B)^{1/3}$ using the other two keys.
The varying part is $3g x_q^{1/3}-m x_q$. Its maximizer is
$\min(w_q,(g/m)^{3/2})$. Update one axis at a time. A pair pass
selects a high-price pair per item. Holding its partners fixed gives a
term $2h\sqrt{y_q}-m y_q$ with $h$ the sum of $\sqrt{y_j/B}$
over selected partners. Clamp $(h/m)^2$ to the remaining budget.
The actual proposals round and truncate these iterations. No convergence
or optimality claim is needed.

For uniform demands a separate proposal chooses $x$ and $y$ so the
intact triangle score equals the remaining pair score. The two discounts
then coincide before rounding. This can improve on either pure price
when a budget buys a second occurrence of every item. Copy selection
still has to be feasible in real pages. A tight budget certificate
does not itself construct a good layout.

## Relationship to prior work

The page cover and redundancy model follows
[Hellerstein et al.](https://dsf.berkeley.edu/papers/jacm02-indexability.pdf).
[Workload-driven replica selection](https://arxiv.org/abs/1302.4168)
also tries to reduce the number of storage locations touched by a query.
The three-key step is a weighted triangle form of the
[fractional edge-cover bound](https://arxiv.org/abs/1711.03860).
The nonadjacent-vertex argument is the triangle-free case of
[Motzkin and Straus](https://doi.org/10.4153/CJM-1965-053-6).
The proposed combination uses the one-pair-per-item graph, a price
partition and ordered copy discounts for full RDF prefix reports.
It makes no claim of priority over all indexability bounds.
