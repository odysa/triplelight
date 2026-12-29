# Exactly $D$ or $2D$ equally likely draws

Fix a positive integer $D$. There is a polynomial reduction from CLIQUE in which the smallest number of equally likely draws attaining the optimal game factor is **exactly $D$ on yes instances and exactly $2D$ on no instances**. Repeated plans are allowed. When $D\ge2$, both cases have unrestricted minimum support two. At the smallest feasible draw count, the fewest distinct plans are then two on yes instances and three on no instances.

The data form an orientation of a single tree of undirected radius at most two. Every queried root has a nonempty first list. Every requested pair is unreachable. The paired and meeting proof rules give the same constraints. The [lattice period](README.md) of the positively priced coordinates is one for every optimal cap dual.

The decision problem for a specified number of draws is NP-complete for each fixed $D$, and also when $D$ is part of the input in binary. The same reduction works for at most $D$ draws. A polynomial-time algorithm returning a feasible number of draws within a factor strictly below two of the minimum would decide CLIQUE.

## Finite model

Use the explicit finite graph and distinct demanded pairs, with the traversal orders, direction and proof rule fixed. Each plan keeps a prefix of each rooted breadth-first search. A delivery reads the next neighbor or the end of a list, including an empty list. A cell is identified by direction, vertex and position in that ordered list. Different searches can use the same cell. Each search uses it at most once.

If $r$ bounds the number of roots per role, the cap costs of a plan are $C_k=\sum_c\min(k,m_c)$ for $1\le k\le r$, where $m_c$ is the number of purchased occurrences of cell $c$. Write $U=C_1$ and $E=C_r$. For each cap let $b_k$ be its minimum over feasible plans. At least one nonfree demand ensures all $b_k>0$. The game value is

$$
\mu=\min_{\nu}\max_{1\le k\le r}\frac{\mathbb E_\nu C_k}{b_k}.
$$

The minimum ranges over all probability distributions on plans. A schedule of $j$ equally likely draws has plan probabilities that are integer multiples of $1/j$. Minimum support instead counts distinct positive-probability plans with arbitrary real probabilities.

## Realizing an implication system

The following construction works for positive even block weights with total $N$ and even target $0<T<N$. The small blocks have binary choices $z_i$ with constraints $z_j\le z_i$. The empty and full choices are feasible. A weight-two block can be added alone to some feasible choice while preserving all constraints. In the reduction this is an edge with both endpoints already selected. The small choices need only satisfy the implications. The target will enter the game through extra demands.

Add two independent large blocks of weights $4N$ and $3N$. Let $h$ be the total number of blocks, including these two. Define

$$
d=8N,\quad x=4N+T,\quad y=4N-T,\quad M=2d+1.
$$

Here $d=x+y$ is the sum of all weights. The selected weight of a block assignment is the sum of its forward weights, including any selected large blocks.

### Searches and the underlying tree

For a block of weight $a$, take $2a+1$ forward roots each pointing to a common hub. The hub has a single outgoing leaf. Each search has two private events at its root and three shared events at the hub and leaf. Take $2a+1$ reverse roots with private incoming stars. Of these, $a/2+1$ have two incoming leaves and the rest one incoming leaf. Demand all pairs in this block's forward by reverse product. Build every block on fresh vertices.

A search reaching a hub with $j$ outgoing leaves buys $2j+1$ events from that hub onwards, including the ends of the leaf lists. The analogous count holds for an incoming star seen in reverse. This also implements the additional searches below.

All forward and reverse regions are disjoint. To connect the underlying tree, add a new center, an arc to it from each reverse star center, and an arc from it to each forward star center. The center of a shared forward component is its hub. For a private component use its queried root. Besides the new center and the star centers, every vertex is a leaf adjacent to a star center. This connects the components without changing a single inspected list. Forward searches never leave the forward stars, and reverse searches never leave the reverse stars. Hence there are no endpoint arrivals or common arrivals. Exhaustion of at least one side is necessary and sufficient for each pair, with or without meetings.

Every cover of a complete demand product exhausts all its forward roots or all its reverse roots. These two choices have respective costs

$$
f_k(a)=4a+2+3\min(k,2a+1),\qquad r_k(a)=7a+5.
$$

Switching from reverse to forward changes $(U,E)$ by $(-3a,3a)$. Each extra event strictly raises $U+E$. A demand from any forward root of block $i$ to any reverse root of block $j$ imposes $z_j\le z_i$ on these choices, with one denoting forward. Any infeasible choice repaired by further purchases has higher price.

### Additional searches that fix the endpoint target

Put $R=7d+5h$, the common all-reverse cost of the blocks. Add independent background searches with endpoint costs

$$
A=3(yM+d)-R,\qquad B=3xM-R,\qquad J=B-A=3(2TM-d).
$$

The gap $J$ is positive and even. Make two separate pairs of forward roots with shared suffixes of lengths $J-1$ and $1$. They contribute $J+8$ to $U$ and $2J+8$ to $E$. Supply $A-J-8$ more units with private forward stars of lengths three and five. Indeed

$$
A-J-8=3(4N-3T)M-d-5h-8>8
$$

since $N\ge4$, $T<N$, and $h\le N/2+2\le N$. Every integer at least eight is a sum of threes and fives. Pair each background root with the same reverse root having a private incoming star of odd cost strictly greater than $B$. These background forward searches together minimize every cap. Their charge is $B$ from cap two onwards. All queried first lists are nonempty, including the two forward roots sharing a suffix of length one.

### The price certificate

The minimum-price plans at $U+E$ are exactly the feasible block choices with the forward background. Within each block both pure choices tie, and every extra event raises price. The background guard costs more at every cap. Globally all forward and all reverse satisfy the implications. For selected weight $s$ the cost is

$$
(U,E)=3(yM+d-s,\ xM+s).
$$

A cover contains a full side of each product, so no additional purchases can improve on the independent minima. Thus the exact endpoint minima are $b_1=3yM$ and $b_r=3xM$. The minimum price $3d(M+1)$ gives $\mu\ge1+1/M$. Equality requires every plan in the support to minimize the price and the mean selected weight to equal $x$.

For the upper bound keep the $4N$ block forward and the $3N$ block reverse. Use **any** feasible law on small choices with mean selected weight $T$. One is the mixture of full and empty choices with probabilities $T/N$ and $1-T/N$.

For $k\ge2$, the sum of the background cost and the independent block minima is a lower bound $L_k$ on $b_k$. This holds even for repairs because every cover contains one full side of each product. Also $L_k\ge3(xM-d)$, since no block saves more than $3a$ against all reverse. Set $z=k-1$ and write $(u)_+=\max(u,0)$. Dividing the excess above each independent minimum by three, a reverse choice contributes $(a-z)_+$ and a forward choice contributes $\min(a,(z-a)_+)$. For the stated law the expected total excess divided by three is bounded as follows.

| Range | Upper bound |
| --- | --- |
| $1\le z\le 3N$ | $3N-z+N$ |
| $3N\le z\le4N$ | $N$ |
| $4N\le z<8N$ | $z-4N+T$ |

In the last range all small blocks have saturated. All displayed bounds are at most $x-1$. Therefore $\mathbb E C_k\le L_k+3(x-1)<(1+1/M)b_k$ throughout these ranges, using $M>d$. For $k\ge8N+1$ the maximum possible multiplicity is at most $8N+1$, even with extra purchases. Every such cap equals $E$. The target therefore gives equality at both endpoints and at every copy of $E$. This proves $\mu=1+1/M$.

Only $U$ and copies of $E$ can receive positive weight in an optimal cap dual because the displayed law has strict slack elsewhere. Both types are needed since $\mu>1$. The tie between full and empty small choices forces the weight of $U$ to equal the sum of delivery weights. Hence every optimal dual has the same minimizing face. Suppressing duplicate delivery coordinates, its difference lattice is $6\mathbb Z(-1,1)$ by even weights and the switchable weight-two edge. The desired displacement from all reverse is $3(-x,x)$, in that lattice. The least positive multiplier needed for this membership is one.

## Composing two choices of weights

### A target at half the total

For CLIQUE take a simple graph on $v$ vertices with $e\ge1$ edges and query $3\le p<v$. Trivial excluded instances can be decided directly. Set $b=1+\max(e,\binom p2)$. Give each vertex weight $2b$ and each edge weight two, requiring its two endpoints. Write

$$
W=2(bv+e),\qquad t=2(bp+\tbinom p2).
$$

Then $0<t<W$. By division by $b$ after halving the selected weight, a choice has weight $t$ exactly when it selects $p$ vertices and every possible edge between them.

Add two blocks with weights $3W-2t$ and $2W$. The second requires the first. The new total is $P=6W-2t$ and the target is $P/2=3W-t$, an even integer. Choosing neither added block gives at most $W<P/2$. Choosing both exceeds the target. Selecting only the first leaves exactly $t$ to be selected in the original graph. Therefore weight $P/2$ is feasible exactly in the clique case. Regardless of the graph, the two extreme choices of weights zero and $P$ have mean $P/2$.

### A prescribed draw count

Use this entire half-target family as the inner family. Put

$$
Z=3P,\qquad T=(2D+1)Z,\qquad H=DT-P/2,\qquad N=H+Z.
$$

Add two blocks of weights $H$ and $2P$. Require the implication inequalities $z_{2P}\le z_i\le z_H$ for every inner block $i$, using the subscripts to identify the two new blocks. All weights and $T$ are even. We have $0<T<N$. The weight-two edge remains switchable with the $H$ block chosen and the $2P$ block absent. Apply the rooted construction above to these small blocks of total weight $N$.

On a draw the small weight is zero, $N$, or $H+s$ for an inner choice of weight $s$. Call the last case a partial choice. Its difference from $N$ is $Z-s$, between $2P$ and $3P$. For $j$ draws let $L$ be the sum of those differences over partial choices only. The small weight summed over all draws is congruent to $-L$ modulo $N$. Either orientation of either large block contributes a multiple of $N$. Thus every optimal schedule must satisfy

$$
L\equiv-jT\pmod N,\qquad 0\le L\le jZ.
$$

For $1\le j\le2D$ we have $jZ<T<N$. When $j<D$ the least residue is $N-jT=(D-j)T+5P/2>jZ$. When $D<j<2D$, we have $N<jT<2N$, so the least residue is $2N-jT=(2D-j)T+5P>jZ$. Neither range is possible.

At $j=D$ the only allowed residue is $5P/2$. Exactly one partial choice is required, and its inner weight is $P/2$. This requires a clique. Conversely the corresponding partial choice has weight $DT$. Take it once and the empty small choice $D-1$ times, keeping the two large orientations as in the upper bound. This is an optimal $D$-draw schedule.

At $j=2D$ take two partial choices with respective inner weights zero and $P$, then $2D-2$ empty choices. Their total small weight is $2H+P=2DT$. This always attains the optimum with the prescribed large orientations. It closes the gap exactly.

For a no instance the residue at $2D$ is $5P$. A partial difference is between $2P$ and $3P$, so precisely two partial choices occur. Their inner weights sum to $P$ and must be distinct because $P/2$ is unattainable. When $D\ge2$ at least one further draw is nonpartial. Thus at least three distinct plans are required at the minimum draw count, and the construction attains three. In a yes instance with $D\ge2$ the minimum-draw law uses two plans. For $D\ge2$ on either kind of instance the unrestricted support minimum is exactly two by the full and empty small choices and the exclusion of one draw. At $D=1$ a yes instance instead has a pure optimum.

### Why the half-target step is necessary for the exact gap

The simpler construction uses the original graph weights directly, with $P=W$ and $H=DT-t$. The loss per partial choice is still between $2W$ and $3W$. At $D$ draws its required sum is $3W-t$, forcing one partial choice of inner weight $t$. For other positive counts below $2D$ the same residue argument excludes all schedules. This proves a lower bound of $2D$ in the no case.

Equality can fail without the preliminary step. Take five vertices, one edge and a requested clique of size four. Then $W=72$ and $t=68$. At $2D$ draws the required loss is $2(3W-t)$, strictly between $4W$ and $6W$. Exactly two partial choices would be needed, with inner weights summing to $136$. All attainable inner weights are congruent to zero or two modulo fourteen, whereas $136$ is congruent to ten. The half-target construction ensures the necessary two choices exist.

## Encoding and verification

The quantities $W,P$ are $O(v^3)$ and $N=O(D^2v^3)$. The expanded tree has $O(N^2)$ vertices and arcs. The complete demand products and the background need $O(N^2)$ pairs. Each identifier uses $O(\log N)$ bits. The reduction is polynomial for fixed or unary $D$. Binary-input hardness follows already from a fixed slice. Expanding the construction for a variable binary integer would incur a dependence on its numerical value.

For membership in NP, compute each exact single-cap minimum by a finite prefix cut. Use one vertex per position of each complete search. The true purchases form prefixes. For each maximal false entry $(i-1,j-1)$ of a pair's monotone certification table require forward event $i$ or reverse event $j$. These clauses together are sufficient because each false entry lies below a maximal false one. A purchase is on the sink side for forward and the source side for reverse. Require forward earlier-to-later arcs, reverse later-to-earlier arcs and a forward-to-reverse arc for each clause. For each cell and cap, a weighted auxiliary vertex can pay either the cap or the number of purchased owners. In forward direction put capacity $kw_k$ from the source to the auxiliary and capacity $w_k$ from it to each owner. Reverse the arcs and swap terminals for reverse direction. Complete searches, certification tables and all cap gadgets have polynomial size in the explicit input. Each search inspects at most one event per arc and one end per reachable vertex.

By finite linear programming duality, $\mu$ equals the maximum of $\min_z w\cdot C(z)$ over $w\ge0$ with $\sum_k b_k w_k=1$. There is a polynomial-size linear program for this maximum. Include all weighted gadgets, use a flow variable on each arc and maximize flow value jointly with the prices. Capacities are linear in the prices. Since $\sum w_k\le1$, one plus the total number of positions suffices for each hard arc. Max-flow min-cut gives the weighted optimum for fixed prices. The bounded rational program admits a polynomial-bit optimal vertex. This also allows the verifier to compute the unrestricted game value exactly by polynomial-time rational linear programming.

For a proposed draw count $j$ in binary, certify an integer source-side count $h_v$ between zero and $j$ per event vertex, with source count $j$ and sink count zero. On every hard arc require $h_u\le h_v$. Purchase counts are $j-h_v$ for forward and $h_v$ for reverse. At each cell sum its $k$ largest counts, padding with zeros. Sum over cells and require at most $j\mu b_k$ at every cap.

Any valid schedule gives such counts, since on every draw the purchases among any fixed $k$ owners are at most the capped cost. Conversely put $v$ on the source side on draw $i$ exactly when $h_v\ge i$. These cuts satisfy every implication. Purchase times are nested among owners of the same cell because every owner has the same role. Thus the largest-count bound holds with equality at each cell and cap simultaneously. Each count has $O(\log(j+1))$ bits. The certificate can be checked by sorting and integer arithmetic without expanding $j$ draws. For the variant asking about at most a specified count, also certify the positive integer $j$ within the limit.

## Which parameter helps

The hardness for each fixed $D$ excludes even an XP algorithm parameterized by $D$ alone unless P equals NP. The same obstruction applies when adding the unrestricted minimum support, the paid lattice period and the radius of the data tree to that parameter. The construction places no corresponding restriction on the demands.

A different parameter yields a positive result. Fix a verified optimal cap price and maximum flow. Let $f$ count just the free residual strongly connected components that contain purchase vertices. Preserve their reachability through all auxiliaries. For this supplied face the draw decision is fixed-parameter tractable in $f$, even for a binary draw count.

Every draw of an optimal schedule minimizes the price. Extend each assignment to a minimum cut by optimal placement of each auxiliary. Source sets of minimum cuts are closed under residual successors. Their source counts are therefore nondecreasing along residual arcs. Taking common thresholds of those counts gives nested minimum cuts and cannot increase any cap. Project them onto the purchase components. This chain extends to a maximal one by taking components in decreasing order of count and placing successors first within ties. Every projected closed set lifts to a full minimum cut by [residual closure](README.md).

Enumerate at most $f!$ such component orders. For one order let $P_0,\ldots,P_f$ be the resulting chain of plans. Use nonnegative integer variables $n_i$ with $\sum n_i=j$ and $\sum_i n_i C_k(P_i)\le j\mu b_k$ for every cap. This is exact by the chain argument and the converse obtained by drawing each plan $n_i$ times. Lenstra's fixed-dimensional integer programming theorem gives a running time of the form $g(f)$ times a polynomial in the input bit length. This parameter depends on the supplied optimal face. The claim does not require finding a price that minimizes $f$. A compressed histogram of increments by itself lacks the projected order needed by this algorithm.

See [checks and mathematical antecedents](CHECKS.md) for the finite tests and scope.
