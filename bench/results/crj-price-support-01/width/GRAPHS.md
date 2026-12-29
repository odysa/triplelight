# From weighted choices to ordinary posting lists

This lemma makes it possible to prove a lower bound in an auxiliary covering game, then use it on unweighted graphs with actual BFS prefixes. It preserves the number of roots. The two tree constructions give opposite truth values for precisely the same requests.

## Auxiliary game

Start with disjoint forward and reverse roots, each appearing in some demand in $D$. Let $r$ be the actual maximum number of roots on one side. A choice $S$ includes at least one endpoint of every demand. Each resource has a positive coefficient $c$ and a nonempty set $O$ of owners on a single side. Charge
$$
 C_S(k)=\sum_{(O,c)} c\min(k,|O\cap S|),\qquad 1\le k\le r .
$$
Combine repeated owner sets and omit zero coefficients. We assume $b_1=\min_S C_S(1)>0$. On each side every two owner sets must be disjoint or one must contain the other. This property is called laminarity.

Two useful operations require only such resources.

* **A prescribed cap curve.** For a nondecreasing concave curve $H$ with $H(0)=0$ and flat after integer $b$, set $d_i=H(i)-H(i-1)$ and $d_{b+1}=0$. A group of $b$ roots receives coefficient $d_i-d_{i+1}$ on its first $i$ roots. Choosing the full group costs $\sum_i(d_i-d_{i+1})\min(k,i)=H(k)$ on integer caps. Real breakpoints between integers cause no difficulty.
* **Ordered groups.** With forward and reverse groups indexed in the same order, demand every pair from forward group $i$ to reverse group $j$ whenever $i\le j$. The first forward group not entirely selected forces all reverse groups from its index onward. Thus every cover contains a split choosing an initial sequence of forward groups and all remaining reverse groups. All splits suffice. Multiple independent ordered systems use disjoint roots.

A deterministic projection from every choice to a cheaper or equal canonical choice at every cap never increases support. This justifies analyzing only canonical rows when they are themselves feasible.

## Transfer lemma

Let $T$ be the sum of the original resource coefficients. Use coefficients divided by $T$ in this lemma, including in the costs and their floors. To express the comparison in original units, scale the graph costs by $T/(2W)$. The common scaling cancels in all cost ratios.

For each such game, with fixed parameters and arbitrarily large integer $W$, there are the following unweighted acyclic directed graphs of maximum **undirected** degree three. All edges use one predicate.

| Variant | Demands | Answer guarantee |
|---|---|---|
| Positive tree | Original $D$ | Each requested pair has one nonempty directed path |
| Negative tree, if some pair lies outside $D$ | Original $D$ | Every requested pair is false, every edge is visible to a rooted search |
| Positive DAG | Complete product | All pairs are true, original requests still have unique paths |

Both trees are connected orientations of undirected trees. The DAG is weakly connected. The same construction for each variant works for all fixed posting orders, direct proof alone or also interior meetings, and positive or reflexive closure. The endpoints are distinct. In every case one can project every graph plan to an auxiliary choice whose cost it dominates at every cap after division by $2W$. Conversely every choice has a graph completion with arbitrarily small uniform normalized excess. The projection is independent of prices.

### Shared resources

Describe each role in its own search direction. Reverse the target side's arcs to obtain the physical graph.

Make one merge tree per role with the roots as leaves. Add the singleton sets and whole set to the family, then attach each strict subset to its smallest strict superset in the family. A node with several children merges them toward the top. Replace high-degree merges by binary ones. Place a private stem above each leaf. Immediately above the subtree for each prescribed owner set, insert a fresh unary vertex before continuing upward. Branch there into the corresponding resource tree. A root encounters that branch exactly when it owns the resource. Separating a branch from a merge keeps degree at most three. In particular each old root has only one incident edge at this stage.

For coefficient $c$ attach a balanced outward binary tree with
$$
 n=\left\lceil Wc+\tfrac12\right\rceil
$$
vertices. No path exits from this tree in the role's search direction. Expanding it costs $n-1$ returned neighbors and $n$ list ends on those vertices. The entrance event is outside this count. The $2n-1$ oriented addresses agree for all its owners because each list has a fixed order. Its normalized coefficient $(2n-1)/(2W)$ is in $[c,c+1/W)$. All other events belong to routing. No root from the opposite side can enter the resource in its own search direction, because the entrance points the wrong way.

### Positive requests on a tree

Extend the top of each merge by a chain. Join the ends by one central edge oriented from the forward to the reverse side. Choose each chain longer than the maximum distance from any root of that side to any resource vertex it owns. The central edge's tail in search direction is therefore strictly farther from that root than every owned resource vertex.

Call a root selected if it scans the central edge. Before such a scan, BFS must fully expand every owned resource, including all leaf ends. If neither endpoint of a demand scans the central edge, both discovered sets remain on opposite sides. Neither can have exhausted its search or reached the other endpoint. An interior meeting is impossible. Thus selected roots cover all demands. Their forced resource events give the desired lower bound even for plans that spend additional work elsewhere. Conversely expanding every chosen root fully certifies every request by direct arrival. There is a unique path for every cross-role pair, even for pairs outside $D$.

Strict depth matters. When resource leaves and the crossing tail share a depth, an adjacency order may allow a crossing before some leaf ends are paid. The [verifier](graphs.py) includes an example where removing the delays breaks the argument.

### Negative requests on a tree

Use the two separate merge trees with their resource branches and no central edge. Take an undemanded pair of leaves $(u,v)$, forward then reverse. Add new leaves $u',v'$ and the directed path
$$
 u'\longrightarrow v\longrightarrow u\longrightarrow v'.
$$
The new leaves retain the logical demand labels of the two replaced leaves. Replace $u,v$ in the requests by $u',v'$ respectively. The old stems ensure degree three at $u,v$ and the undirected graph is still a tree. Only the new source can reach the old forward leaf from outside its own branch, and the old reverse leaf has only the new outgoing arc to that forward leaf. Consequently the only true cross-role pair is $(u',v')$, which was excluded. Other sources and other reverse searches cannot enter the connector. The new roots still reach exactly their predecessors' resources in their own search directions. Every edge is visible, including the three new arcs.

A false pair has disjoint discovered sets even after full searches. Its own prefixes must include at least one exhaustion. Selecting precisely the exhausted roots gives the lower projection, and exhausting the roots of any cover gives a completion.

### Complete-product positive DAG

Start from the positive tree. For each pair formerly outside $D$ add a route connecting a private port of its source to a private port of its target. Each source branches outward to its ports through a balanced binary tree. Each target has a reversed tree merging its ports inward. Join each pair of corresponding ports by one directed arc. These trees touch the original graph only at roots. Subdivide the old private stems so the distance to the first old branch or merge is strictly greater than the maximum shortcut length. Keep or increase the central delays to preserve strict depth for the old resources.

The roots remain physical sources and sinks. A shortcut can be used only by its designated pair and cannot be chained. No original demand can be certified by two prefixes avoiding the central crossing, because any meeting or arrival would give a directed walk avoiding that crossing. This supplies the same projection to a cover of the original $D$. An unchosen source without a shortcut needs no further prefix. For completion expand chosen roots fully, and also run each unchosen source only through its last shortcut discovery. These extra prefixes use no resource event. The newly requested pairs have both a shortcut and the original long path. This variant gives up the undirected tree and uniqueness for the extra pairs.

## Uniform finite error and graph size

The augmented laminar family on a side of size at most $r$ has at most $2r-1$ sets. Its inclusion tree has singleton leaves and at least two children at every internal node. The resource trees use $O(W+r)$ vertices in total, with height $O(1+\log W)$. The routing, including delays, uses $O(r+\log W)$ vertices on either tree. The complete-product variant uses $O(r^2+\log W)$ routing vertices since the ports number $O(r^2)$ and extending all private stems costs $O(r\log r)$.

Write $\ell=1$ for the trees and $\ell=2$ for the complete-product variant. Bounded degree gives constantly many oriented addresses per vertex. Each costs at most $k$ at cap $k$. Rounding the $O(r)$ resource coefficients and adding all routing gives a completion of normalized cost at most
$$
 C_S(k)+O\big(k(r^\ell+\log W)/W\big).
$$
After normalization the families below have $b_r=\Omega(1)$, justified separately in each construction. Then $b_k\ge(k/r)b_r$ and the error is at most $\rho b_k$ for
$$
 \rho=O\big(r(r^\ell+\log W)/W\big).
$$
For any single fixed nonfree auxiliary game the same conclusion holds with a game-dependent constant.

Use primes for graph values after normalization. The two deterministic maps give
$$
 b_k\le b'_k\le(1+\rho)b_k,\qquad
 \frac{V_s}{1+\rho}\le V'_s\le V_s+\rho .
$$
These bounds hold for all $s$ simultaneously and also for unrestricted lotteries. In the lower direction apply the projection to each sampled plan before taking expectations. In the upper direction complete each sampled choice. Neither map increases support.

If $V_s/V>1+\theta$ with $0<\theta\le1$ and $\rho\le\theta/10$, then $V_s'/V'>(1+\theta)/(1+\rho)^2\ge1+\theta/2$ using $V\ge1$. For an additive gap $g>0$, $V_s>V+g$ and $\rho\le g/(4(V+g+1))$ give $V_s'-V'>g/2$ by the same inequalities. Thus an ideal relative gap of order at least $r^{-p}$, or an additive gap with $g/(V+g+1)=\Omega(r^{-p})$, survives with $W$ a sufficiently large absolute multiple of $r^{p+1+\ell}$ for fixed $p\ge0$. This yields polynomial **existence bounds** for the graph sizes, with generous constants.
