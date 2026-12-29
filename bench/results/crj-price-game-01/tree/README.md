# Three roots suffice for strict separation

A single rooted-prefix plan can minimize both distinct posting cells and cursor deliveries while being suboptimal when intermediate counts matter. This happens on an oriented tree with all nine source–target demands and two true answers, under either the one-sided or meeting proof rules.

Let $C_k$ charge each oriented cell $\min(k,m)$ for $m$ visiting roots, and $b_k=\min C_k$. For three roots per side, $C_1$ is distinct cells and $C_3$ is deliveries. The common nondecreasing concave charges vanishing at zero are nonnegative sums of these three caps. A ratio valid for every cap covers every such sum since a minimum of sums is at least the sum of minima. Prices are fixed before drawing a plan.

**Minimality.** At most two roots per orientation imply at most two positive multiplicities. The two endpoint objectives then cover every common concave charge. The construction is minimal for the larger role count and for the maximum multiplicity. No claim of minimal vertex or demand count follows.

## The tree

Use sources $s_1,s_2,s_3$, targets $t_1,t_2,t_3$ and all nine demands. Include just these directed edges.

~~~text
z → h     h → s₁     h → s₃     h → p
s₁ → t₁   s₃ → t₃    p → t₂
s₁ → a    s₂ → a     a → b      b → c
~~~

Every edge is visible to a complete search. The only true pairs are $(s_1,t_1)$ and $(s_3,t_3)$. Each has a unique path. An optional second instance subdivides $s_1\to t_1$ once, using a new vertex ordered before $a$. Its first forward and reverse events meet at the new vertex before either reaches the other endpoint. Put $d=0$ on the original tree and $d=1$ after subdivision, and write $k=2d$.

Each search charges a neighbor or list end, including an empty end. Distinct roots may purchase the same cell, with separate namespaces for forward and reverse. The forward exhaustion lengths are $9+k,7,3$. The first two roots share five cells on the chain starting at $a$. In reverse the lengths are $7+k,7,7$, and all three share three cells on the chain from $h$ toward $z$. Exhausting every root on one side therefore costs

| Plan | $C_1$ | $C_2$ | $C_3$ |
|---|---:|---:|---:|
| F | $14+k$ | $19+k$ | $19+k$ |
| R | $15+k$ | $18+k$ | $21+k$ |

An unexhausted forward root and an unexhausted reverse root can coexist only at a true pair. Otherwise their demand lacks any proof. Since the true pairs form a matching, missing an exhaustion on both sides requires all other four roots to exhaust. Omitting the first true pair forces at least $(21,24,24)$ from these four. Omitting the third forces at least $(22+2k,30+2k,30+2k)$. Both are dominated by F for $k\in\{0,2\}$. Thus the two displayed plans determine the complete frontier, even if additional positive meetings are allowed. Endpoints are distinct, so the reasoning applies to both positive and reflexive closures.

F alone attains both endpoint minima. The common-price game is stricter. Every plan has $2C_2+C_3\ge57+3k$. A lottery with factor $v$ for all caps must have $v(2b_2+b_3)\ge57+3k$. Draw F with probability $2b_2/(2b_2+b_3)$ and R otherwise. The cap-two and cap-three ratios equal $(57+3k)/(55+3k)$ and the first ratio is smaller. This proves the exact factors **57/55** and **63/61**, respectively.

**A caution about interpolation.** Lower chords are safe on the upper-bound side when testing a proposed lottery. A positive dual weight needs an exact optimum or an upper bound on that optimum in the denominator of a lower bound. At $k=0$, replacing $b_2=18$ by the chord $(14+19)/2$ there would incorrectly claim $57/52$.

## All-negative control and reproduction

Alternatively make the first two sources point to a shared two-edge chain. Give the third its own two-edge chain. In a disjoint component let every reverse target follow a private two-edge path to a common vertex, then a shared one-edge path. All demands are negative. One entire side must exhaust, with the same two cost vectors as the original tree.

[check.py](check.py) enumerates every integer prefix vector before pruning, under both proof families and after transposing both the graph and demand. It confirms that the two plans above attain the frontier, all other plans are dominated, and the displayed weights and lotteries agree. The subdivided tree admits 1,136 vectors with meetings and 1,130 without in each orientation. [report.json](report.json) stores counts for one orientation and the program checks equality after transposition.

~~~sh
python3 -IBS -Werror check.py | cmp - report.json
~~~
