# One distribution for several posting prices

The [endpoint argument](THEORY.md) controls every instance in the worst case. For a particular finite set of traces we can recover a best distribution for any specified set of caps. The program below is an offline calculation. Its size depends on the full traces, including events the executor may never visit.

## Events and implications

Use one binary variable per delivery position. The true variables of each cursor form a prefix. For each pair, fix the monotone Boolean table of certification indexed by the two lengths. If $(i-1,j-1)$ is a maximal false cell, at least the $i$th forward or $j$th reverse position must be selected. Include one such clause for every maximal false cell. They are necessary by monotonicity and sufficient because every false point lies below a maximal false one. Exhaustion on either side is decisive, so the required positions exist.

Let $I_c$ be the positions that use the same oriented cell $c$. Every position in $I_c$ has the same orientation, even if its roots differ. Put $m_c$ equal to the number selected and charge
$C_k=\sum_c\min(k,m_c)$.
With at most $r$ uses per cell the two extremes are $C_1=U$ and $C_r=E$. Write $C_k^*$ for the minimum feasible cost. If empty prefixes suffice, take them and skip all ratios below.

## A cut per cap

Use a source and a sink. Selected forward vertices lie on the sink side and selected reverse vertices on the source side. Give the following implications capacity $1+|I|$, where $I$ is the set of all delivery positions.

- Connect consecutive positions from earlier to later on forward traces, and later to earlier on reverse traces.
- For each clause connect its forward position to its reverse position.

This orientation excludes exactly the forbidden choices. One auxiliary vertex per forward cell has an arc of capacity $k$ from the source and unit arcs to the corresponding event vertices. For reverse cells reverse all these arcs and exchange source with sink. Once event sides are fixed, the best placement of the auxiliary costs the smaller of $k$ and the number selected. The all-selected assignment costs at most $|I|$, so no minimum cut violates an implication. This computes $C_k^*$ exactly.

## Exact expected cost through common thresholds

Let $x_i$ be the marginal probability of choosing position $i$. Require $0\le x_i\le1$, nonincreasing probabilities along each trace, and $x_f+x_b\ge1$ for each clause requiring forward position $f$ or reverse position $b$. For a set $K$ of positive caps minimize $T$ subject to these inequalities and

$$
\sum_c \operatorname{Top}_k(x_{I_c})\le T C_k^* \qquad(k\in K).
$$

Here the operator sums the $k$ largest entries, padding with zeroes. Any distribution over feasible plans satisfies the marginal constraints. For a fixed cell, any designated set of at most $k$ positions contributes at most $\min(k,m_c)$ selected events. Taking expectations and choosing the positions with largest probabilities proves the lower bound.

For the converse draw **one** uniform $t\in[0,1)$. Choose a forward position if $t<x_i$ and a reverse position if $t\ge1-x_i$. Both orientations yield prefixes. If $f$ is absent then $t\ge x_f\ge1-x_b$, so $b$ is present. This also handles ties. All positions of one cell use nested intervals because their orientation agrees. The probability of at least $j$ selected positions is the $j$th largest marginal. Summing these probabilities through $k$ gives equality with the largest-$k$ sum at every cap at once. Sorting breakpoints gives a distribution on at most $|I|+1$ realized plans. Independent thresholds per root would lose this property.

The program is linear after replacing each largest-$k$ sum by an upper bound $ks+\sum_i z_i$, with $s\ge0$, $z_i\ge0$ and $z_i\ge x_i-s$. Use fresh variables per cell and cap. Every such bound covers the largest $k$ entries. Choosing the $k$th largest entry for $s$ and the least feasible $z_i$ gives equality.

Take all caps for common nondecreasing concave costs with $g(0)=0$. If $\delta_j=g(j)-g(j-1)$ and $\delta_{r+1}=0$, then
$g(m)=\sum_{j=1}^r(\delta_j-\delta_{j+1})\min(j,m)$.
All coefficients are nonnegative. The sum of the weighted minima lower-bounds the minimum weighted sum, and each cap is an allowed cost. Thus solving for all caps is exact for this family. With only the first and last caps it is exact for the scalar game.

The [executable examples](marginal/README.md) check the cut construction and evaluate supplied marginals, including a distribution with ratio 35/33. The examples include no general LP solver.

The [precedents](PRECEDENTS.md) explain the familiar ingredients. The crucial constraints here are bipartite certificate clauses and no sharing of a cell across orientations. This formulation does not cover proofs that combine information across unrelated roots.
