# The all-positive width-three tree approaches 9/8

Three sources, three targets, every pair true and every witness path unique. For either one-sided or meeting certificates the ratio of the best common concave guarantee to the best endpoint guarantee approaches **9/8**. The limit holds for every fixed BFS tie order. This construction gives a lower bound on the worst case. A matching universal upper bound requires a separate argument.

Let $U=C_1$, $V=C_2$, $E=C_3$, where $C_i$ charges each oriented posting cell $\min(i,m)$ for $m$ visiting roots. Write $u,v,e$ for their separate minima. A plan chooses a retained BFS prefix per role-root. Delivering a neighbor or an end marker costs one event. A direct nonempty arrival suffices, and the meeting rule also permits a common arrival within that same demand. Let $\lambda$ be the best lottery's worst expected ratio against $U,E$, and $\mu$ the corresponding optimum against $U,V,E$. The adversary fixes the price before the draw. The first game covers all nonnegative linear combinations of the two endpoint prices. The second covers all common nondecreasing concave charges vanishing at zero, since these charges are nonnegative sums of the three caps.

## Construction

For positive integer $t$ use the following edges, for $j=1,2,3$.

~~~text
s₁ ─┐
    ├→ xA → aA ─┐
s₂ ─┘            │
                 ├→ p → q → b → y → vⱼ → tⱼ
s₃ ──→ xB → aB ─┘
~~~

Attach $3t$ fresh dead leaves pointing **out** of $x_A$, $t$ fresh private leaves pointing **into** each $t_j$, and $t$ fresh shared leaves pointing **into** $y$. The resulting oriented tree has $17+7t$ vertices and $16+7t$ edges. All nine demands $s_i\to t_j$ have a unique eight-edge path. Every vertex and edge is visible to some rooted search.

## Exact counts for every tie order

A crossing delivers the edge $p\to q$ forward or $q\gets p$ in reverse. A direct plan visits every opposite endpoint, stopping immediately on the last one, for every root of the listed role.

| Three prefixes | U | V | E |
|---|---:|---:|---:|
| Forward through crossing | $6t+15$ | $12t+20$ | $12t+21$ |
| Forward direct F | $6t+29$ | $12t+48$ | $12t+63$ |
| Reverse through crossing | $8t+17$ | $10t+22$ | $12t+27$ |
| Reverse direct R | $8t+29$ | $10t+46$ | $12t+63$ |

Forward, the six seed events and four events at $x_B,a_B$ are private. The two roots entering $x_A$ share $6t+4$ cells through $a_A$, including the terminal probes at the dead leaves. All three roots share one crossing cell. The remaining 14 deliveries per root are common. Reverse, each root spends $2t+4$ private events on its own target, private leaves and $v_j$. All three share $2t+5$ cells through the crossing and then 12 more to finish direct arrivals.

On either side the leaves are strictly shallower than the tail of the crossing edge in that orientation. Every leaf list must therefore finish before the crossing. Before either crossing the two discovery sets lie in disjoint components of the tree with that edge deleted. They cannot meet or reach the goal. Thus **all** forward roots or **all** reverse roots have to cross. Otherwise an uncrossed root on each side leaves an undecided demand.

Consequently $u\ge6t+15$, $v\ge10t+22$, $e\ge12t+21$, and every plan pays $U+V\ge18t+35$. F gives $\lambda\le(12t+63)/(12t+21)$, and F and R give $u+v\le16t+75$. Hence

$$
1\le\lambda\to1,\qquad
\mu\ge\frac{18t+35}{16t+75}.
$$

For the converse on this family use F with probability $5/8$ and R otherwise. The resulting leading terms for $(U,V,E)$ are $(27/4,45/4,12)t$. Dividing by the lower bounds on $(u,v,e)$ gives limiting maximum $9/8$. Thus $\mu/\lambda\to9/8$ even with meetings.

## Exact one-sided solution

Call a root active if it has reached at least one demanded opposite endpoint. Either all forward or all reverse roots must be active. Suppose all forward are active and $j$ reverse roots are active. Each forward root has reached all inactive targets. Consecutive endpoint arrivals differ by at most two events, so reaching the rest costs at most $2j$ extra deliveries per forward root. Discarding the reverse prefixes saves at least $6j$ distinct cells, because each active reverse root has used all $2t+4$ private cells. The namespaces are disjoint. Hence F weakly improves every cap.

In the other direction each active forward root contributes two private seed cells. An active third root also contributes four more private cells. If either of the first two roots is active they jointly contribute another $6t+4\ge8$ distinct cells. Thus $j$ active forward roots pay at least $6j$ distinct cells. Again reverse endpoint arrivals differ by at most two events. The same replacement gives R. This proves the entire one-sided frontier for any order.

F minimizes both endpoints. Mixing the two plans to equalize the first and second cap ratios gives

$$
\lambda=1,\qquad \mu=1+\frac{2t(t+1)}{16t^2+81t+29}.
$$

## Exact meeting solution for one fixed order

Order dead leaves before spine neighbors and use increasing source and target indices, with $A$ before $B$. [check.py](check.py) specifies every ID. Its negative leaf labels can all be shifted together with the other IDs to obtain unsigned integers.

Under this order two plans generate the lower convex frontier. Use F as above or

$$X=(8t+27,10t+37,12t+47).$$

For X, all reverse roots proceed through the discovery of $x_A$, which is five common events beyond crossing. Each of the first two forward roots only discovers $x_A$. The third reaches $a_B$ in three deliveries. Each demand now has an interior meeting, at $x_A$ or $a_B$.

**Finite proof for all positive integers.** For each forward root retain zero and each first arrival useful to a demand. The possible arrivals are six shared path vertices, three $v_j$ and three targets. Rounding a forward length down to its last such milestone preserves every available witness. For each of the resulting $13^3$ choices take the minimum necessary reverse length per target, the maximum of the three per-demand needs. This dominates all longer reverse prefixes.

Each fixed choice gives an affine vector in $t$. Only complete blocks of equivalent dead leaves are inserted before the next path milestone. No witness can be at one of those leaves. The order of path arrivals and hence the winning reverse threshold at each target are unchanged. Within a list the cell responding with a neighbor or the end uniquely identifies its predecessor cell, so varying predecessor IDs does not change the multiplicity argument. Each extra copy in a leaf block has the same visiting roots.

The verifier enumerates all choices using oriented cell sets. It compares each vector's value at one and its increment from one to two as a six-coordinate tuple. Coordinatewise domination then holds for every $t\ge1$. Exactly three tuples survive, those of F, X and

$$M=(7t+28,13t+45,13t+58).$$

The fair mixture of F and X weakly improves M at every cap. This proves the two-plan reduction for lotteries, including small parameters. At $t=1$, X alone minimizes all caps.

Write $a=(2t-2)/(6t+29)$ for X's first-cap excess. F's delivery excess is $b=16/(12t+47)$ and its middle-cap excess is $c=(2t+11)/(10t+37)>b$. Choosing F with probability $a/(a+b)$ or $a/(a+c)$ respectively gives

$$
\lambda=1+\frac{ab}{a+b},\qquad
\mu=1+\frac{ac}{a+c}.
$$

These follow by balancing the two opposite excesses. The gap is strict for $t\ge2$.

| t | One-sided μ | Meeting λ | Meeting μ |
|---:|---:|---:|---:|
| 1 | 65/63 | 1 | 1 |
| 2 | 89/85 | 415/399 | 253/243 |
| 3 | 55/52 | 287/271 | 1135/1067 |

## Check

Run with Python 3.10 or later from this directory. [report.json](report.json) includes the six-coordinate tuples and eight sample sizes. Both increasing and decreasing orders are checked for the crossing counts. The exact meeting formula uses only the specified increasing order.

~~~sh
python3 -IBS -Werror check.py | cmp - report.json
~~~
