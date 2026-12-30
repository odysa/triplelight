# From complete lists to shared pages

## Information and cost

Fix a predicate. Its graph is a simple binary matrix $A$ with known, feasible, labeled row and column sums. Subjects and objects have distinct roles even if their term IDs coincide. The target is one exact scalar

$$F(A)=\sum_{i,j} W_{ij} A_{ij}$$

for public rational weights $W$. The weights are fixed across every possible filling of the margins. For example, the count of the three-edge bag pattern with independent private leaves uses the original degree product $W_{ij}=r_i c_j$. The [scalar analysis](../incidence-price-source-01/margin1261/PROOF.md) derives that identity and the [linear-score proof](../incidence-price-source-01/multiplan1282/PROOF.md) treats general weights and simultaneous objectives.

Choose whole row and column lists before receiving any replies. The same choice must determine the answer on every filling. Each list $\ell$ has one fixed set of required page identifiers $P(\ell)$. The cost of a chosen list set $L$ is

$$\sum_{p\in\bigcup_{\ell\in L}P(\ell)} c(p),\qquad c(p)\ge 0.$$

Page identifiers, prices and required sets are public and reveal no further incidences. A list can be queried for no incremental price once all its pages have been paid for. A partial set of pages supplies no fragment of the list. These restrictions are essential. See [the boundary examples](BOUNDARIES.md) for a case where partial visibility halves the price.

This objective counts each distinct page once. To charge an additional fixed amount per decoded list, give each list its own private resource at that price and include it in the same union. Acquiring margins and metadata, planning, arithmetic and returning answers are additional work unless explicitly priced.

## The exactness criterion

Sort rows by nonincreasing degree. At rank $k$ the slack is

$$g(k)=\sum_j\min(k,c_j)-\sum_{i\le k}r_i.$$

At a zero cut every column attains its maximum possible occupancy in the first $k$ rows. Thus between consecutive zero cuts $s,t$ the only variable cells are the rows $s<i\le t$ and columns with $s<c_j<t$. Subtract their forced exterior. These pieces admit every combination of their local fillings. Each list touches at most one variable piece, while its pages can belong to several pieces. Charge exterior cells exactly once in the score, including when some purchased lists also return them.

Consider a nontrivial piece with $m$ rows and $n$ columns. Use its local positions and residual degrees in $g$. Every internal cut has positive slack. Call $k$ a unit drop if $g(k)=1$ and $r_k>r_{k+1}$. Define two rectangles

$$
\begin{aligned}
L_k&=\{i:i>k\}\times\{j:c_j\le k\},\\
H_k&=\{i:i\le k\}\times\{j:c_j\ge k\}.
\end{aligned}
$$

Write $U,V$ for the unprobed rows and columns. **A probe set suffices exactly when each piece satisfies at least one of the following conditions.**

1. The weights are additive on $U\times V$, so $W_{ij}=x_i+y_j$ there. This includes empty and singleton sides.
2. The rectangle $U\times V$ is contained in $L_k$ or $H_k$ for some unit drop.

For the first condition, subtract observed incidences to obtain residual row and column degrees. Sum those degrees times their respective potentials. For the second, a low corner has at most one edge and a high corner at most one missing edge. The residual degrees locate the exception. A dense high corner with arbitrary weights can still require substantial arithmetic to sum its weights.

### Why the criterion survives page sharing

A switch is a two-by-two permutation that can occur in some feasible filling. Swapping its diagonals preserves every margin. A nonzero alternating weight on a switch inside $U\times V$ gives two indistinguishable fillings with different scores. The witness filling may depend on the four addresses.

The [strict-drop interchange argument](../incidence-price-source-01/margin1261/PROOF.md) gives a useful test. For $i<h$ let $\lambda(i)$ be the largest unit drop below position $i$, default zero. Let $\eta(h)$ be the smallest unit drop at or after position $h$, default $m$. A switch on rows $i,h$ and columns $j,b$ is feasible exactly when

$$\max(c_j,c_b)>\lambda(i)\quad\text{and}\quad\min(c_j,c_b)<\eta(h).$$

For completeness, the test comes from reserving one unit at each of the four endpoints and forbidding those four cells in the residual flow. For a set of $k$ source-side rows containing $z$ of the reserved rows, the extra slack required beyond the ordinary cut capacity is the number of selected columns with $c_j\le k$ for $z=0$, one for $z=1$, and the number with $c_j\ge k$ for $z=2$. Only a maximum-sum row set at slack one can fail. A blocking cut at a tied row degree can be moved to a strict drop. At an internal tie the second difference of $g$ equals minus the number of degree-$k$ columns. Thus if both neighboring cuts are internal they have slack one too and no column has degree $k$. Move a lower blocker left by one or an upper blocker right by one. A tied lower blocker at 1 would force $g(2)\le 0$ from its two degree-one columns. A tied upper blocker at $m-1$ is excluded symmetrically. This yields the stated strict-drop criterion.

Now choose the first and last rows of $U$ and minimum and maximum degree columns of $V$, keeping the two indices distinct even on ties. A failing test for these extremes puts the entire rectangle in one of the corners. Otherwise the extreme switch exists.

For any fixed row pair admitting a switch in $V$, form a graph on $V$ joining columns whenever the switch exists. The two extremes are joined. Each other column with degree above $\lambda$ reaches the minimum. Every remaining column reaches the maximum because $\lambda<\eta$. If all switches have zero alternating weight, the difference between those two rows of $W$ is constant throughout $V$.

The two extreme columns also connect the extreme rows. Each intermediate row $a$ can pair with the first row if the minimum column degree is below $\eta(a)$. Otherwise $\lambda(a)<a\le\eta(a)\le\min_{j\in V} c_j$, so row $a$ can pair with the last row. Summing the constant row differences along paths proves additivity. This proves necessity without requiring every two-by-two submatrix to admit a switch.

For the corner property, split columns at degree $k$, assigning tied columns to either side. Slack is the sum of the missing entries among the first $k$ rows in the high columns and the present entries in the remaining rows in the low columns. Put the ties on the high side for $H_k$ and on the low side for $L_k$. Slack one gives the claimed single exception. Independence of the pieces makes the criterion necessary and sufficient for their sum. The price does not enter this argument.

## Buying pages for additive rectangles

Choose an intentionally unprobed pivot row $a$ and column $b$. Additivity inside the unread rectangle means that every remaining pair has

$$\Delta_{ij}=W_{ij}+W_{ab}-W_{ib}-W_{aj}=0.$$

For each nonzero $\Delta_{ij}$, probe row $i$ or column $j$. Let $P_i$ and $Q_j$ be their respective sets of pages and $B$ the set paid for. Then

$$
(P_i\subseteq B)\lor(Q_j\subseteq B)
\quad\Longleftrightarrow\quad
\forall p\in P_i,\ q\in Q_j,\quad(p\in B)\lor(q\in B).
$$

If neither list is covered, a missing page from each disproves the right side. An empty required set makes its list free. Each cross pair gives an undirected edge between page vertices. Merge duplicates. A loop forces purchase of its page.

A cover permits buying every fully covered nonpivot list. The pivot itself can remain logically unprobed even if its pages were bought incidentally. Receiving extra complete lists cannot invalidate an exact plan. Remove any unused pages after choosing lists. Conversely the union of the pages of any additive plan covers every corresponding edge. The optima agree. If a variant insists on literal noncoverage of both pivots, enumerate one forbidden page from each pivot list.

Enumerate all pivots, the two complete orientations and the unit-drop corners. Growing the unread rectangle inside a corner never raises the price, so the full corners suffice.

* When the two orientations use disjoint page sets in the piece, the graph is bipartite. A [layered minimum cut](CERTIFICATES.md) avoids constructing every page cross pair.
* With $h$ pages touching both orientations, enumerate the purchased subset of those pages. A forbidden vertex forces all its neighbors, and a forbidden loop is infeasible. At most $2^h$ bipartite cases remain per pivot.
* With unrestricted overlap this optimization is [NP-hard](HARDNESS.md), even after optimizing across pivots and corners.

**A pivot-only mistake.** Give both axes degrees $(2,1,1)$. Take $W_{33}=1$ and zeros elsewhere. Each first list has a private page of price one and each other list has a private page of price ten. Reading the first row and first column leaves $L_1$. That corner is nonadditive and contains at most one edge. The residual degrees determine the answer. Either cheap list alone still admits a score-changing switch. All five fillings give optimum two, whereas an additive-only policy pays ten. A nonzero pivot difference by itself need not be a feasible switch.

## Rank-one sweep

For $W_{ij}=a_i b_j$, additivity is equivalent to constant $a$ on the unread rows or constant $b$ on the unread columns. If both vary, the product of their two nonzero differences contradicts additivity. Thus inspect a whole message class left unread on one side with all lists on the other side unread, and the full corners.

For a row-class choice, charge every page carrying relevant rows and subtract pages whose relevant row labels all equal the omitted value. Apply the symmetric rule to columns. For each page let $I$ be its relevant row positions and $J$ the local degrees of its relevant columns.

| Candidate | Cuts where this page is free | Defaults for empty sets |
|---|---|---|
| High | $\max I\le k\le\min J$ | $\max I=0,\ \min J=m$ |
| Low | $\max J\le k<\min I$ | $\max J=0,\ \min I=m+1$ |

Both tests account for a page shared by both orientations. Ignore empty intervals and query only unit drops. Two difference-array updates per page and a prefix sum compute the savings for every cut. With $T$ list-page incidences, sorted margins, ranked message classes and dense page IDs, the extra work is $O(T+m+n)$ under unit-cost arithmetic. Public identifiers can first be sorted if needed.

## Bounded centered rank

Remove additive offsets by centering $W$ on any fixed row and column. Over the rationals factor the centered matrix as $a_i\cdot b_j$ in dimension $d$ equal to its rank. For an additive rectangle with pivot $r,c$, the span $S$ of $a_i-a_r$ for $i\in U$ is orthogonal to every $b_j-b_c$ for $j\in V$.

Enumerate pivots and up to $d$ other rows to span $S$. For each span take every row whose difference lies in $S$ and every column whose difference lies in its orthogonal complement. This grows the unread rectangle without breaking additivity. There are at most $mn\sum_{t=0}^d {m-1\choose t}$ span candidates, or the corresponding bound with axes exchanged. Price them together with corners and complete orientations. This is polynomial for fixed centered rank with arbitrary page sharing in one piece. Its exponent depends on the rank.
