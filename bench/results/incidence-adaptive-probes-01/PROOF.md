# A singleton can select the only useful column

## Statement

A hidden binary matrix $A$ has known **labeled** row and column sums $r,c$. Determine

$$F(A)=\sum_{i,j}r_i A_{ij}c_j.$$

A probe gives the complete neighbor list of one row or column. Normally it costs that list's degree. Deductions from the margins and observed lists are free. A policy must be exact for every filling, including when we minimize its mean cost. All worst-case optima below are for deterministic policies. Planning, acquiring the margins and producing the answer are outside these fees.

A **fixed set** buys all chosen lists. An **order with stopping** can terminate once the score is forced but must buy the whole prefix it visits. An **order with skips** can also pass over a list whose complete reply is already implied. An **adaptive policy** can choose each next list from the transcript. Repeating a list gives no information.

Two alternative prices are useful. **Union** charges each observed positive cell once across the lists purchased. **Dynamic** subtracts from each degree every positive cell implied just before the reply, even if never observed. This fee is identical for all possible replies at that step. It is at most the union increment. Both models still require whole replies. A determined list costs zero dynamically.

For each integer $t\ge3$ there are margins with these exact worst costs.

| Policy | Whole | Union | Dynamic |
|---|---:|---:|---:|
| Fixed set, no stopping | $2t^2$ | $2t^2$ | $2t$ |
| Order with stopping | $2t^2$ | $2t^2$ | $2t$ |
| Order with skips | $2t+1$ | $2t$ | $2t$ |
| Adaptive rows only | $2t^2+t+1$ | $2t^2+t+1$ | $(t+1)^2$ |
| Adaptive columns only | $2t^2$ | $2t^2$ | $2t^2$ |
| Adaptive either way | $2t+1$ | $2t$ | $2t$ |

For a fixed set at dynamic prices, fix its order too and pay on every step. All costs include the singleton probe whenever it is purchased. The gap at whole prices already closes if a fixed order can skip complete implied replies. This limits what the example says about adaptivity.

## Three answers

Use these margins. Call $P,Q$ the upper rows.

| Rows | Count | Degree | Columns | Count | Degree |
|---|---:|---:|---|---:|---:|
| $P$ | $t$ | $2t+2$ | $H$ | $t$ | $2t$ |
| $Q$ | $t$ | $2t+1$ | $L$ | $2t+1$ | $t+1$ |
| $z$ | $1$ | $1$ | | | |

Each high column in $H$ omits exactly one row. If $z$ names a low column in $L$, every high column consists of the uppers. Call this case **low**. In the **high** case $z$ names $j\in H$, and only $j$ omits an upper, called the hole $x$. The other high columns still consist of the uppers.

Use $t+1$ as the baseline column weight. Each high incidence adds $(t-1)$ times its row degree. Hence

$$B=(t+1)\sum_i r_i^2 + (t-1)t\sum_{i\in P\cup Q} r_i.$$

The score is $B$ in the low case and $B-(t-1)(r_x-1)$ otherwise. The two hole classes give different scores. Read $z$, then only the named high column if there is one. This costs $1$ or $2t+1$ at whole prices. At union or dynamic prices the second purchase costs at most $2t-1$ because it contains $z$. The fixed order $z$ then all $H$ achieves the same bounds with skips, or even without skips at dynamic prices.

## A six-cell witness

We will repeatedly fill a rectangle with given row demands and equal column demands. Assign each row a consecutive run in a common cyclic order of the columns, resuming after the previous run. Runs no longer than the column count have no duplicate positions. If the total makes an integer number of rounds, each column receives the desired number of incidences.

Choose arbitrary $p\in P,q\in Q,j\in H,\ell\in L$. In a low filling place $z$ at $\ell$, give $\ell$ any $t$ upper neighbors avoiding $p,q$, and give every upper all of $H$. Before assigning $\ell$ the uppers' low demands are $s_i=t+2$ on $P$ and $t+1$ on $Q$. Afterward the residual demands total $2t(t+1)$, each at most $t+2\le2t$. Fill the other $2t$ low columns cyclically.

For either $i=p$ or $q$, switch the incidences $(z,\ell),(i,j)$ to $(z,j),(i,\ell)$. All margins survive. On the columns $j,\ell$ the rows $p,q,z$ realize the following triples of two-bit replies.

| Case | $p$ | $q$ | $z$ |
|---|---|---|---|
| Low | 10 | 10 | 01 |
| Hole at $p$ | 01 | 10 | 10 |
| Hole at $q$ | 10 | 01 | 10 |

Outside the six cells the three fillings coincide. Varying the labels shows every cell takes both values. Removing initially forced entries cannot help. All rows and columns belong to one free piece in the [fixed-plan decomposition](../incidence-price-source-01/margin1261/PROOF.md). A proper tight row cut would force each column to attain its maximum possible sum on those rows, fixing cells.

The two high fillings agree even at $z$. A fixed set missing some list of each of $P,Q,H,L$ therefore fails. It must buy an entire class. Lists within a class are disjoint, so even union pricing costs at least $2t^2$, attained by $H$. The longest prefix reached by a fixed order with stopping is itself sufficient on all inputs. Otherwise two indistinguishable inputs would make the same stopping decisions with different answers. On the input reaching that prefix an entire class is purchased.

## Two completion facts

Both facts hold for arbitrary earlier responses satisfying the stated conditions. They control what is still unknown when a policy pays only for undetermined positives.

**After upper rows.** Suppose $z$ points to $j\in H$, the only informative probes so far besides $z$ were $k$ upper nonholes, and both upper classes remain. Write $m=2t-k$ and $n=2t+1$. Let $b_\ell$ be the remaining demand of each low column. If $0<b_\ell<m$ for all $\ell$, every remaining upper can be the hole, and every cell of the remaining low rectangle can vary.

First choose any remaining $Q$ as the hole. Its demand rises by one, so the residual low row demands $a_i$ are $t+1$ or $t+2$. With $\bar a$ their mean, the matrix

$$X_{i\ell}=b_\ell/m+(a_i-\bar a)/n$$

has the desired margins and lies strictly inside the unit cube since $n>m$ and $|a_i-\bar a|<1$. It is a mixture of binary fillings. Indeed, any vertex incident to a fractional cell has at least two fractional cells by integrality of the margins. Follow fractional edges to an even cycle. Alternately increase and decrease on that cycle up to the first boundary in each direction. The original is a convex combination of the two endpoints, each with fewer fractional cells. Induct. Thus each cell can separately take either value.

To move the hole from this $Q$ to any remaining $P$, transfer one low incidence from the former to the latter and reverse their memberships of $j$. Both low degrees start at $t+2$. A neighbor present only at the $Q$ can be transferred directly. If the two neighborhoods coincide, pick a low column outside them. It has an incident row $u$ because its residual demand is positive. Since $u$ has degree at most $t+2$, it misses some column inside the common set. Transfer the outside incidence from $u$ to the $P$ and the inside incidence from the $Q$ to $u$.

**After columns.** Suppose earlier high columns contained exactly the uppers and earlier low columns missed $z$. Let $U$ low columns and at least one high column remain. Write $d_i$ for $s_i$ minus the low incidences already seen at upper $i$. If $0<d_i<U$ for all uppers, we may give one extra low incidence to $z$ for the low case, or to any chosen upper hole in the high case, placing $z$ at any remaining high column. The revised demands fit and total $U(t+1)$, so cyclic filling works. Permuting the remaining columns in the low case makes each remaining low cell variable. If $z$ is known to be high, the high construction still works. When the revised upper demands are strictly below $U$, permutation makes each remaining low cell on an upper row variable in that case too.

## One direction

**Rows.** Answer $z$ with a high label $j$. Give each new upper all high columns and the next $s_i$ low positions cyclically. Before the $t$-th upper probe, $k\le t-1$ upper replies have left both classes available. Every residual low column demand is at least $t+1-k$. For $k\le t-2$ it is at most $t+1<2t-k$. At $k=t-1$ every low column has been visited because $(t-1)(t+1)\ge2t+1$. Now its residual demand is at most $t<2t-k$. The first completion fact leaves both answers possible, even conditioning on $z$ for free.

The first $t$ uppers cost at least $t(2t+1)$ at whole or union prices. Equality in the total cost would require exactly the $Q$ rows and no $z$. Continuing the cycle, the extra low slot can go to a $P$ hole or to $z$ itself. The answers differ. Thus at least one more unit is necessary. Reading $z$ and all $Q$ suffices.

At dynamic prices each of those $t$ uppers costs at least $t+2$. Its low cells and membership in $j$ are undetermined. If $z$ is acquired before the $t$-th upper it costs one since any high label works. Otherwise the first upper alone costs at least $2t+1$ because no cells are initially forced. This proves the lower bound $1+t(t+2)$. Reading $z$ first and only in a high case reading $Q$ attains it. Then $t-1$ high incidences are forced in every upper.

**Columns.** Respond to each new high column with all uppers. Give successive low columns runs of $t+1$ upper rows cyclically, with $P$ before $Q$. Through $k=2t-2$ low replies the second completion fact applies whenever a high column remains. At that endpoint there have been $2t^2-2$ assignments, $t$ per upper except the last two $Q$ with $t-1$. Residual demands are one or two and $U=3$. Undoing a reply increases $U$ by one and each demand by at most one.

Thus before termination either all high columns or at least $2t-1$ low columns are needed. Each still costs its full length when purchased up to that threshold. Every unseen low cell can vary and each unseen high column may omit any row. Since $(2t-1)(t+1)>2t^2$, reading all $H$ is optimal for every price rule.

## Both directions and certificates

A certificate for a filling is a set of its replies forcing the answer on all compatible fillings. It need not specify how to find those lists. At whole prices the low case has minimum certificate cost one. In a high case $j$ alone reveals $z,x$ and costs $2t$. A cheaper certificate could contain only $z$ and at most one low list. For **any** such low reply from a high filling, $U=2t$ and $t\le d_i\le t+2<U$. The second completion fact permits both hole classes even with $z$ known. So every high certificate costs at least $2t$.

An adaptive whole-price budget of $2t$ could choose one high list alone, or one low list and possibly $z$. In the first branch place the marker on a different high label. In the second branch choose a high case. Neither suffices. The two-probe policy attains $2t+1$, within a factor $1+1/(2t)$ of the cheapest certificate on every filling.

For dynamic prices consider a budget below $2t$. The opener can only be $z$ or a low column. Answer consistently with a high case, revealing $z$ for free if a low column opens. Once $z$ is known and no other information has been bought, $j$ costs $2t-1$, a low column $t+1$ and an upper at least $t+2$ by the first completion fact. Other high lists are implied.

* If the first informative choice besides $z$ is an upper, return a nonhole. The first fact still applies with $k=1$ since $b_\ell$ is $t$ or $t+1$, strictly below $2t-1$.
* If that choice is a low column, the second fact applies as in the certificate argument. A $Q$ hole keeps every revised upper demand at most $t+2<2t$. Every cell on an upper row in the remaining low columns can vary.

In either branch both hole classes remain possible. Any further informative purchase costs at least $t$. Each upper and low column has at least $t$ unresolved low positives, and $j$ has at least $2t-2$ unresolved positives. This exceeds the budget left. Buying $z$ then $j$ when needed achieves $2t$ at dynamic and union prices, proving both optima.

## Uniform labeled fillings

Give every labeled binary filling of these margins equal probability. Let $h$ be the probability of a high case. Each low filling has $t^2$ forward switches, one for each choice of a high column and an upper nonneighbor of the singleton's low column. Each high filling has $t+2$ or $t+3$ reverse switches, one per low neighbor of its hole. Counting the same switches gives

$$\frac{t^2}{t^2+t+3}\le h\le\frac{t^2}{t^2+t+2}.$$

**Optimal expectations.** At whole prices the two-probe policy costs exactly $1+2th$ in expectation, strictly below $2t$ by the upper bound on $h$. A high or upper opener already costs at least $2t$. A low opener pays $t+1$ on every filling and at least another $t+1$ on high fillings, since even adding $z$ leaves both holes possible. After $z$ names $j$, spending less than $2t$ would allow at most one low list. This proves optimality.

At dynamic prices the optimum is $1+(2t-1)h$. A low opener pays at least $t+1+th$ in expectation by the two branches above. A high or upper opener costs at least $2t$. After $z$ names $j$, trying a low list needs at least $t+1+t$. Trying an upper costs at least $t+2$ and misses with probability at least $1-1/t$ by exchangeability within its class. A miss requires at least $t$ more, giving conditional expectation at least $2t+1$. Thus buying $j$ is optimal. The same expectation follows for union prices by the matching policy. An order with skips attains these expectations. At dynamic prices even the fixed sequence $z$ followed by all of $H$ does so, as each implied posting costs zero.

**Fixed orders with terminal stopping at whole prices.** In any high filling, find an opposite-class upper $y$ and a low column $\ell$ incident to $x$ but absent at $y$. If $x$ is in $P$, its low degree exceeds any $Q$'s. If $x$ is in $Q$, it has the same low degree $t+2$ as each $P$. They cannot all have identical neighborhoods. Those $t+1$ rows would saturate $t+2$ columns, leaving only $t-1$ columns for each remaining $Q$ needing $t+1$. Switching $x,y$ on $j,\ell$ changes the answer while preserving $z$.

Given a uniform high filling choose uniformly from its possible pairs $(y,\ell)$. The four marked lists $x,y,j,\ell$ contain one uniform label per class by relabeling symmetry. Independence is unnecessary. A predetermined order's first $k$ non-singleton lists hit a mark with probability at most $k/t$. Until a hit, the two answers are indistinguishable. Summing $1-k/t$ for $0\le k<t$ gives at least $(t+1)/2$ non-singleton purchases in conditional expectation. The unconditional expected fee is at least $h(t+1)^2/2$. The argument also covers an independently randomized choice of order. At union prices at least half of this lower bound survives, since each observed incidence belongs to at most two purchased lists. With a fixed set and no stopping the exact minimum expectation at whole or union prices is $2t^2$ by the entire-class argument.

**One direction under all three prices.** Condition on high. A row policy cannot finish after $k\le t-2$ nonhole upper probes. Regardless of their low replies, $t+1-k\le b_\ell\le t+1<2t-k$. A column policy cannot finish after $k\le t-2$ columns without buying $j$. Now $t+1-k\le d_i\le t+2<U$. The completion facts apply. In particular the column policy must remain correct on low fillings too.

Untouched labels within each relevant class stay exchangeable given a surviving transcript. The conditional chance of probing $x$ or $j$, respectively, on the next non-singleton purchase is at most $1/(t-k)$. Thus survival through $k$ purchases has probability at least $(t-k)/t$. Summing through $k=t-2$ gives at least $(t+1)/2-1/t$ purchases in conditional expectation. Even dynamically they cost at least $t+2$ each for rows and $t+1$ for columns through this horizon. Multiply by $h$ for unconditional lower bounds.

## A sufficient rule for other messages

For arbitrary integral endpoint weights $a,b$ the target becomes $\sum_{i,j}a_i A_{ij} b_j$. Fix a baseline $b_0$ and choose $d$ marker rows $Z$ from $m$ rows. Among the columns with $b_j\ne b_0$, put those of degree at least $m-d$ in $H$ and the rest in $E$.

Read $Z$ and record the touched members $T$ of $H$. Read $E$ and $T$. Every column in $H$ avoiding $Z$ must consist of exactly the complement of $Z$, so its neighbor weight is known. Compute

$$b_0\sum_i a_i r_i + \sum_{j\in E\cup H}(b_j-b_0)\sum_{i\in N(j)} a_i.$$

For additive nonnegative list prices, charge the markers, all $E$ and the largest $\min(\sum_{i\in Z}r_i,|H|)$ prices in $H$. This bounds the worst cost since each touched column needs at least one marker incidence. The transpose works as well. Compare this bound to a [fixed plan](../incidence-price-source-01/README.md) before probing. This is only a sufficient rule. The example uses $Z=\{z\}$ and $b_0=t+1$.
