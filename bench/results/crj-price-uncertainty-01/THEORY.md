# Robust offline pricing for retained reachability prefixes

With at most $r$ roots per role, the sharp worst-case simultaneous factors are $\sqrt r$ for a single plan and $(1+\sqrt r)/2$ in expectation against a price fixed independently of the draw. These suprema already hold when the undirected graph is a tree, every demand is true and each has a unique six-edge witness. They hold for all nonnegative scalar prices of distinct cells and deliveries, and even for a common nondecreasing concave charge per cell. An additional exact algorithm below solves the expected **scalar** game on a given batch.

See [the previous bounds and related work](PRECEDENTS.md) and the [observed costs](README.md).

## Scope

Assume a fixed graph, predicate, orientation, adjacency order and BFS. For each bound source retain one forward prefix and for each bound target one reverse prefix. A delivery reads a neighbor or list end, including empty lists. Expand a vertex at most once per search. A cell is the triple (role, current vertex, previous neighbor), with a distinguished starting symbol. An inverse predicate swaps physical orientations. Direct nonempty arrival or exhaustion certifies a key. The meeting variant also accepts compatible arrivals on both sides of that same key. Apply free identity and absent-predicate checks first. No other root's arrivals, borrowed proofs, degree lookahead, or transitive index are available.

A plan with cell multiplicities $m_c$ incurs $U=|\{c:m_c>0\}|$ distinct cells and $E=\sum_c m_c$ deliveries. Thus $U\le E\le rU$. An upper bound on per-cell multiplicity also suffices. The comparator pays the minimum at the particular price being evaluated. If all keys are free use empty prefixes. For $r=1$ the two objectives agree. Ignore identically zero prices.

## Endpoint upper bounds

Write $u=U^*$ and $e=E^*$ for separate minima. Let $x=e/u$ and $y=r/x$. Any delivery minimizer has $U\le e$ and any cell minimizer has $E\le ru$. Their simultaneous factors are at most $x$ and $y$, respectively. Choosing the better guarantee gives $\min(x,y)\le\sqrt r$.

Choose a delivery minimizer with probability $p=(y-1)/(x+y-2)$ and a cell minimizer otherwise. Each expected coordinate ratio is bounded by

$$
px+1-p=p+(1-p)y=\frac{r-1}{x+y-2}\le\frac{1+\sqrt r}{2}.
$$

For scalar prices the sum of weighted separate minima lower-bounds the joint optimum. Conversely both axes are allowed, so the worst scalar ratio of a distribution equals the larger expected coordinate ratio. Expected cost here uses a price chosen before the sample. A price selected after seeing the realized plan gives a different game.

For a common nondecreasing concave charge $g$ on $0,\ldots,r$ with $g(0)=0$, the chord $a+bm$ through $g(1),g(r)$ lies below $g(m)$ for positive integer $m$. Both $a,b$ are nonnegative because $g(1)\le g(r)\le rg(1)$. Thus $J_g^*\ge au+be$. The delivery minimizer pays at most $g(1)e=(a+b)e$ and the cell minimizer at most $g(r)u=(a+rb)u$. Dividing by $au+be$ yields the same endpoint bounds and balanced mixture. The extreme charges $g_t(m)=\min(t,m)$ suffice for verification. Every such $g$ is their nonnegative combination with coefficients $\Delta g(t)-\Delta g(t+1)$, taking $\Delta g(r+1)=0$. Summing separate lower bounds remains valid.

## Lower bounds on oriented trees

Use all $r^2$ demands from distinct $s_i$ to distinct $t_j$ and the common spine

~~~text
s_i → x → a → p → q → b → t_j
      ↓                     ↑
  k dead leaves        m private leaves per target
~~~

The $k$ leaves are outgoing from $x$. Each of the $m$ private predecessors of $t_j$ points only to $t_j$. No other edges occur. A forward search has to complete all depth-two lists before scanning $p\to q$. A reverse search must complete all depth-one lists before scanning $q\gets p$. Before either scan, the two discovery sets lie in opposite components of the tree with this edge removed. They cannot meet, arrive or exhaust. This holds in every BFS tie order. The complete product therefore forces **every** forward root to cross or **every** reverse root to cross. Otherwise one incomplete root on each side leaves their demand undecided.

| Prefix at all roots of the indicated role | U | E |
|---|---:|---:|
| Forward through crossing | $2k+2r+5$ | $r(2k+7)$ |
| Reverse through crossing | $r(2m+2)+3$ | $r(2m+5)$ |
| Forward through last target | $2k+3r+8$ | $r(2k+r+10)$ |
| Reverse through last source | $r(2m+3)+8$ | $r(2m+r+10)$ |

For example a forward crossing costs two events at the seed, $k+2$ at $x$, $k$ empty ends, two events at $a$ and the edge from $p$. Only the seed's two events are private. Finishing all forward arrivals adds $r+3$ events per root on shared lists. The last two rows are feasible upper bounds for the optima, with no optimality assumption.

Consequently every plan pays either a delivery ratio at least $B=(2k+7)/(2m+r+10)$ or a cell ratio at least $A=[r(2m+2)+3]/(2k+3r+8)$. Classify plans crossing on both sides arbitrarily. For $A,B>1$, an arbitrary distribution has worst expected coordinate ratio at least $(AB-1)/(A+B-2)$, by balancing the two lower bounds with the other coordinate at least one. Set $k=\lfloor\sqrt r\,m\rfloor$ and let $m$ grow at fixed $r>1$. Then $A,B\to\sqrt r$, giving both stated suprema. The two axes are among the concave charges. All demands are off-diagonal, so the example covers both positive and reflexive closures.

A negative control uses one edge from each $s_i$ into a common $h$-edge chain and disjoint $\ell$-edge chains ending at $t_j$. The two sides are disconnected. All forward or all reverse searches must exhaust. Their exact costs $(U,E)$ are $(2r+2h+1,r(2h+3))$ and $(r(2\ell+1),r(2\ell+1))$. Taking $h/\ell\to\sqrt r$ as $\ell$ grows also proves sharpness.

## Exact expected scalar game on a given batch

[simultaneous.py](simultaneous.py) needs a scalar minimizer returning $(U,E)$, such as the mixed-price prefix cut. Let $N$ upper-bound all delivery totals. At price $z\in[0,1]$ minimize $zU+(1-z)E$. For a returned point form $d=eU-uE$. At zero price the sign is nonnegative and at one it is nonpositive. If the sign is zero, that point attains the supporting lower bound and is optimal.

Bisect, keeping a left minimizer with positive sign and a right one with negative sign. Each line has integral intercept and integral slope $U-E\in[-N,0]$. Distinct intersections are at least $1/N^2$ apart, by subtracting fractions with denominators at most $N$. After $\lfloor\log_2(N^2)\rfloor+1$ bisections the retained lines must intersect in the bracket. Both minimize there. Otherwise another line strictly lower there would have to cross the left and right lines at two distinct bracket prices. This also handles arbitrary endpoint ties.

Mix the two plans to give expected $d=0$. At their intersection $z$, every distribution has worst ratio at least $J_z^*/[zu+(1-z)e]$. Both support plans minimize there and the normalized coordinates of the mixture agree, so equality holds. The algorithm takes at most $2+\operatorname{bitlength}(N^2)$ scalar calls including the two axes. Dyadic queries use integer prices after clearing denominators. This bound counts oracle calls, without charging for the cut construction itself.

For a strict improvement take two vertex-disjoint negative controls with $(r,h,\ell)=(2,4,3),(2,4,4)$ and no cross demands. Efficient costs are $(26,44),(27,36),(32,32)$. The best lottery restricted to coordinate minimizers has factor $8/7$ and the best pure plan has $9/8$. The exact mixture takes $(32,32)$ with probability $3/11$ and $(27,36)$ otherwise. The factor $12/11$ is certified by prices $(4,5)$ with joint minimum $288$ and separate sum $264$.

**The concave game can differ on the same instance.** Use four sources and four targets, again with all demands false. In pairs the sources point to a common hub for the pair, followed by a private two-edge chain for that hub. In reverse, each target has a two-edge private path to one shared vertex followed by a common two-edge chain. Either side must exhaust everywhere. The costs at caps $t=1,2,3,4$ are $(18,28,28,28)$ forward and $(21,26,31,36)$ reverse. Forward alone optimizes both scalar coordinates. For forward probability $p$, caps two and four impose excesses $p/13$ and $2(1-p)/7$, respectively. They balance at $p=26/33$, giving the exact concave factor $35/33$ after checking the other two caps.

## Reproduction

Run from this folder with Python 3.12 or later.

~~~sh
python3 -IBS -Werror verify.py | cmp - report.json
shasum -a 256 -c SHA256SUMS
~~~

[verify.py](verify.py) builds actual streams, records every list end, checks independent reachability and enumerates raw prefix vectors on small cases. It tests every two-vertex directed graph and nonempty demand subset in both orientations, both closures and both proof models. Family checks include crossing barriers, swapped roles, ascending and descending tie orders, and exhaustive small controls. The 511 nonempty integer antichains with $1\le U\le E\le9$ test the scalar oracle against direct lotteries, using opposite tie choices. The million-leaf rows evaluate formulas only. [report.json](report.json) records deterministic finite checks. No execution-time or systems-performance claims follow.
