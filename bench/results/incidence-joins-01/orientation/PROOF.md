# An incidence bound for one fixed RDF cycle

**Claim.** Given three exact anchored rectangle partitions with $M$ incidences in total, the scalar bag count for

$$P(x,y)\,Q(y,z)\,R(z,x)$$

can be computed in $O(M^{3/2})$ time and $O(M)$ words of space for every choice of anchor sides. A more specific support-dependent bound appears below. The result covers one basic graph pattern over an RDF set, with three plain variables and fixed predicate occurrences. A repeated predicate can reuse the same partition through separate occurrence labels. Every occurrence contributes to $M$. There is no all-different condition on RDF terms. No DISTINCT, additional joins, repeated-variable constraints within an atom, graph names, optional patterns, property paths or bag-valued base relations are assumed.

The representation is input to the theorem. The theorem does not pay for finding partitions, ingesting a larger flat graph, dictionary decoding, or emitting potentially many rows.

## 1. Which products can be eliminated?

Write P as the disjoint union of the nonempty products $X_p\times Y_p$, one for each label p. Use labels q and r for Q and R. An anchor is a **single side for the entire predicate** on which each term belongs to at most one label. Equal-neighborhood grouping by subjects or by objects has this property. Requiring it separately inside each rectangle would say nothing. With no common anchor, even the three singleton rectangles for $(0,0),(0,1),(1,0)$ have multiplicity two on each side at key zero.

Count both sides of every rectangle in $M$. Each atom has at most one nonfunctional side. A variable incident to two nonfunctional sides uses two of at most three such sides, and the three variables use disjoint pairs of sides. Therefore **at most one variable can be nonfunctional at both ends**.

For a variable T and term t, let $a_t,b_t$ be the lengths of its two lists of incident labels. Restrict to active terms with both lists nonempty. Define

$$
D_T=\sum_t(a_t+b_t),\qquad W_T=\sum_t a_tb_t.
$$

$D_T$ is the cost of keeping the term and its two lists. $W_T$ is the number of products visited when summing it out, before coalescing repeated label pairs. A single scan of the two lists per term gives both totals without forming any product. If T has a functional side, $a_tb_t\le a_t+b_t$ at every active key. At least two variables satisfy this inequality.

The obvious choice retains the problematic variable, or any variable when all are safe. A stronger admission rule selects the smallest of the three scores

$$
L_T=D_T+\sum_{S\ne T}W_S .
$$

At least one score is at most $\sum_T D_T\le M$. Any score at most M is safe, even when the product lengths make the anchor-based proof conservative. If testing multiple pivots, at most three scores qualify. Compute them before allocating label products. For other disjoint partitions a verified $L_T\le cM$ is also sufficient for fixed c, but the guarantee of admission relies on the anchor hypothesis.

Take X as the retained variable by cyclic renaming. Form four typed parts in cyclic order

```text
0 = X terms     1 = P labels     2 = Q labels     3 = R labels

X ── unit membership ── P
│                       │
unit membership         Y overlap
│                       │
R ───── Z overlap ───── Q
```

The middle weights are $A_{pq}=|Y_p\cap Y_q|$ and $B_{qr}=|Z_q\cap Z_r|$. Compute them by streaming the $W_Y$ and $W_Z$ products, each with unit weight, and adding equal label pairs. All membership weights on the other two sides are one. Drop zeros. This simple four-part support has $m\le L_X\le M$ distinct edges, and the **sum of all edge weights** is exactly $L_X$.

The count is

$$
\sum_{x,p,q,r} [x\in X_p] A_{pq} B_{qr} [x\in X_r].
$$

For fixed x,p,q,r, the y and z witnesses are independent choices because each rectangle is a product. Disjointness gives exactly one covering label per atom of a matching binding. This proves both directions of the identity. Part tags keep equal numeric IDs in different roles separate. Do not merge equal IDs across parts or count untyped four-cycles, which can occur wholly within one adjacent pair of parts.

When the sum of all three W scores is at most M, an additional admissible plan contracts every variable and counts a weighted triangle on the three label parts. An order by nondecreasing degree gives at most $O(\sqrt{m})$ later neighbors per vertex, since either its own degree or the number of vertices of at least that degree is small. Mark later neighbors of a pivot and inspect later neighbors of each marked vertex. Every triangle contributes once at its least vertex. Compare that plan with the retained ring where both are available.

### Why X must sometimes remain visible

Let t labels occur on both sides of a single X key. Between the P and Q labels and between the Q and R labels use identity supports. The X overlap alone would contain $t^2$ entries. The retained ring has $4t$ edges and exactly t cycles. The [lifting construction](EXAMPLES.md) realizes this with $M=9t$, including inactive markers that keep equal-neighborhood grouping from collapsing the t labels. Empty roles and missing predicates yield zero.

## 2. Degree priority is sufficient

Use cyclic part indices modulo four. Every support vertex u has two typed adjacency lists, of sizes $d_u^-$ and $d_u^+$ to its previous and next part. Degrees count distinct nonzero entries. Edge weights affect only the arithmetic.

Give vertices a strict total rank by $(d^-+d^+,\text{part},\text{ID})$. For each root u inspect a two-edge path $u,v,w$ only along one cyclic direction at a time, with v and w both lower than u. A path in this text always has its endpoints in opposite parts. Accumulate the two-edge weight products independently by w and by branch. Multiply the two branch sums at matching w and add across roots. Every valid cycle has exactly one maximum vertex, where both its paths qualify. The two middle roles differ, so there is no division, subtraction of repeated vertices or unrestricted butterfly formula.

If the lower-than-root test for w is inside an unsorted list scan, the exact number of second-edge inspections is

$$
W_\pi=\sum_{\{u,v\}:\pi(u)>\pi(v)} d_{v,\operatorname{opp}(u)}.
$$

Here the subscript picks the list from v into the part opposite u. This is bounded by $\sum_{uv}\min(d_u,d_v)$ for total degrees d. The ring is bipartite with sides 0,2 and 1,3, each of degree mass m. Thus

$$
\left(\sum_{uv}\min(d_u,d_v)\right)^2
\le m\sum_{uv}d_ud_v
\le m\left(\sum_{\rm even} d_u\right)\left(\sum_{\rm odd}d_v\right)
=m^3.
$$

For any strict vertex order, let $\ell_v^-,\ell_v^+$ count lower neighbors on each side. The exact number of **accepted** wedges is

$$
V_\pi=\sum_v(d_v^-d_v^+-\ell_v^-\ell_v^+).
$$

A path with given center and endpoints is accepted once at its higher endpoint unless its center beats both. Sorting typed lists by increasing rank and stopping at the first ineligible endpoint bounds work by $O(m+V_\pi)$ after sorting. A stronger way to realize this count without sorting is given next.

## 3. Allow an independent choice at every edge

Assign each support edge either arrow direction. This is an evaluation choice only. For a typed wedge centered at v, exclude the fork $u\leftarrow v\rightarrow w$. All other wedges remain. Let $o_v^\pm$ be the count of outward arrows to each side. The number retained is

$$
\Phi=\sum_v(d_v^-d_v^+-o_v^-o_v^+).
$$

**Counting procedure.** Fix the roots in parts 0 and 1, one endpoint part per diagonal. For each root u inspect the plus and minus branches separately. A branch has a first neighbor v and opposite endpoint w. If $u\to v$, extend through every neighbor w of v on the other side. If $v\to u$, extend only along the list $w\to v$ from that side. Thus all retained wedges are visited exactly once across the two root parts. The three retained types, expressed relative to u, are

| Type | Arrows | Center |
|---|---|---|
| B | $u\to v\leftarrow w$ | Sink |
| D | $u\to v\to w$ | Directed from u |
| I | $u\leftarrow v\leftarrow w$ | Directed toward u |

For each type and branch sign accumulate each two-edge product at w. With these symbols denoting sums, at a part-0 root add

$$
(B_++D_++I_+)(B_-+D_-+I_-).
$$

At a part-1 root add

$$
B_-(B_++D_++I_+)+D_-(B_++D_+)+I_-(B_++I_+).
$$

The second formula omits exactly the combinations $D_+I_-$ and $I_+D_-$. No subtraction is needed.

**Proof.** In any orientation of one support cycle, two adjacent vertices cannot both have their cycle edges directed out. Consequently its sources, if any, all lie on the same diagonal. The two wedges rooted on that diagonal have centers on the other diagonal and both survive. Using the other diagonal would put a source at a wedge center, which is excluded. If no source exists, each vertex has one outgoing edge on the cycle. The cycle is directed, so both diagonals survive and both see precisely one D and one I. Conversely, such a pair is directed. The omission at part 1 leaves exactly one contribution. Distributivity gives the product of all four edge weights in every case.

A priority order corresponds to pointing each edge from its higher vertex to its lower vertex. The excluded wedges are exactly those with a maximum center. This realizes $\Phi=V_\pi$ with fixed roots and no sorting. An order is sufficient but unnecessary.

## 4. Cost, approximation and tuning

Consider an edge $(u,v)$ between parts i and i+1. Orienting $u\to v$ incurs the incidence charge $d_v^+$, the number of wedges at v containing that incoming edge. Reversing costs $d_u^-$. Let W sum all these charges. A retained directed wedge is charged once, a sink twice, and a fork zero times. If T counts retained directed wedges, then $2\Phi=W+T$, hence $\Phi\le W\le2\Phi$ for every orientation.

Choose each arrow to minimize its own charge. The model breaks ties outward from the even part. Write

$$
\Psi=\sum_{i=0}^3\sum_{(u,v)\in E_i}\min(d_u^-,d_v^+).
$$

For the resulting orientation, $W=\Psi$. For any competitor orientation, $W\ge\Psi$. Therefore the local policy visits at most twice the optimum number of retained wedges in this entire orientation family, including all static orders. This ratio concerns structural work on a fixed support. It makes no claim about elapsed time, alternative contractions, different covers or unrestricted counting algorithms.

Let $m_i=|E_i|$. With positive support coalesced, Cauchy–Schwarz gives

$$
\Psi\le\sum_i\sqrt{m_{i-1}m_i m_{i+1}}\le m^{3/2}/2 .
$$

For each i, the product sum over $E_i$ is at most the complete cross product of the two complementary degree sums. These sums are $m_{i-1}$ and $m_{i+1}$. For the second inequality, squaring the sum of square roots costs a factor four times the sum of the four triple products. This sum is maximized at equal part masses. Replacing two masses a,b with their mean fixes $a+b$ and increases $ab(c+d)+cd(a+b)$. At equality the sum of triple products is $4(m/4)^3$.

One can evaluate any fixed number of candidate scores in linear time before traversal. Include local, each pure diagonal order, and degree priority. For $u\to v$, reversing the edge changes $\Phi$ by the number of outgoing edges of u on its other side minus the number at v on its other side. A fixed number of sweeps accepting only strict decreases preserves the bound and costs linear time. The [examples](EXAMPLES.md) show both an asymptotic advantage over every total order and a tight negative for the local rule.

## 5. Accounting

Use dense role-local ordinals, typed incoming and outgoing lists, and one reusable scratch array indexed by the opposite ordinal. Stream the minus branch. At part 0 a single plus sum suffices, at part 1 use three. Reset by a touched list or generation stamps with bounded rollover handling. Clearing every entry for every root would invalidate the bound. Each diagonal can choose either endpoint part as the root part. Choose the smaller opposite part for the scratch array. Of the two such opposite parts, let the larger use the one-sum formula and the smaller use the three-sum correction. Reuse scratch across the two phases. These choices leave the number of retained wedges invariant. First-edge work is linear. The second scans cost exactly $\Phi$, as long as an incoming first edge selects the incoming second list directly. Iterating an entire list and testing each direction afterward can cost quadratic work.

The resulting time is $O(M+m+\Phi)$ for a qualifying pivot with linear-time preparation. Fixed-width radix passes on 64-bit terms and ordinary dense integer labels suffice to group and coalesce. Comparison sorting adds $O(M\log M)$ and preserves the headline worst-case bound. The space is $O(M)$ words including the coalesced graph and orientation lists. A Python dictionary model checks the algebra. A hash table on adversarial keys alone would not prove deterministic worst-case preparation time.

Unweighted cardinalities fit a constant number of $O(\log M)$-bit words. Every active role value contributes at least two input incidences. If there are $n_X,n_Y,n_Z$ active values, the count is at most $n_Xn_Yn_Z\le(M/6)^3$. This is tight for three single complete rectangles with equal domain sizes. A branch aggregate is bounded by the product of the two associated edge masses. Intermediate products in the counting formulas are nonnegative contributions to the final answer. Use widened checked arithmetic for raw product totals **before** choosing a pivot. For an image with at most $2^{32}-1$ raw triples per occurrence, each side contains at most that many incidences and the three-occurrence M is less than $6\cdot2^{32}$. Unsigned 128-bit arithmetic suffices for the mathematical work and answer counts above under that limit. Allocation and byte-offset checks remain separate.

Where many queries share two adjacent predicates, a coalesced overlap can be reused only under unchanged graph, dictionary, labels, direction and reduction semantics. A matrix computed after pruning using a third predicate is not generally reusable. The space bound is for one evaluation, excluding a growing cross-query cache.
