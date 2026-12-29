# A bounded-degree matching that needs every split

Use $m=r\ge2$ roots on each side. At width one a single directed edge suffices. All costs below count actual neighbor and end-of-list events.

## The game

We consider the posting work left after endpoint checks in the [original model](../../crj-price-game-01/GAME.md). Resolve free identities and missing predicates before charging events. For a reflexive variable-to-variable path, the identity requires an active graph node. For a positive-length path, the two initial seeds alone cannot prove a return. Each search seeds its FIFO queue for free. It reads the current adjacency list through its end before taking the next vertex. It queues a newly discovered vertex only once. A suspension preserves that trace. Every root of a given role reads each list in the same fixed order.

A plan retains a prefix of the BFS from each source and of the reverse BFS from each target. Expand each vertex at most once per root. An oriented posting cell is keyed by direction, expanded vertex and previous neighbor, with a start symbol for the first event. The last event returns an end marker, even on an empty list. For each requested pair its two prefixes must suffice for direct arrival or exhaustion, or, in the meeting model, for arrival at a common vertex. The examples have distinct roots and nonempty paths, so positive-length and reflexive reachability agree.

For a plan $z$ let $n_c(z)$ count the roots reading cell $c$. Define
$$
 C_z(k)=\sum_c\min(k,n_c(z)),\qquad b_k=\min_z C_z(k),\qquad
 V_s=\min_{|\mathrm{supp}(p)|\le s}\ \max_{1\le k\le m}
       \frac{\mathbb E_p C_z(k)}{b_k},\qquad V=V_\infty .
$$
Assume positive floors. Every nonzero common nondecreasing concave price vanishing at zero is a nonnegative sum of caps. Its coefficients are successive drops of its discrete slopes, using zero for the slope after $m$. A sum of separate minima lower-bounds the minimum of the sum. Hence the worst ratio for prices fixed before the draw equals the worst cap ratio.

Some unrestricted optimal lottery has support at most $m$. Maximize $\sum_z x_z$ subject to $x_z\ge0$ and $\sum_z x_z C_z(k)\le b_k$ for each $k$. Normalizing the weights shows the optimum is $1/V$, since any lottery of ratio $v$ scales to a feasible packing of mass $1/v$. A basic optimum has at most $m$ positive entries. We construct a game for which the minimum support of an optimal lottery is exactly $m$.

## A graph that charges exactly one side

Demand only $(s_i,t_{m+1-i})$ for $i=1,\ldots,m$. Give each pair a private directed path of length $2L+1$, where $L=4m+4$. The vertex one step from each endpoint branches into that role's auxiliary structure in **search direction**. Reverse all target-side auxiliary edges in the physical graph.

~~~text
sᵢ → aᵢ → ··· → pᵢ → qᵢ → ··· → bⱼ → tⱼ       j = m + 1 − i
     ↓                              ↑
  forward                       reverse
  branches                      branches
~~~

The central edge $p_i\to q_i$ is the unique edge with tail at distance $L$ in its own direction on both traversals. Every auxiliary vertex reachable on the starting side is at depth strictly less than $L$. The branches have no way through to another path in search direction.

Consequently either direction scanning the central edge must first finish its own auxiliary structure, including the empty ends. A direct arrival costs $4L+1$ private path events, comprising $2L+1$ neighbors and $2L$ ends. Exhaustion cannot be cheaper. At an interior meeting the two distances add to $2L+1$, so at least $4L$ private path events are necessary. One side must cross. That count is attained for either chosen side by stopping it one edge short of the opposite endpoint and advancing its partner just one step.

Thus every valid plan can be replaced without increasing any cap by a choice of **one** full auxiliary traversal per pair plus the specified private path cost. In the lower bound we count private events and keep the required branch cells. Replacement may change which private cells are used, but every such cell is read by just that role-root. Every choice can be realized, since each root belongs to only one demanded pair. Making the replacement deterministic cannot increase support.

## Building the branches

Put
$$
 U=4m^2,\quad t=U+1,\quad G=8m^2+2m+1,\quad P=G+4m^2+4m,\quad A=20m^3+1.
$$
For $2\le i\le m$ set $f_i=G-2i$ and $g_i=f_i+4m$. Reserve $f_1=g_1=0$ in the formulas. Define

| Index | Forward $\alpha_i$ | Reverse $\beta_i$ |
|---|---:|---:|
| 1 | $A-\sum_{i=2}^m(P-f_i)$ | $P-U$ |
| $2\le i<m$ | $P-f_i$ | $P+2-g_i$ |
| $m$ | $P-f_m$ | $2A$ |

Apply the following recipe to $(a,F)=(\alpha,f)$ in the forward role and $(a,F)=(\beta,g)$ in the reverse role. A binary tree of size $N$ has vertices numbered $1,\ldots,N$ locally, with each child $j>1$ attached to $\lfloor j/2\rfloor$ and edges directed outward. Including its entrance arc it costs exactly $2N$ events to expand, since each vertex has one incoming arc and one end marker.

1. Make a shared chain of markers $x_2\to\cdots\to x_m$. Attach a binary tree of size $(F_m-1)/2$ at $x_m$. Starting at marker $x_i$, the shared suffix costs exactly $F_i$ events. The last marker adds its end to the tree's $F_m-1$ events. Each previous marker adds two.
2. For root index $i$ let $q_i=a_i$ except $q_1=a_1-F_2$. From the private path's branch vertex add an edge to a fresh node $z_i$. From $z_i$ enter marker $x_{\max(2,i)}$ and also attach a private binary tree of size $q_i/2-1$. The private charge is $q_i+1$, from the two connecting edges, the end at $z_i$ and the tree. The end at the path's branch vertex was already counted in the private path.

All $q_i$ are even and at least four. In particular $\beta_1-g_2=4$ and $\alpha_1-f_2=16m^3-9m^2+m+6$. The largest private tree has at most $20m^3$ vertices and the largest shared tree has at most $5m^2$. Maximum depths from a role-root are bounded respectively by $3+\lfloor\log_2(20m^3)\rfloor$ and $m+2+\lfloor\log_2(5m^2)\rfloor$, both less than $L$ by $\log_2 m\le m-1$.

Each marker has at most two incoming edges and one outgoing edge in search direction. Each other vertex has undirected degree at most three. The common chains connect all paths weakly. A traversal entering a branch can only continue toward the chain's end or a tree leaf. The opposite branches point inward relative to this traversal, so they cannot be entered. There is no directed cycle or alternative path to a target. The total size is $O(m^3)$ since only the first forward and last reverse private trees can exceed order $m^2$. Every edge is visible from some role-root. The underlying undirected graph can have cycles.

## Reduction to $m$ rows

A **split** $j$ takes $s_1,\ldots,s_j$ forward and $t_1,\ldots,t_{m-j}$ in reverse. Absorb the one extra private event per chosen branch into the common constant
$$
 H=\begin{cases}
 m(16m+18) &\text{direct},\\
 m(16m+17) &\text{with meetings}.
 \end{cases}
$$
Sort the selected indices in each role. For a selected index $i\ge2$ at rank $a$ the preceding $a-1$ roots all own its shared suffix. Its incremental charge after removing the extra event is $\alpha_i+f_i\mathbf1_{k\ge a}$ forward, or $\beta_i+g_i\mathbf1_{k\ge a}$ reverse. Index one, when chosen, already includes its suffix in $\alpha_1$ or $\beta_1$.

Any assignment choosing $t_m$ pays at least $H+2A$, more than split $m$ even at cap $m$. Otherwise $s_1$ is chosen. At a later forward rank $a$ the charge is $P-f_i\mathbf1_{k<a}\ge P-f_a\mathbf1_{k<a}$ since $i\ge a$. The reverse inequality uses $P+2$ and $g_i$. At reverse rank one, any index above one still under consideration costs $P+2>\beta_1$. Thus the split with the same number of chosen sources dominates. It suffices to keep the rows
$$
 C_j(k)=H+\sum_{i\le j}\alpha_i+\sum_{i\le m-j}\beta_i
          +\sum_{2\le i\le\min(j,k)} f_i
          +\sum_{2\le i\le\min(m-j,k)} g_i,\qquad 1\le j\le m.
$$

For $j<m$ let $D_j=C_j-C_m$. Direct subtraction gives
$$
 D_j(1)=t+\sum_{i=2}^{m-j}(4i-6m)\ge10m-3,
 \qquad D_j(m)=-U+2(m-j-1).
$$
At any $k<m$, $D_j(k)-D_j(1)$ adds at least as many reverse terms as it subtracts forward terms, each reverse term larger. Therefore $b_k=C_m(k)$ for $k<m$, while $b_m=C_m(m)-U$. In particular $b_m-b_{m-1}=t$.

## Every row has positive probability

Use the mirror index $i'=m+1-i$ and write
$$
 d=2m(G+m-1),\qquad
 x_i=(G+2i-2)/d,\quad h_i=1-x_i\quad(2\le i<m),\qquad
 h_1=1,\quad h_m=t/f_m,\quad h_{m+1}=0.
$$
All cap multipliers $w_k=h_k-h_{k+1}$ are positive and sum to one. In fact the interior $x_i$ increase strictly and are below $1/m$, while $h_m\le17/33$. A step $\mathbf1_{k\ge i}$ has weighted cost $h_i$.

Multiplying out gives $g_i x_i-f_{i'}x_{i'}=2$ in the interior. Hence $\beta_i+g_i h_i=\alpha_{i'}+f_{i'}h_{i'}$ for every $1\le i<m$, with $i=1$ following from $\beta_1-\alpha_m=t=f_mh_m$. Switching one pair preserves weighted cost. Put
$$
 D=H+A+\sum_{i=2}^m f_i h_i,\qquad B=\sum_k w_k b_k=D-Uh_m .
$$
Every split has price $D$. A lottery of ratio $v$ therefore needs $vB\ge D$. This is a lower bound from the cap constraints, using their **separate** minima.

Set $v=D/B=1+\delta$. For a random split $J$ prescribe its cumulative probabilities by
$$
 Q_1=0,\quad Q_i=\Pr[J<i]=\delta f_{i'}x_{i'}/2\ (2\le i<m),\qquad
 Q_m=1-vh_m,\quad Q_{m+1}=1.
$$
These increase strictly. The identity $d f_i x_i=G(G-2)-4i(i-1)$ proves the interior ordering. Since $B>A$ and $Uh_m<(5/2)m^2$, $\delta<1/(8m)$. Consequently each interior value lies between zero and $\delta G/(4m)<1/3$, using $G<10m^2$. Finally $1/3<Q_m<1$. This also covers $m=2$ with no interior indices.

The expected increment from cap $i-1$ to $i$ in the interior is
$$
 f_i(1-Q_i)+g_iQ_{i'}=v f_i
$$
by the same product identity. The last increment is $f_m(1-Q_m)=vt$. These are the increments of $v b_k$. Weighted equality forces the remaining constant difference to vanish. Hence $V=v$.

Conversely every optimal split lottery must achieve equality at every cap since all multipliers are positive. The last increment fixes $Q_m$. Differences between any two solutions obey $g_i\Delta Q_{i'}=f_i\Delta Q_i$ in the interior. Choose $i'$ with largest absolute difference. Since $g_i>f_i$, this difference is zero. The split law is unique and every split has positive probability. The earlier projection sends an arbitrary prefix lottery to a split lottery of no larger support, proving that **exactly $m$ deterministic plans are necessary and sufficient**. Individual meeting points can still differ.

## Why every cap is needed

The square split matrix $C$ is nonsingular. A left null vector has sum zero because $Cw=D\mathbf1$. A sufficiently small multiple could be added to the strictly positive split law without changing its costs. Uniqueness forces that vector to vanish. In the packing dual, every row constraint is tight by positivity of the primal solution, so its unique optimal cap vector is $w/D$. Removing any cap strictly lowers the optimum factor, since otherwise a reduced dual optimum extended by zero would contradict that uniqueness.

This statement concerns the individual cap constraints. For the lower bound alone one can combine the first $m-1$ weighted caps into a single price since split $m$ minimizes them all. Keep the last weighted cap separately. The two prices still certify the value, even though a lottery optimized only for them can miss an intermediate cap.
