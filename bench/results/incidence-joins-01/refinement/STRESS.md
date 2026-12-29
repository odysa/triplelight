# Strict choices can cost twice as much, even with both fixed parities

The routine [strict.py](strict.py) extends a layer-ring counterexample by attaching two rings of opposite parity. It addresses the stronger policy of taking the minimum over the local choice and both common-parity choices. **Its ratio still approaches two.** This happens on simple supports with strict local comparisons, every edge on a typed cycle and connectivity surviving any single vertex deletion. The statement concerns this specific policy.

## Construction

Take k divisible by four, $k\ge8$, $n\ge2$ and $M>n+k$. Use subscripts modulo k on layers, modulo four on parts. Layer $L_i$ has size $s_i=n+i$ in part $i\bmod4$. Link every pair of vertices on successive layers. Add vertices $p_i,q_i$ in parts $i+2,i+3$ and all edges of the following path through sets.

$$
L_{i+1}\to p_i\to q_i\to L_i .
$$

Arrows here indicate part sequence only. Combined with the $L_i$ to $L_{i+1}$ links, these paths put every edge on a typed cycle.

For each $i=0,1$ add one complete four-part ring with two opposite wide parts of size M and two singleton parts. In the wide parts include $p_i$ and $p_{i+2}$ respectively as one vertex in each, reusing those existing vertices. All others are fresh. These two rings have their singleton parts on opposite parities. Every new edge lies on a typed cycle.

The core layers remain nonempty and connected after any one deletion. Each remaining auxiliary vertex has a direct neighbor on a layer. Each added ring is a complete bipartite graph with sides of size two and $2M$ when part tags are ignored. It remains connected and still shares at least one attachment with the core. This proves the claimed connectivity.

## Strictness and scores

The previous and next degrees at a layer vertex are $s_{i-1}+1$ and $s_{i+1}+1$. Put $t_i=1$ on the four attachments and zero elsewhere. The previous and next degrees at $p_i$ are $s_{i+1}+t_i,1+t_i$, and at $q_i$ they are $1,s_i$.

* On a layer edge the complementary charges are $s_{i-1}+1$ and $s_{i+2}+1$, always unequal.
* Each outer auxiliary edge compares at most two with at least three. Each middle auxiliary edge compares $s_{i+1}+t_i$ with $s_i$, unequal even at the wrap.
* On a new edge one charge is M and the other is at most $n+k$.

The cheap policy thus points layer edges from $L_i$ to $L_{i+1}$ exactly when $i\in\{0,k-2,k-1\}$. Only layer $k-2$ has both groups of layer edges pointing out. The remaining layers retain all their core wedges, at least $(k-1)n^3$ in total. Either fixed parity choice retains the two Cartesian grids at the singleton vertices of one added ring, at least $2M^2$ wedges.

A feasible alternative uses even parts as sources on the original layers and auxiliary edges, and each added singleton as a source on its own new incident edges. This is the `mixed` witness in [strict.py](strict.py). Its cost is bounded by

$$
\frac{k}{2}(n+k)^3+2k(n+k)+4M+4(n+k).
$$

Only odd layers contribute, each at most $(n+k)^3$. The original auxiliary centers contribute at most $2k(n+k)$. The two new rings cost at most $4M$ at their wide centers. At an attachment the extra cross-pairs from sharing the vertex number $s_{i+1}+1\le n+k$.

Set $n=k^2$ and $M=k^4$. The smaller of the cheap and both parity scores is at least $(k-1)n^3$. The feasible upper bound on OPT is $(1+o(1))kn^3/2$. The factor-two local guarantee then proves convergence to two. The construction does not rule out a better heuristic, including one specialized to degree or layer structure.

## Three deterministic checks

The table reports retained wedges. The two fixed columns point all heads toward odd and even parts, respectively. The last two columns use the accelerated solver at h=16. The witness uses the explicit construction and is outside the solver's starting policies.

| k, n, M | Support | Cheap | Odd | Even | Mixed witness | Returned | Rounds |
|---|---:|---:|---:|---:|---:|---:|---:|
| 8, 2, 12 | 448 | 1,362 | 1,268 | 1,474 | 1,014 | 1,014 | 8 |
| 8, 12, 192 | 3,728 | 27,332 | 90,808 | 91,854 | 17,494 | 17,494 | 3 |
| 12, 6, 192 | 3,488 | 18,952 | 85,552 | 86,738 | 12,226 | 12,226 | 5 |

The solver matches the witness on these instances. Its certificates establish the requested approximation. No exact-optimum claim follows for these three supports. All counts are reproducible via [checks.py](checks.py) and [expected.json](expected.json). Planning time, locality, closure multiplicity and query performance are outside this test.
