# Two priced caps with an unbounded number of changes

For every fixed $D\ge1$ the $D$ versus $2D$ hardness gap holds with both effective caps paid, affine rank one **on the minimizing face**, integral optimal mean, paid period one and ratio $101/100$. The graph is a degree-three oriented tree and the demands are disjoint paths of at most three edges. This time $t$ grows with the CLIQUE instance.

## Integer instance and prescribed value

Use the [gated reduction](MATCHED.md) with the same unscaled legal totals $u$, gate $G$, inner total $P_0$ and $m=G+P_0/2$. Scale the gate and inner weights by $12D$ and put $T=12m$. Add an independent switch of weight $12(2Dm+1)$. This exceeds $2DT$ and therefore cannot occur in a schedule of at most $2D$ draws with total selected weight $jT$. An edge can be added by itself once the gate and its endpoints are selected. This gives two legal changes of sizes $12D$ and $12(2Dm+1)$ with gcd 12. Every other weight is a multiple of 12. Thus the change lattice is exactly $12\mathbb Z(1,-1)$ and the desired displacement $T(1,-1)$ belongs to it.

Make copies tied by implications and pad to even block count as before. With the independent switch there are at most $2(v+3e+3)+2$ weight blocks, still bounded by their total weight $A$. Denote their count by $n$. Write $s$ for the sum of selected weights. Use $R=12A$, $c=(3R,4R)$, $b=100c$. The intended price minimizers at $w=(1,1)$ have workloads
$$
o(s)=101c+(s-T,T-s).
$$
Their mean meets both ratio bounds exactly when the mean weight is $T$. Mixing all forward and all reverse in the weight blocks achieves this with the controls below held forward. Conversely the positive price forces this equality. The two extreme weight assignments appear with positive probability in this law, so every optimal dual has equal combined price on the two distinct caps. A law over these minimizers with mean weight $T$ has integral optimal mean $101c$.

## Three matched pairs with multiplicity two

Every block has three forward and three reverse roots matched by index, allowing the same sparse implication wiring. On each side, roots one and two share a terminal path, and roots two and three share a separate terminal path of the same length in events. The middle root branches to both. The outer roots have positive even private lengths, while the middle has odd length at least three. Its final private vertex has two outgoing edges and one list end. Each extra private vertex contributes two. Each shared terminal path has an odd event count. This gives a tree of undirected degree at most three. Use reversed arcs on the reverse side and the invisible connector through first roots from [the four-cap construction](MATCHED.md). There are no positive pairs or meetings.

For a histogram $(h_1,h_2)$ the cap vector is $(h_1+h_2,h_1+2h_2)$. Write $F$ for the forward vector, $\delta=(\delta_U,\delta_E)$ for the change to reverse and $H=h_2/2$ for the length of each forward shared path. Change each reverse shared length by $d=(\delta_E-\delta_U)/2$ and let $\sigma=\delta_E/3$. Set the reverse private lengths to the forward lengths plus
$$
(\sigma-d,\ \sigma-2d,\ \sigma-d).
$$
This changes each individual delivery count by $\sigma$, giving the claimed total change at both caps.

In a mixed assignment buying exactly one root per pair, let $q$ be the number reversed. Each of the adjacent index pairs $(1,2),(2,3)$ is split, both forward, or both reverse. Let $p$ count split pairs and $r$ count both-reverse pairs. The distinct-cell change is
$$
q\sigma+pH-rd.
$$
Indeed the savings against deliveries on each shared path are now zero, $H$, or $H+d$, respectively. In a proper mixture $p\ge1$, $q\le2$, $r\le1$. We ensure this change exceeds both zero and $\delta_U$. Deliveries are between the two whole costs. Thus the cheaper delivery side dominates the mixture at every cap, strictly at the first.

## Histograms

For each weight $a$ including zero take forward histogram $(16a+7,8a+2)$ with private lengths $(2,16a+3,2)$. Use $\delta=(a,-a)$, so $\sigma=-a/3$ and $d=-a$. All private lengths are valid even after the change, and the new shared lengths $3a+1$ are positive odd. A proper mixture raises distinct cells by at least $4a+1-2a/3>a$. The two whole alternatives tie in price, giving the binary switch in the specified direction.

Add two controls favoring forward with changes
$$
\delta^{(1)}=(-3R+T,3R),\qquad
\delta^{(2)}=(4R,-4R+A-T).
$$
Their price increases are $T$ and $A-T$. Let $H^{\rm wt}$ be the sum of forward weight histograms. Set the first forward control histogram to $(48R+7,24R+2)$ and the second to
$$
(202R-3T,101R+2T)-H^{\rm wt}-(48R+7,24R+2).
$$
The total histogram gives $o(0)$. Since $n\le A$, the weight histogram is at most $(23A,10A)$. Both controls have at least $48R+7$ private events and at least $24R+2$ shared cells. Their first entries are odd and their second entries are two modulo four, by even block count and divisibility of $R,T$ by twelve. Use outer private lengths $16R+2$ each and give the remainder to the middle root. The changes satisfy $|\sigma|\le4R/3$ and $|d|\le4R$ and both changes are even integers. All lengths therefore stay valid. The mixed distinct-cell increase is at least $12R+1-8R/3-4R>4R$, as required.

The first floor is attained by switching just the first control at $s=0$. The second is attained by switching just the second control at $s=A$. The per-block domination proves these are exact. Positive delivery price excludes extra purchases, and the minimizing choices are precisely the legal switches with both controls forward. Every cap from two onward equals deliveries.

Now the exact weight equations at $j\le2D$ reduce to $D\sum u_\ell=jm$. The [same counting proof](MATCHED.md) gives the exact gap and support conclusions. The total work and graph size are $O(A)$ with $A=O(D(W+D))$, polynomial for fixed or unary $D$.

The original acyclic implications separate all $v+e+4$ nonzero variables by closed assignments. Copy cycles collapse each variable's copies to one component. The two controls are forced and any zero parity block contributes no change. Thus $t=v+e+4$ with at most six distinct nonzero signed vectors, for vertex, edge, two padding weights, gate and independent switch. The [four-switch example](GROUPS.md) shows why identical numbers alone do not suffice to merge components.
