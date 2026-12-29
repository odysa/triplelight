# When many components can share an integer count

All arguments use the [price face and threshold construction](FACE.md). Conditional minimization, a common outside order and equal absolute signed changes give different sufficient conditions.

## Branch on incompatible states

Select $a$ components including every paid change. In each state compare the minimum total unpaid cost with the sum of the separate minima. If equal, store a common minimizer. Otherwise its total-cost minimizer misses some row minimum. Compute a minimizer of that row, pick an unpinned indicator on which the two differ and split on that indicator. Both children are feasible. Recurse, choosing the smallest minimum source set and breaking other ties by fixed orders.

Let $b$ be the maximum split depth across all initial states. Each leaf representative weakly improves every cap for its extensions. Use one integer count per leaf per state in a chain, at most $(a+1)2^b$ variables. Threshold any feasible table first. The resulting initial states are nested and each draw now has a leaf. Conversely every representative is feasible. This gives fixed-parameter tractability in $a+b$ for the stated rule or a supplied valid tree, without optimizing the tree.

One can first eliminate unselected components whose cost changes all have the same weak sign in every permitted context. Use the two extreme marginal tests. For nonnegative changes take the smallest value, the maximum of strict predecessor indicators with default zero. For nonpositive changes take the minimum of strict successor indicators with default one. Preserve reachability through deleted components. This permits back substitution attaining all projected partial minima simultaneously.

The procedure can iterate. Each partial minimum is submodular because the intersection and union of two minimizing lifts are lifts of the projected intersection and union. Applying submodularity before projection proves it after projection. Evaluate marginal tests by back substitution and conditional minima by original cuts with the remaining pins.

## One total for an ordered group

Supply $s$ individual bits and $m$ disjoint groups of other free components covering every paid change. Require two properties for each group $M$ of size at least two.

1. Every outside component reaches all members, is reached by all members, or is incomparable with all. Internal dependencies are arbitrary.
2. Adding any member in any permitted context gives the same signed vector $d_M$ across **all** caps. Verify both extreme changes per member and cap.

These tests are polynomial. Identical strict predecessor sets, strict successor sets and constant changes are a special case. Equal steps on one chain alone are insufficient. Any separate safe-row test must cover every partial size and outside assignment.

Give each group status empty, partial or full. With individual bits there are at most $2^s3^m$ states. Fix an internal order, successors first. In each partial group take the first member as a reference. A nonempty group forces all outside successors. A selected outside predecessor forces the entire group. Thus in a feasible state all partial groups can simultaneously use their references, or any internal closed sets of sizes 1 through $|M|-1$. Every such size occurs along the internal order. Changing a reference to size $q$ changes costs by $(q-1)d_M$, by deleting down to the intersection then adding up to the new set.

Pin these references and test compatibility or branch on the remaining components. Every paid cost is fixed in this reference state. Replacing each outside assignment by its leaf representative weakly improves every cap, even after resizing both sides by the same signed changes.

Increasing closures visit nondecreasing statuses and bits. Embed their sequence in a path advancing one coordinate by one level per step. There are at most $(s+2m)!$ paths with at most $s+2m+1$ states each. Infeasible intermediate states receive zero slots.

For state $\sigma$ use nonnegative integer counts $n_{\sigma l}$ of representatives $X_{\sigma l}$ at leaves $l$. Set $N_\sigma=\sum_l n_{\sigma l}$. For every partial group use a further integer $0\le y_{\sigma M}\le (|M|-2)N_\sigma$ counting members beyond the reference across the state. Charge the table
$$
 \sum_{\sigma,l}n_{\sigma l}C(X_{\sigma l})+
 \sum_{\sigma,M\ {\rm partial}} y_{\sigma M}d_M .
$$
Require the usual draw count and upper bounds. Thresholding first, then resetting partial groups for leaf selection, proves necessity. For sufficiency divide each $y_{\sigma M}$ by positive $N_\sigma$. Add the quotient to all reference sizes and a further one on as many initial draws as the remainder. The resulting sizes are legal. Use the internal prefixes independently in each group. Splitting at leaf boundaries and remainder breakpoints gives at most $2^b+m$ runs per state. The variable count is at most $(s+2m+1)(2^b+m)$, giving fixed-parameter tractability in $s+m+b$ even for binary $D$.

### Two checks on the hypotheses

Take $n$ independent unreachable $2\times2$ products with forward and reverse histograms $(6,5)$ and $(12,1)$. Each side has two even private paths joining one odd terminal path. Costs $(11,16)$ and $(13,14)$ tie at price $(1,1)$. The floors are $(11n,14n)$ and the value $27/25$ is attained with reverse probability $11/25$ in each block. Thus $t=f=n$ but one group suffices. The least slot count is $25/\gcd(25,n)$ since the number of reversals must equal $11nj/25$ and any integer from zero to $nj$ is attainable.

For a failure of numerical grouping use the [two-cap construction](TWO.md) with weights $12,12,12,48$ on $x,y,z,w$, target $24$ and implications $x,y\le w$. Use distinct incoming matching indices on $w$ without copy cycles. The block count is even. In units of 12 attainable weights are exactly $0,1,4,5,6,7$. Target 2 needs two draws averaging 0 and 4. Grouping $x,y,z$ purely by change could fix $w=0$, choose partial reference $z$ and claim one extra member. This falsely accepts one draw. The outside-order test rejects this group.

## Equal signed magnitudes with arbitrary dependencies

Pin $a$ exceptional components. Suppose all others have context-independent changes $\epsilon_i d$ across **all** caps for one nonzero vector $d$ and $\epsilon_i\in\{-1,0,1\}$. For each feasible pinned state $S$ define $q(X)=\sum_i\epsilon_i x_i$ over unpinned components. Then $C(X)=c_S+q(X)d$, with $c_S$ obtained from any extension. Paths of single permissible moves connect all extensions through intersections.

Find both extrema of $q$ by linear closure cuts. Positive coefficients charge source membership by arcs to the sink, negative ones charge sink membership by arcs from the source plus a constant. Walk from a minimizing closure down to its intersection with a maximizer and then up to that maximizer. Each step changes $q$ by at most one, so every intervening integer is attainable.

For each state use an integer count $n_S\ge0$ and sum $Q_S$ with $n_S\min q\le Q_S\le n_S\max q$. Charge $n_Sc_S+Q_Sd$. For positive counts use floor division, including for negative sums. Quotient and remainder reconstruct at most two adjacent values per state. At most $2^a$ states give fixed-parameter tractability in $a$. Common thresholds reduce the variables to $2(a+1)$ per selected order.

With no exceptions, all caps paid and some nonzero change, the lattice is $\mathbb Z d$. The optimal scalar mean lies in the interval. Whenever the period divides $j$, its $j$-fold total is integral and hence realizable. The two-cap hardness family uses several unequal step magnitudes.
