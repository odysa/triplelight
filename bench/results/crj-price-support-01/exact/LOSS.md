# What does a smaller menu cost?

Use the [matching construction and notation](PROOF.md), with either proof rule. Here $V_s$ is the best ratio with at most $s$ plans and $V$ is the exact optimum. The graph-to-split projection preserves all support limits. The calculations below are specific to these rows.

For the two extreme examples of compression we obtain
$$
 V_2-V\sim\frac{5}{196m^2},\qquad
 V_3-V\sim\frac{1}{18816m^4},\qquad
 V_{m-1}-V=\Theta(m^{-9}).
$$
The last separation can be smaller than floating-point resolution. [verify.py](verify.py) uses exact fractions for every comparison.

## Two plans

Assume $m\ge3$. Without split $m$, the excess over one at cap $m-1$ is at least $t/b_{m-1}>U/b_m$, worse than split $m$ alone. So keep split $m$ and choose a partner $j<m$. Write
$$
 a_j=\max_{k<m}D_j(k)/b_k,\qquad b=U/b_m,\qquad c_j=2(m-j-1)/b_m.
$$
Putting probability $p$ on $j$ gives excess $\max(p a_j,b-p(b-c_j))$. Since $a_j>b>c_j$, the best choice is $p=b/(a_j+b-c_j)$.

Only two partners need testing. For $j=m-1$ we have $D_j(k)=t$ at all $k<m$. Any $2\le j\le m-2$ has $D_j(m-2)=t+2(m-j-1)+f_{m-1}>3t$, with $b_{m-2}<2b_1$. Thus its $a_j$ is larger than $a_{m-1}$ and so is its $c_j$. Finally $D_1(k)=10m-3+4m(k-1)$ up to $m-1$. Its ratio increases there because the numerator steps by $4m$ and stays below $5m^2$, while the denominator exceeds $20m^3$ and steps by less than $10m^2$. Therefore
$$
 V_2=1+\min_{j\in\{1,m-1\}}\frac{b a_j}{a_j+b-c_j},\qquad
 a_1=\frac{t+2(m-2)}{b_{m-1}},\quad a_{m-1}=\frac{t}{b_1}.
$$

## Three plans

Keep splits $1,m-1,m$. Up to cap $m-1$ their excess costs above split $m$ are affine. Match the first, penultimate and last floors with one common factor. Define
$$
 X=(8m+1)/4,\quad Y=\frac{b_1-(10m-3)X}{t},\qquad
 z=\frac{U}{b_m+(U-2(m-2))X+UY}.
$$
Take probabilities $(zX,zY,1-z(X+Y))$. They are positive by $b_1>(10m-3)X$ and $b_m>2(m-2)X$. The first two matches use $b_{m-1}-b_1=(m-2)(8m^2+m)$. The last gives the formula for $z$.

For $k<m$, the floor minus the chord from $1$ to $m-1$ equals $(k-1)(m-1-k)$ because its increments are $f_k=G-2k$. Thus the residual of the candidate, meaning expected cost minus $(1+z)b_k$, is
$$
 -z(k-1)(m-1-k)\quad(k<m),\qquad 0\quad(k=m).
$$
Its ratio is $1+z$. Summing with the exposing weights from the proof gives
$$
 1+z-V=\frac{z E}{B},\qquad
 E=\sum_{k<m}w_k(k-1)(m-1-k)
   =\frac{(m-2)((m-2)^2-1)}{3d}<\frac1{48}.
$$

**Why this is the best triple.** At $m=3$ the candidate is already exact. For $m\ge4$ suppose a lottery has ratio at most $1+z$. Project every plan onto a canonical split, which can only lower its cap costs. In what follows the law and the residuals refer to those projected rows. Write $p_j$ for its mass on split $j$, $I=\sum_{j=2}^{m-2}p_j$, and $R_k$ for its residual against $1+z$. The weighted mean of the residual is always $-zE$ since all rows have the same price. Hence
$$
 -zE/w_k\le R_k\le0.
$$
The last two increments give
$$
 f_m p_m-(1+z)t=R_m-R_{m-1}\ge-zE/w_m,
$$
$$
 4m p_1-f_{m-1}(z+I)=R_{m-1}-R_{m-2}\ge-zE/w_{m-1}.
$$
Since $w_m>1/2$ and $w_{m-1}>1/8$, the first inequality forces $p_m>1/2$. The second forces $p_1>0$ and $I<4mp_1/f_{m-1}<1/(4m)$.

If $p_{m-1}=0$, the first-cap excess cost is at most $(10m-3)/2+t/(4m)<6m$. Yet it must be at least $z(b_1-E/w_1)>6m$. Indeed $z\ge V-1=Uh_m/B>1/(16m)$ by $B\le b_m<32m^3$, while $w_1>1/(3m)$ and $b_1-E/w_1>20m^3+16m^2$. This contradiction forces all three claimed splits.

With at most three plans only those splits remain. For any law on them, the residual below cap $m$ is the chord through its first and penultimate residuals minus $z(k-1)(m-1-k)$. If any of the three endpoint residuals were negative, the weighted mean would be strictly below $-zE$. Thus all three are tight and $V_3=1+z$.

For the asymptotics, let $a=18$ for direct proofs and $17$ with meetings. Then
$$
 b_1=20m^3+16m^2+am+1,\quad
 b_{m-1}=28m^3+m^2+(a-2)m+1,\quad b_m=b_{m-1}+t .
$$
Substitution gives $z=1/(14m)+1/(392m^2)+O(m^{-3})$. Partner one eventually wins the two-plan comparison since its leading excess is $1/(14m)$ against $1/(12m)$ for the other choice. Its next term is $11/(392m^2)$. Now $B\sim28m^3$ and $E\to1/48$, giving both fixed-menu gaps stated above.

## The first deletion

There is also a short exact calculation for deleting one split. Let $p$ be the unique optimal split law. For each cap $k$ form a residual direction $Z^{(k)}=b-(B/w_k)e_k$ using the full vector of floors $b$ and the $k$th coordinate vector $e_k$. Its weighted mean is zero. There is a unique signed mass change $a^{(k)}$ of sum zero producing that direction.

For clarity, fix $k$, put $u_i=Z^{(k)}_i-Z^{(k)}_{i-1}$ and let $q_i$ be the signed cumulative mass before split $i$. The cap increments give $-f_i q_i+g_i q_{i'}=u_i$ in the interior. Since $g_i g_{i'}-f_i f_{i'}=4d$,
$$
 q_1=q_{m+1}=0,\qquad q_m=-u_m/f_m,\qquad
 q_i=\frac{g_i u_{i'}+f_{i'}u_i}{4d}\quad(2\le i<m).
$$
Set $a_i^{(k)}=q_{i+1}-q_i$. The increments agree and both weighted means vanish, so the whole vector agrees. Then
$$
 V_{m-1}-V=\min_{k,j:\ a_j^{(k)}<0}\frac{-p_j}{a_j^{(k)}} .
$$
Indeed any lottery within additive error $\eta>0$ has nonnegative cap slack $s=(V+\eta)b-\mathbb E C$ with $w\cdot s=\eta B$. Its mass change divided by $\eta$ is therefore a convex combination of the $a^{(k)}$ with coefficients $w_k s_k/(\eta B)$. No coordinate can reach zero before the displayed minimum. Moving along a minimizing direction attains it with all other probabilities nonnegative.

For the order bound, $d=\Theta(m^3)$, $\min w_k=\Theta(m^{-3})$ and $B=\Theta(m^3)$ give $\max |Z_i^{(k)}|=O(m^6)$. The signed cumulative formula bounds each mass change by $O(m^5)$. The smallest probability is $\Theta(m^{-4})$ since $p_j=4(m-j)(V-1)/d$ for $2\le j\le m-2$ and the other three masses have positive limits. This gives the lower bound. At $m\ge6$ take $k=2$ and $j=m-2$. Substitution gives
$$
 a_{m-2}^{(2)}=8/d-B(g_{m-1}+g_{m-2})/8=-\Theta(m^5),
$$
and $p_{m-2}=8(V-1)/d$. This proves the matching upper order.
