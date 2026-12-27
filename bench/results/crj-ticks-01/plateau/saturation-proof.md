# Stopping private service at a known price cutoff

An immutable posting can have many buyers even after the price stops increasing. A clock can retire its private charges permanently while retaining enough state to serve later cursors. **A retired charge can coincide with the first read of the posting.** The graph controls below show why the answer cache needs a separate paid flag.

## Claim and scope

Fix an integer cutoff $m\ge2$ and a resolution $Q\ge64$. All oriented positions use the same unknown nondecreasing, discretely concave price with $g(0)=0$, $g(1)=1$ and $g(k)=g(m)$ for $k\ge m$. Write $r=\sqrt m$, $R=1+r$, $d=1-1/r$ and $\epsilon=1/Q$.

A position identifies the orientation, expanded vertex and preceding neighbor, including a distinct start marker, in one immutable ordered graph for one predicate. Each FIFO cursor buys its own occurrences in order. Count every neighbor and list end, including repeated and zero-tick deliveries. Let $k$ and $b$ denote the online and comparator counts at a position.

For every completed batch with retained state,

$$
 \sum g(k)\ \le\ (R+\epsilon)\sum g(b).
$$

Both algorithms must use the same monotone witnesses. A direct arrival or exhaustion suffices. A meeting of two positive walks may also suffice. A feasible comparator chooses prefixes of the same cursors. While a selected pair remains unresolved, every comparator contains at least one selected next occurrence. Otherwise both comparator prefixes would already be present and the pair would be resolved. This coverage condition is required on every positive interval.

The price cutoff permits arbitrarily many copies in the model. If the only known bound is the maximum number of occurrences, use that bound for $m$ and extend the price constantly beyond it. A smaller assumed cutoff needs independent justification. With one root per role, unit ties give factor two. The comparison concerns logical posting charges. It excludes memory, elapsed time, attempts abandoned on error and comparators with additional proof rules.

## Rule

1. Each position starts with a reserve of $Q$ ticks. Advance the two selected heads equally, charging the reserve first. Keep each true contribution $e_i$. After depletion the adjusted mass is $u_i=Q-e_i$. If any $e_i>Q-7$, give that unique contributor mass zero and all others mass $Q$. New copies have $e_i=0$.
2. Each copy has its own private target $\lceil u_i/r\rceil$. Let $p_i$ be its private payment and $P=\sum p_i$, including parked and abandoned copies. Activate the position once at $A=\lceil rQ\rceil-Q$.
3. A positive overlap of two reserves ends when one drains. Its first endpoint to activate claims the duration. Break simultaneous activations in forward then reverse order, before either delivery. Let $F$ be that position's claimed total, zero before activation. Each interval has at most one owner and $0\le F\le Q$.
4. Permanently stop private payments at
$$
 T(F)=\left\lceil\frac{(m-1)Q+F}{r}\right\rceil-F .
$$
A selected head delivers on personal completion or saturation of its position. Advance to the first drain, activation, personal completion or saturation. Continue the same pair until at least one delivers, then settle every winning head before checking proofs. Park the remaining heads without refunds.

A reserve overlap can be stored as an edge from the drained endpoint to its counterpart. On a tie choose the forward endpoint as child. Each position has at most one outgoing edge. Drain times increase toward the parent except on a tie, whose parent has no outgoing edge. At activation take the incoming sum and, if the parent is inactive, the outgoing duration, subtracting that duration from the parent. This implements first ownership without traversing a history.

$T$ is nonincreasing in integer $F$, with $T(Q)=A$ and $0\le T(F)-A\le Q-F$. Activation can saturate even for $F<Q$ after rounding. Each nonfinal step drains a reserve or activates a position, giving at most five steps per bid. For $m\ge3$, $\lceil Q/r\rceil<A$, so the same side cannot both drain and activate before the bid finishes. Three steps then suffice.

## Proof

For any subset $D$ of copies, the adjusted complementary shares sum to at most $Q$, so $\sum_{i\in D}u_i\ge(|D|-1)Q$. Put $K=\min(k,m)$ and $f=F/Q$. Before saturation each delivered copy met its target. At saturation the cap supplies the lower bound even if more copies arrive. Hence

$$
 (K-1)/r-df \le P/Q \le (m-1)/r-df+\epsilon,\qquad
 p_i\le (1+1/r)(Q-e_i)/2 .
$$

For the individual bound, an ordinary complementary mass is at least seven, and $7(1-1/\sqrt2)/2>1$ covers rounding. Under clipping the heavy contributor pays zero privately. The other copies satisfy $Q-e_i\ge Q-6$ and $Q/r+1\le (1+1/r)(Q-6)/2$. Every occurrence therefore receives at most one unit of service. Total normalized service $S$ at the position satisfies $S\le1+(m-1)/r+\epsilon\le m$. The position saturates by delivery $m$, since otherwise $P\ge\lceil(m-1)Q/r\rceil$ would already reach the cap.

For each positive interval, an occurrence outside the comparator earns its own rate and an inside occurrence pays its opponent's rate. The two credits sum to at most zero by coverage. Let $Z$ be the resulting net credit at a position. For $g_j(k)=\min(k,j)$ we prove $g_j(k)\le(R+\epsilon)g_j(b)+Z$.

**Distinct positions, $j=1$.** Use rate $1/r$ except on reserves of never-activated positions, which receive rate one. If $b=0$ and a delivery occurs, an inactive position earns its full reserve and an active one earns at least $(1+A/Q)/r\ge1$. If $b>0$, ignore earnings. An inactive position incurs at most $r$ liability because $P<A$. An active position claimed every reserve interval opposite a never-activated reserve. Its reserve liability is at most $1/r+df$ and its private liability at most $(m-1)/r-df+\epsilon$. The sum is at most $r+\epsilon$.

**Terminal price, $j=m$.** Give rate $r$ to private work and to reserve intervals claimed by their own position. Other reserves receive rate one. If $b\ge m$, liability is at most $rS\le rm$. If $k=0$, each comparator occurrence incurs at most $r$ liability. Otherwise the reserve drained. Let $x$ be the comparator copies' total true reserve share in units of $Q$. Each own claim earns the extra rate on outside work or faces an opposite reserve of rate one on inside work. Reserve credit is therefore at least $1-(1+r)x+(r-1)f$. Private comparator payments total at most $(1+1/r)(b-x)/2$. Combining these inequalities gives

$$
 Z\ge1-(1+r)x+(r-1)f+r[(K-1)/r-df-(1+1/r)(b-x)]=K-Rb .
$$

The terminal price needs no extra rounding tick.

**Intermediate prices, $2\le j<m$.** For $j>r+1$ use the terminal rates when $b<j$. For $b\ge j$, liability is at most $rS\le(r+\epsilon)j$. For $j\le r+1$ take the constant rate $p=jr/(r+j-1)$. Then $pS\ge g_j(k)$. Inactive positions with deliveries satisfy $S\ge1+(k-1)/r$, with the required ratio highest at $k=j$. Active ones satisfy $S\ge r\ge1+(j-1)/r$, including the sole interior case $j=2$ at $m=3$. If $b<j$, $Z\ge pS-2pb$ and $2p\le R$. Otherwise $pS\le p(r+j-1+\epsilon)\le(r+\epsilon)j$ bounds liability.

Write $\Delta_j=g(j)-g(j-1)$ and $\Delta_{m+1}=0$. Then $g(k)=\sum_{j=1}^m(\Delta_j-\Delta_{j+1})g_j(k)$ with nonnegative coefficients. Sum each certificate over positions and combine them using the same comparator.

## First-read and size invariants

A bid generating the first saturation spends positive private ticks and delivers immediately. If the position was unread, the winning copy must still fetch the neighbor or end. After all deliveries in a successful bid have been consumed, every saturated key has a paid reply. During settlement that implication can fail. An untouched copy with $e_i=p_i=0$ can only deliver on an already saturated, previously paid key. A zero-tick bid can also serve an unread heavy contributor that paid reserve ticks earlier.

Let $h$ count all exposed copies at the first delivery and $C=\lceil Q/r\rceil$. If this delivery saturates the position, at least two copies contributed to the reserve. A sole contributor would have delivered at depletion. Only the current winner may have paid $C$ privately, as every other unfinished copy paid at most $C-1$. Thus

$$
 A\le T(F)\le h(C-1)+1 .
$$

If $C=1$, first delivery at saturation is impossible because $A>1$. At $m=2^{32}-1$, $Q=65,536$, we have $C=2$, $\lceil rQ\rceil=2^{32}$, $A=4,294,901,760$ and $T(0)=2^{32}-1$. In a clipped split the heavy contributor pays zero privately, forcing $h\ge A$. Without clipping at least two contributors have individual target at most one, since $Q-1<r$. This forces $h\ge A+1$. These are necessary conditions, without an attainability claim.

For the compact representation $64\le Q\le65,536$ and $2\le m\le2^{32}-1$. Monotonicity in $m,Q$ bounds both $A$ and $T(0)$ by the endpoint values above. Subtract $Q$ before narrowing the activation balance. $C\le46,341$, so a tagged 32-bit word can hold a reserve contribution, remaining private debt or completion sentinel. The mathematical absence of a copy cap does not remove finite bank, counter and allocation limits.
