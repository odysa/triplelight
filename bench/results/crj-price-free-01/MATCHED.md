# Fixed-slot hardness with sparse demands and no paid changes

Fix $D\ge1$. Deciding whether the shortest optimal table has $D$ or $2D$ slots is NP-hard even when the supplied optimal price has $t=0$ and only two cap functions are unpaid. Every optimal price here has $t\le1$. Posting data form an oriented degree-three tree. The bipartite graph of demands consists of disjoint edges and three-edge paths. All demanded pairs are unreachable.

## Common integer choice test

Given a simple CLIQUE instance with $v$ vertices, $e\ge1$ edges and requested size $3\le k<v$, set
$$
b'=1+\max(e,\tbinom k2),\qquad W=b'v+e,\qquad \tau=b'k+\tbinom k2 .
$$
Give each vertex weight $b'$ and each edge weight one, requiring its endpoints. Division by $b'$ shows that a legal selection of weight $\tau$ is exactly a clique witness. Here $0<\tau<W$. Add weights $3W-2\tau$ and $2W$, the second requiring the first. The new total is $P_0=6W-2\tau$. Reaching half requires exactly the first added weight and leaves $\tau$. Taking neither adds nothing to the original maximum $W<P_0/2$, while taking both exceeds the target.

Add a gate required by every preceding variable. Choose its integer weight $G$ in $[P_0+1,P_0+D]$ so that $m=G+P_0/2\equiv1\bmod D$. Each unscaled legal total $u_\ell$ is zero or lies in $[G,G+P_0]$. Consider
$$
 D\sum_{\ell=1}^j u_\ell=jm,\qquad 1\le j\le 2D .
$$
We must have $D\mid j$. At $D$ slots, $2G>m$ forces exactly one nonzero selection, which needs a clique. Conversely a clique supplies that selection. At $2D$ take $G,G+P_0$ and zeros. Without a clique exactly two nonzero selections are necessary since $G+P_0<2m<3G$. They differ since $m$ is unavailable.

This test also drives the [two-paid-cap variant](TWO.md). In both versions for $D\ge2$ the least support at the smallest table is two with a clique and three otherwise. Without the slot restriction, support two always works by mixing the two extreme assignments, and one draw fails.

## Putting the test on two unpriced caps

Multiply all weights by $2D$. Write $A=2D(G+P_0)$, $T=2m$, and $s$ for selected weight. Use
$$
 L=600+4D,\quad R=4A,\quad c=(4,7,9,10)R,\quad b=Lc+(0,2,2,0).
$$
We realize floors $b$ and exactly the legal workload vectors
$$
 o(s)=b+c+(0,s-T,T-s,0)
$$
at minimum price $U+E$, where $U=C_1,E=C_4$. Thus every such plan attains both paid targets and the paid period is one. A mixture of $s=0,A$ with mean $T$ attains the price lower bound $\mu=1+1/L$ with slack $2/L$ at each middle cap. A $j$-slot optimum requires
$$
 \left|\sum_{\ell=1}^j s_\ell-jT\right|\le 2j/L .
$$
For $j\le2D$ the radius is below one. Integer equality gives exactly the common test.

## Why matching suffices

Use the [four-root merge paths](SMALL.md), with changeable private lengths on the four starts. Each block demands just the four matched pairs. Give every forward and reverse side a fresh component. Link the components to a new path, one path node per component. Attach to its first root, pointing into a forward root or away from a reverse root. These arcs never appear in the searches. The graph is a tree of maximum degree three. Disjoint search regions require exhaustion for every pair.

For a side histogram $f$, write $F=Pf$ with $P_{ki}=\min(k,i)$. Invert by taking consecutive differences $u_i=F_i-F_{i-1}$ and then $f_i=u_i-u_{i+1}$ with $F_0=u_5=0$. The inverse has absolute row sums at most four. Let $r$ be the reverse histogram, $\delta=Pr-F$, $S\ge\max_k|\delta_k|$. Require $8\mid\delta_4$, $f_1\ge16S+8$ and $f_4\ge10S+1$.

Allocate even forward private counts $p_j\ge4S+2$ summing to $f_1$. Use reverse private counts
$$
 p'_j=p_j+\delta_4/4-\sum_{h=\max(2,j)}^4(r_h-f_h).
$$
The suffix sum for $q=\max(2,j)$ is $\delta_q-\delta_{q-1}$ of magnitude at most $2S$. With valid histogram parities, $p'_j$ is even and at least two. Each reverse root costs $\delta_4/4$ more deliveries than its partner, so the private lengths sum to $r_1$.

Choose one root per pair. Let $b_h$ count reversals among the first $h$ pairs and $g_h=(b_h-k)_+$. Each shared length of multiplicity $h$ belongs to the first $h$ roots. Subtracting deliveries above cap $k<4$ gives the change from $F$
$$
 b_4\delta_4/4+
 \sum_{h=2}^4 f_h[(h-k)_+-(h-b_h-k)_+-(b_h-k)_+]
 -\sum_{h=2}^4(r_h-f_h)g_h .
$$
In a proper mixture all brackets are nonnegative and the last is at least one. The last sum has magnitude at most $6S$ by summing the three suffix differences against increments $g_h-g_{h-1}\in\{0,1\}$. The change is at least $f_4-7S>S$. Thus the whole side with fewer deliveries dominates every mixture, strictly below cap four. Extra purchases strictly increase deliveries. Independent per-block minima give valid lower bounds even when dropping purchases violates cross-block implications.

## Weights, implications and controls

For each weight $a$, including zero, use
$$
 f=(16a+8,2,3a+2,10a+1),\qquad r=(15a+8,3a+2,2,11a+1).
$$
The change $(0,a,-a,0)$ meets the preceding hypotheses with $S=a$. Reverse denotes selection. A demand from a forward root of block $i$ to a reverse root of block $j$ imposes $z_i\le z_j$ on whole-side selections.

Make one copy per implication incidence, at least one copy per variable. Put the weight on one copy only and tie multiple copies by a directed implication cycle. Use matched index one for the outgoing cycle edge, two for the incoming cycle edge and three for the external incidence. Each matching edge touches at most one extra demand. Pad to an even block count $n$ with a zero block if needed. There are $v+3e+3$ original implications and every variable is incident, so $n\le2(v+3e+3)+1\le6W+7<A$. The total forward weight histogram $H$ has entries at most $24A=6R$.

Add two independent matched controls with changes
$$
 \delta^{(1)}=(-4R,T-7R,0,6R),\qquad
 \delta^{(2)}=(12R,0,A-T-9R,-10R).
$$
They strictly favor forward at $U+E$. Their forward histograms are
$$
 h^{(1)}=(256R,256R,256R,256R+1),\qquad
 h^{(2)}=P^{-1}o(0)-H-h^{(1)}.
$$
Add $P^{-1}\delta^{(i)}$ for the reverse sides. Indeed
$$
 P^{-1}o(0)=(L+1)R(1,1,1,1)+(T-2,2-3T,2+3T,-2-T).
$$
The correction has magnitude at most $R$ per coordinate. Thus the second forward entries are at least $(L-262)R-1$. The changes alter histogram entries by at most $48R$. The parities are even, even, even, odd because $T,A,n$ are even. The matching bounds with $S=12R$ and $8\mid\delta_4$ hold for both controls.

The all-forward plan costs $o(0)$. Switching only the first control attains the first two independent floors with all weights forward. Switching only the second control attains the last two with all weights reverse. Both choices satisfy every implication. Strict domination in price excludes proper mixtures and extra purchases, so the minimizing plans are exactly the legal assignments with both controls forward.

## Other prices and complexity

The strict middle slack in one optimal lottery forces every optimal price to vanish there. Both endpoint weights are needed since $\mu>1$. Normalize $w_U=1$ and combine all copies of deliveries. Nonnegative price changes on both controls give exactly $2/3\le w_E\le6/5$. The matching argument proves sufficiency. At either boundary one control ties.

On this face all source bits of a weight block equal its switch. Free vertices have identical source membership on every minimum cut exactly when they are in the same residual component, since successor closure separates distinct components. Copies collapse. Thus $t=0$ in the open interval and $t=1$ at the boundaries. All caps are modular. The cost map on the supplied face has affine rank one, at most two at the boundaries. Every face contains the all-forward workload meeting both paid targets.

The demand count is $O(v+e)$. The graph and complete work have order $LA$ with $A=O(D(W+D))$, $W=O(v^3)$, polynomial for fixed or unary $D$. By [membership](FACE.md), the exact and at-most decisions are NP-complete, with hardness already on these promised instances for every fixed $D$. An algorithm returning a feasible slot count within a factor strictly below two of the minimum would decide CLIQUE. This concerns feasible counts or one-sided upper estimates.
