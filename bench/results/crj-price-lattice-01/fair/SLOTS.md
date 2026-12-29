# The mean-bit penalty of using the minimum number of slots

For every odd $D\ge3$ and every multiple $B\ge 2D$ of $D$, there is a [posting game](README.md) with
$$
 L_*=2,\qquad
 L_D=L(\text{uniform on }D\text{ outcomes})\ge\lceil\log_2 D\rceil,\qquad
 DB\le D_{\mathrm{bits}}\le D\sum_{i=0}^{D-2} B^i .
$$
In fact the lower bound on bits applies to every optimal law implementable in fewer than $DB$ slots. The penalty at $D$ grows without bound both additively and multiplicatively as $D$ grows. Even fixing $D$ allows $D_{\mathrm{bits}}$ to grow arbitrarily. The component marginals in this example vary among optimal laws. This freedom matters for the [fixed-marginal bound](README.md). Sampling with two bits on average can require more than two slots.

## Encoding levels

Let
$$
 N=2D B^D,\qquad s_i=2D B^i\quad(0\le i<D),\qquad T=2\sum_{i=0}^{D-1} B^i.
$$
The small blocks have weights equal to successive differences in the list $0,s_0,\ldots,s_{D-1},N$. The weights are positive even integers. Each block can be selected only if every previous one was selected. Thus the total selected small weight is one of the listed levels. Add independent blocks of weights $4N$ and $3N$.

Use the [rooted implication construction](../proof/DRAW.md) with target $T$. We give the needed price argument below. We do not assume the switchable weight-two block used there to prove lattice period one. Here the optimal ratio is $1+1/(16N+1)$ and every optimal law has mean total selected weight $x=4N+T$. Conversely, fixing $4N$ selected and $3N$ unselected, any small law of mean $T$ is optimal.

## Slots force a uniform label

Every possible selected weight is divisible by $2D$. Since $T\equiv 2\bmod 2D$, attaining $x$ in $M$ slots forces $D\mid M$. Choosing each $s_i$ once with the indicated large blocks attains $D$ slots.

Suppose $M=\ell D<DB$. Let $c_i$ count the slots with small level $s_i$, permitting the large blocks to vary arbitrarily. Reduce the total weight equation modulo $N$, then divide by $2D$. This gives
$$
 \sum_{i=0}^{D-1} c_i B^i \equiv \ell\sum_{i=0}^{D-1}B^i\pmod{B^D}.
$$
Write $S=1+B+\cdots+B^{D-1}$. The residue $\ell S$ has all $D$ base-$B$ digits equal to $\ell<B$. On the left, carry each count $c_i$ to the next position as needed, discarding carries out of the last position because the equation is modulo $B^D$. Every internal carry reduces the digit sum by $B-1$ and every discarded carry reduces it by $B$. The initial sum is at most $M$, while the canonical residue has digit sum $D\ell=M$. Thus no carry is possible and $c_i=\ell$ for all $i$. This proves the uniform-label lower bound for every $M<DB$, allowing all large choices to vary. These levels already account for all $M$ slots. The small level is uniform on $D$ labels and can be recovered from the output plan. Every sampler must therefore cost at least as much as sampling that uniform label. Each leaf has probability at most $1/D$, hence depth at least $\lceil\log_2 D\rceil$. The exhibited $D$-slot assignment uses one plan per level, achieving the exact uniform-label optimum. Its mean lies below $\log_2 D+2$ by Knuth–Yao.

Every optimal law needs at least two mean bits. Otherwise some depth would have no unresolved prefix, giving a power-of-two slot count despite the odd divisor $D$. Select all small blocks with probability $T/N$ and none otherwise, again keeping the large blocks fixed. This binary law is optimal. The odd divisor makes the probability non-dyadic. Returning the corresponding digit of $T/N$ at the first one gives mean two. This law has denominator dividing $DB^D$. No law implementable in fewer than $DB$ slots can give mean two, since the uniform label on $D\ge3$ odd outcomes needs strictly more than two. For $D=3$, the three probabilities $1/3$ preclude a leaf at depth one, and some prefix is unfinished at every depth. For $D\ge5$ the depth lower bound suffices.

## A shorter two-level lottery

For an upper bound use only small levels $s_0$ and $s_{D-1}$, keeping the large choices fixed as above. Put probability

$$
p=\frac{T-s_0}{s_{D-1}-s_0}=\frac{S-D}{D(B^{D-1}-1)}
$$

on the higher level. This lies strictly between zero and one. Since $D\mid B$, the numerator is one modulo $D$ and the reduced denominator is a multiple of odd $D>1$. Hence this binary law costs exactly two mean bits. The numerator and denominator share the factor $B-1$. Combining both arguments gives

$$
DB\le D_{\mathrm{bits}}\le D\sum_{i=0}^{D-2}B^i.
$$

In particular $3B\le D_{\mathrm{bits}}\le3(B+1)$ at $D=3$, and the slot count is a multiple of three. The all-or-none law above is a separate witness. The uniform and two-level laws have identical small mean but distinct small-level distributions. A chain's component marginals are the tails of that distribution, so they genuinely differ.

The [digit check](check.py) independently enumerates 126 congruence
systems at nine parameter pairs. It allows counts above the radix and
checks the rational two-level witness and uniform bit costs. It does
not construct the graph.

## Verifying the posting game

The construction below uses an orientation of a tree of radius at most two. The blocks have total weight $d=8N$, count $h=D+3$, and $0<T<N$ is even. Write
$$
 y=4N-T,\quad P=2d+1,\quad R=7d+5h,\quad
 A=3(yP+d)-R,\quad G=3xP-R,\quad J=G-A=3(2TP-d).
$$

For each block of weight $a$ take $2a+1$ forward roots pointing to one hub with one outgoing leaf, and $2a+1$ reverse roots with private incoming stars. Give $a/2+1$ stars two leaves and the rest one leaf. Demand the complete product. Selection takes the forward side. Their respective cap costs are
$$
 f_k(a)=4a+2+3\min(k,2a+1),\qquad r_k(a)=7a+5.
$$
The hub, its edge and leaf give three shared events. An incoming star with $j$ leaves costs $2j+1$. For each consecutive pair of small blocks, a demand from a forward root of block $i$ to a reverse root of the next block forces selection of $i$ whenever its successor is selected, on the face of pure choices.

Force background forward work of $A$ at cap one and $G$ at every larger cap. Two separate pairs of roots point to hubs with suffix costs $J-1$ and $1$, using stars with $(J-2)/2$ and zero leaves. Here $J$ is even and positive. Together the pairs cost $J+8$ and $2J+8$ respectively. Add $A-J-8=3(4N-3T)P-d-5h-8>8$ private units using stars of cost three and five. Every integer at least eight is a nonnegative combination of three and five. Demand all these forward roots against one private reverse star with odd cost strictly above $G$.

Use disjoint components and a fresh center. Add an edge from every reverse star center to it, and from it to every forward hub or private forward star center. No added edge is inspected. There are no arrivals across roles and a pair is certified exactly when one side is exhausted. The graph and demand list have size $O(N^2)$. Degrees and root counts grow, and $N$ itself is exponential or larger in $D$. This is a mathematical family, with no large-graph execution claim.

Let $U=C_1$ and $E=C_r$. Both pure sides of each block tie at price $U+E$, and every extra purchase increases this price. The minimizing plans are exactly the allowed choices with forward background. For total selected weight $s$,
$$
 (U,E)=3(yP+d-s,\ xP+s).
$$
Both $s=0,d$ are possible, attaining the independent lower bounds $b_1=3yP$ and $b_r=3xP$. Thus the factor is at least $1+1/P$, with equality forcing every sampled plan onto this face and $\mathbb E s=x$.

For sufficiency fix the large choices and small mean as above. For $k\ge2$ put $z=k-1$ and $L_k=G+\sum_a\min(f_k(a),r_k(a))$, summing once per block. Every cover contains one whole side per product and the background guard costs more than $G$. Hence $b_k\ge L_k\ge3(xP-d)$. In units of three, reverse excess above the independent minimum is $(a-z)_+$, forward excess is $\min(a,(z-a)_+)$. The expected total excess in these units is at most

| Range | Upper bound | Reason |
| --- | --- | --- |
| $1\le z\le 3N$ | $3N-z+N$ | The small weights sum to $N$ |
| $3N\le z\le4N$ | $N$ | Neither large choice has excess |
| $4N\le z<8N$ | $z-4N+T$ | Every small block has saturated |

All bounds are at most $x-1$, strictly below $L_k/(3P)$ since $P>d$. This gives $\mathbb E C_k<(1+1/P)b_k$. From $z=8N$ onwards all caps equal $E$ since no address has more than $8N+1$ owners. This proves the required factor at every cap.

The [checks](verify.py) use the block formulas, verify the cap inequalities at integer endpoints of all affine pieces and enumerate possible level counts on small parameters. They do not construct these large trees.
