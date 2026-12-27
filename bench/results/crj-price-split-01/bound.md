# When adjacent postings have different reuse prices

Consider a competitive reachability join (CRJ) on a finite graph. Sources traverse forward and targets traverse backward. A demand is settled by a direct discovery, exhaustion, or a permitted meeting of the two revealed prefixes. The comparator sees the graph and chooses the minimum-cost feasible set of prefixes using the same ordering and proof rule. We first consider deterministic schedules. A delivery consumes a reply for a specific cursor. A cache hit can serve many later lookups, but its content does not become another cursor's reachability proof until delivered to that cursor. An algorithm may know the entire demand set at the start. No other oracle discloses unexplored suffixes. No price feedback is available.

There is one cursor per root and orientation, with a fixed FIFO tape.
The next key names the orientation, expanded vertex and previous neighbor
(or the start of the list). A cursor requests each of its keys at most
once. A reply is a neighbor or an explicit end. Committing a tied step
delivers both replies before a proof check. The input discloses the
demands, stable identifiers, price model and replies so far. It supplies
no side information about unrevealed suffixes, including list degrees.
Proving disconnection requires exhausting at least one incident cursor.
The two active heads of an unresolved pair have distinct keys.

## Hidden prices with a public upper bound on each marginal

Let a key v have a known, nondecreasing, discrete concave upper curve h_v, with h_v(0)=0, h_v(1)=a_v>0. Use a finite number of possible roots, counting parked, abandoned and future cursors. The realized price g_v is hidden, starts at zero, charges a_v for the first copy, and satisfies

    0 ≤ g_v(t) − g_v(t−1) ≤ h_v(t) − h_v(t−1)   for every t.

A common price is not assumed. Even concavity of each g_v is unnecessary for the upper bound. Let k_v count the cursors that obtain v. Write G(k)=∑_v g_v(k_v) and H(k)=∑_v h_v(k_v). For any feasible prefix vector with multiplicities b the following bound holds simultaneously.

    G(k) ≤ G(b) + H(b).

Consequently if h_v(t) ≤ B a_v for all v and t, there is a deterministic (1+B)-competitive online rule. For the family with one common envelope h and independent hidden choices of h or the first-touch price a·[t>0], this factor is sharp when B=h(m)/a at a finite m and there can be at least 2m−1 cursors in each role. Just one unknown bit can suffice for the lower bound. It chooses which orientation has the high curve throughout.

## Charging a key

At each key, let δ_j = h_v(j) − h_v(j−1). Set δ_(n+1)=0 at the maximum possible multiplicity n and λ_j=δ_j−δ_(j+1). Then h_v(t)=∑_j λ_j min(t,j). Ignore zero weights. Give each atom j a global budget jλ_j and quota λ_j per occurrence. At a head, exhaust the first atom still having both local and global credit, advancing through the atoms in a fixed order. A head is ready once every atom is either exhausted globally or paid in full by this head. A global boundary can be reached by several parked partial payments. Keep every payment. A zero-cost head must still request the reply.

Choose any unresolved pair. If either head is ready, deliver all ready selected heads as one tie, then recheck proofs. Otherwise advance both heads' payments by the same amount, stopping at the next local or global boundary. Switching pairs may park either head. A free continuation advances a cursor, and every positive step hits a boundary. Progress follows on a finite graph. An implementation can retain one atom index and one amount per live head. All earlier atoms are finished locally or globally. Global remaining budgets need one scalar per key and nonzero atom. With one atom at m this is an equal race on occurrences with a single total service limit m a_v. With two atoms at 1 and m it supports the whole upper curve a_v + c_v min(t−1,m−1) for t>0 and 0≤c_v≤a_v.

## Why the charges suffice

Fix any feasible comparator with b_v occurrences at key v. Identify an occurrence by both key and cursor. Split service at v into I_v on comparator occurrences and O_v elsewhere, counting partial service even when a head is abandoned. At any positive step, the comparator must contain at least one selected occurrence. Otherwise its two prefixes are both contained in the unresolved pair's current prefixes, contradicting monotonicity. Thus ∑ O_v ≤ ∑ I_v because the two charges are equal.

Each atom j received at least λ_j min(k_v,j). Indeed it either exhausted its global budget or every delivered occurrence paid its quota. Inside payments on this atom cost at most λ_j min(b_v,j) by the two limits. Summing gives

    I_v + O_v ≥ h_v(k_v),     I_v ≤ h_v(b_v).

When k_v ≤ b_v monotonicity gives g_v(k_v) ≤ g_v(b_v). When k_v > b_v marginal domination gives

    g_v(k_v) − g_v(b_v) ≤ h_v(k_v) − h_v(b_v) ≤ O_v.

Sum over keys to get G(k) ≤ G(b) + ∑ O_v ≤ G(b) + H(b). If h_v=g_v this recovers the familiar factor two. In general H(b) ≤ B G(b) because every nonempty comparator purchase costs at least a_v. The estimate for a particular comparator can be stronger than the uniform ratio. A pointwise bound on g_v alone is insufficient for the subtraction step. For example h(t)=min(t,2) dominates g with g(1)=1, g(2)=1.5 and g(3)=2, yet the third marginal is larger under g.

## Why one hidden bit is enough

Normalize the common upper curve to h(1)=1 and take h(m)=B. Announce N=2m−1 vertex-disjoint demand pairs. Put each source one edge from the start of a common directed chain. Each source traversal uses two private replies and X common replies, with X odd. In a separate component reverse all arcs of the same construction from the target side. There is no path between paired endpoints. Each root is used by just one request. A disconnection must be established by exhausting one of the request's own prefixes.

Run any deterministic, price-blind rule on the equal-length instance. Count all committed tie deliveries. At least m roots exhaust the same role. Assign h to that entire role and the unit first-touch price to its opposite. The high role costs at least BX on the common part. Let y≤X be the largest revealed rank on the opposite common part, zero if none. The opposite role costs at least y.

If y<X, shorten only the low common chain to y+1+(y mod 2) replies. After an odd rank on a nonterminal vertex, retain the list end and then the terminal end. After an even rank, retain just the terminal end. These changes preserve every served reply, including cached replies and committed ties, and all exposed next keys. No purchased prefix on that chain changes. When y=X, keep the graph as it is. Replay on this fixed graph and this fixed hidden bit is identical, since the policy gets neither a price signal nor an unrevealed degree. The comparison buys every low traversal. It pays at most y+2+2N, including entrances. The algorithm also paid at least 2N in private entrance replies, since each pair required exhaustion. Thus, for BX≥2,

    G(k) / OPT ≥ (BX + y + 2N)/(y+2+2N) ≥ 1 + (BX−2)/(X+2+2N).

Taking X to infinity proves sharpness. The proof uses independent prices only between roles, even if all keys within a role are priced identically. A randomized rule against an oblivious adversary needs a different argument.

## Consequences and boundaries

1. With a common unknown concave price flat from m, the [saturated clock](../crj-ticks-01/plateau/saturation-proof.md) approaches 1+√m as its arithmetic resolution increases. Allowing the two orientations to price copies differently raises the deterministic minimax factor to 1+m under the same plateau. Both extreme prices in the lower bound are concave. The equal race above uses h(t)=min(t,m). This sharp separation concerns uncertainty about the *shape* of unit-normalized charges.
2. If only N pairs are available, the same construction forces at least 1+h(⌈N/2⌉) for unit singletons. The upper bound truncates h at the largest possible number of roots. The matching used above has 2m−1 possible visitors per shared key. A complete demand product gives a tighter population bound, as shown below.
3. The arithmetic concerns logical work in the retained-prefix model. A changing cache, cross-root transfer of negative answers, hidden first-touch costs or an API revealing a list's degree before traversal change the problem.

## A hard limit on visitors

Give each role exactly m roots and announce all m² pairs. Keep the two
disconnected components from the matching example. If any forward root
has an unfinished prefix, every reverse root must exhaust to certify its
incident demand. Thus a feasible plan exhausts all m roots of one role.
The argument is unchanged if positive meeting certificates are allowed,
since every demand has answer false.

In the deterministic online proof, assign the high price to a fully
exhausted role. The opposite path can again be shortened from X to the
least odd length strictly above y when y<X. With N=m the same lower
bound tends to 1+B. No key has more than m possible visitors. For
B=m the two-role construction gives the deterministic lower bound 1+m
under this hard limit.

On the **known** equal-length graph, let A=BX+2m and C=X+2m. Whoever
commits to one deterministic plan pays at least A on one assignment,
while the low shore costs C. Under an even split between price assignments
any fixed plan pays at least (A+C)/2 in expectation. The two corresponding
lower bounds tend to B and (1+B)/2, matching the [known-graph upper
bounds](lottery.md). These use only two price assignments. This proof
leaves the randomized online hard-visitor problem open.

The [product controls](lower.mjs) enumerate all completion masks for
m=1,…,8. The numerical controls use B=m. They replay the deterministic
shortening argument against 128 scheduling and orientation choices.

## A run that looks harmless under every common price

Return to the equal-length matching with N=2m−1. Here h(t)=min(t,m). On this graph, run the symmetric capped unit race with m credits for every key. Choose the first unsolved request, or cycle uniformly across requests. Reply ranks, cap payments and entitlements are symmetric, so the two cursors of each request advance in ties. Both exhaust. Under any common normalized concave tariff g, the online cost is 2(X g(N)+2N). The comparator exhausts one orientation for all requests at cost X g(N)+2N. Splitting requests cannot improve this because each needs an exhaustion, private entrances are disjoint and g(a)+g(b)≥g(a+b). The ratio is exactly two under every common tariff.

Under the two hidden role prices min(t,m) and [t>0], the same schedule pays (m+1)X+4N while the optimum is X+2N. Every comparator needs at least one entire chain and at least one private entrance per demand, so the all-low purchase is cheapest. No independent per-position assignment can do worse. Let A and B be the all-forward and all-reverse bills under any independent assignment. Every feasible split pays for at least N entrances. One orientation has at least m completions, so every shared position there already costs the same as with N visitors. Monotonicity gives a lower bound min(A,B) even with extra partial purchases. Both pure choices are feasible, so the optimum equals min(A,B). The schedule costs A+B, giving ratio 1+max(A,B)/min(A,B) at most 1+(mX+2N)/(X+2N). This bound is attained.

At m=8 and X=101 the [test](lower.mjs) obtains 969/131, about 7.397. A common-price audit reports exactly 2 on the very same deliveries. The convergence to 9 requires long chains. The proof uses a worst-case price assignment and has no implication that these tariffs accurately model device time.

For comparison, [Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf) give the known-cost online covering method. [Goel and Post](https://www.theoryofcomputing.org/articles/v008a015/v008a015.pdf) use the capped-linear decomposition in simultaneous network optimization. [Gupta et al.](https://arxiv.org/abs/1611.00052) study online routing with an unknown common concave cost. The focus here is which price uncertainty is allowed to vary on the same prefix instance. No priority claim follows from this comparison.
