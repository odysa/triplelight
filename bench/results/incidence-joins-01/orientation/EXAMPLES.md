# How to certify the wedge objective, and where it fails

All costs here count retained typed wedges in [the four-part model](PROOF.md). Scores refer to the chosen support, after coalescing, before any optional algebraic simplification. A wedge is one previous and one next edge at a common center. The objective does not charge more for large weights.

## 1. An exact small-instance oracle

Form a bipartite conflict graph. Each vertex is a typed wedge, placed on the side given by the parity of its center. Two wedges conflict when they use the same support edge at opposite ends.

* Excluded forks form an independent set. Their shared edge could not point outward from both of its ends.
* Conversely, every independent set can be made into forks simultaneously. Orient both edges of each chosen wedge outward. All prescriptions for an edge agree. Orient unused edges arbitrarily.

Consequently the minimum retained count $\Phi^*$ equals the minimum vertex-cover cardinality of this conflict graph. By [König's matching theorem](https://math.mit.edu/~goemans/18433S07/matching-notes.pdf), it also equals its maximum matching size. This is an optimum over a specified family of local exclusions. Even a pair of conflicting wedges need not belong to a closed four-cycle. Other algorithms can omit additional work, so the bound applies only to the stated orientation family.

The explicit [tiny matching oracle](charges.py) caps the support at 24 edges. A conflict graph can be far too large to construct. A flow formulation can avoid conflict edges by routing a unit from an even wedge through one of its two support-edge nodes to an odd wedge using that edge. Give each wedge capacity one. This still has a node for every potential wedge, which can be quadratic.

### A certificate with one number per support edge

Give edge e a nonnegative integer charge $t_e$. At vertex v let its two sides have sizes a and b. For any i selected edges on the left and j on the right require

$$
\sum_{\text{selected }e}t_e\le i b+j a-i j.
$$

The right side counts the union of selected rows and columns in an $a\times b$ grid of wedges. In any orientation assign each charge to the head of its edge. Applying the inequality to the incident **incoming** edges at every vertex bounds the sum of all charges by $\Phi$. Scaled integer charges work after multiplying each right side by the scale.

This bound can be tight for every graph. Take a maximum conflict matching and assign one unit to the shared support edge of each matched pair. At either endpoint the charged units use distinct wedges, so every inequality holds and the charge sum is exactly $\Phi^*$. Conversely, the displayed bounds alone suffice to certify a claimed lower bound. A proposed orientation attaining that bound proves optimality.

To check all subsets, sort the two charge lists in descending order. For fixed i and j only the two largest prefixes matter. For fixed i maximize the excess on the right-list side by including exactly those charges greater than $a-i$ in unscaled units. This threshold decreases monotonically, so a single pointer suffices. Verification needs $O(m\log m)$ time and $O(m)$ space. The certificate has m numbers. Finding such a tight certificate cheaply on large graphs remains a separate problem.

## 2. Why the four-part support is genuinely general

Start from any simple unit support with four parts X,A,B,C in cyclic order and every vertex incident to both adjacent parts. A vertex with no edge on one required side is irrelevant to cycles. Give each A–B edge a private middle term $y_{ab}$ and each c in C a term $z_c$. Use the following rectangles.

| Occurrence | Label | First set | Second set | Anchor |
|---|---|---|---|---|
| P | a | X-neighbors of a | $y_{ab}$ for all b adjacent to a | Y |
| Q | b | $y_{ab}$ for all a adjacent to b | $z_c$ for all c adjacent to b | Y |
| R | c | the singleton $z_c$ | X-neighbors of c | Z |

Add to the first set of each P rectangle one private X term absent from R. Add a different private X term to the second set of each R rectangle, absent from P. Finally give each Q rectangle one private Z term absent from R. These markers make opposite sets distinct even if grouping uses maximal equal neighborhoods. They drop out as inactive keys before building the support.

Every anchor term belongs to one label. The P–Q overlap and Q–R overlap are exactly the required unit matrices. Keeping X yields the original support, up to label names. Counting both sides gives

$$
M=m+m_{AB}+|A|+|B|+2|C|=O(m).
$$

This reduction concerns an **already available partition**. Its expanded RDF edge set can be larger. It transfers examples to the specified anchor directions without saying what an independent storage policy will choose. It does not establish optimality against faster matrix or other methods.

## 3. Every static vertex order can lose a polynomial factor

For integer $d\ge2$ put $k=d^2$. Give each part i a core of d vertices and connect consecutive cores completely. All part indices are modulo four. For each i add a relay $p_i$ in part i+2. For each core vertex u in i give it k private vertices w in i−1. Add the edges

```text
w — u,       p_i — w,       v — p_i for every v in the next core i+1.
```

The last set is shared over u and w of group i. There are $4d^2+8dk+4d$ support edges. Every edge participates in a typed cycle. In addition to the $d^4$ all-core cycles, each w selects its designated u and relay, then any of d next-core vertices. This gives $4d^2k$ more. A relay forces one of its private neighbors into the cycle. No other pattern is possible.

The local complementary-degree rule chooses these arrows.

* Every core edge points clockwise. At a core vertex the two side sizes are $d+k$ and $d+1$.
* Both incident arrows point into each private w. Its side sizes are 1 and 1.
* Every relay points outward. Its side sizes are d and dk, and $dk>d+k$.

At each core the outward counts are k and d. Subtracting forks leaves $d^2+d+k$ wedges there. Each private w contributes one, and each relay zero. Thus

$$
\Psi=16d^3+8d^2,\qquad \Phi=12d^3+4d^2 .
$$

An exact lower certificate gives charge d to each core edge, 1 to each w–u edge, 0 to each relay–w edge and $d+k$ to each next-core–relay edge. To see feasibility at a core, assign the relay column all of its $d+k$ cells. In the d core rows use all d remaining columns for the d units per row. Partition the k private rows into d sets of d. Use a different set for each core column's d units. Each private row retains a second column for its own unit because $d\ge2$. At a relay each row has dk cells and needs only $d+k$. A private vertex needs its sole cell. The sum of charges equals $\Phi$, proving $\Phi=\Phi^*$.

Now impose any strict total vertex order, orienting edges from high to low. Such arrows cannot form a directed cycle. Every one of the $d^4$ core cycles must have at least one edge reversed from clockwise. Each reversed core edge covers only $d^2$ core cycles. At least $d^2$ edges are reversed. At the earlier cyclic endpoint of a reversed edge, that incoming edge forces $d+k$ wedges to be retained, one with each previous neighbor. These wedges are distinct across reversed edges since each has a unique center and next edge. Therefore

$$
V_\pi\ge d^2(d+k)=\Omega(m^{4/3}),\qquad
\Phi^*=\Theta(m).
$$

This separates **the defined static maximum-vertex wedge schedules** from arbitrary edge orientations, even after removing single-sided keys. A reduction that changes the support, folds additional structure, or detects missing closures in another way is outside the comparison.

## 4. The local factor two is tight even without ties

On the complete four-part ring of width n, all complementary degrees tie. Clockwise arrows retain $4n^3$ wedges. Arrows pointing out of all even parts retain $2n^3$, optimal by the lower bound $\Psi/2$. More importantly, a gap approaching two persists even with strict comparisons.

Take K a multiple of four at least eight. Arrange K consecutive layers $L_i$ of sizes $s_i=n+i$, for $0\le i<K$. Give them part i modulo four. Between consecutive layers, including the wrap-around, put all possible edges. For each i add two vertices $p_i,q_i$ in parts i+2 and i+3 and connect

```text
L_(i+1) — p_i — q_i — L_i.
```

Every edge participates in a cycle. The only possible cycles use the two auxiliary vertices of one link, since a typed all-layer walk would have to advance four steps around a longer ring. There are $\sum_i s_i s_{i+1}$ solutions.

Across a layer edge the complementary degrees are $s_{i-1}+1$ and $s_{i+2}+1$. They differ. The local arrow is backward for $i=1,\ldots,K-3$ and forward for the three wrapping comparisons. The two outer auxiliary edges compare 1 with a value greater than 1. The central auxiliary edge compares $s_i$ with $s_{i+1}$. Hence all choices are strict.

Only one layer has both neighboring layer directions outward. Every other layer retains all of its core wedges. The local cost is at least $(K-1)n^3$. A static order with even parts higher retains wedges only at odd parts, at most $(K/2)(n+K)^3+2K(n+K)$ including the auxiliary centers. Taking $n=K^2$ and letting K increase makes the lower ratio tend to two. The approximation bound proves convergence. The [data file](expected.json) includes three small strict counterexamples. For K=8, n=12, the local rule uses 26,502 wedges, the degree order accepts 23,538, and the even-part order uses 16,664. Two improving sweeps still use 16,728. These are structural counts, with no claim that fewer wedges imply a proportional speedup.
