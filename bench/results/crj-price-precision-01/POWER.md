# The two extreme orders with fewer requests

For each fixed $d\ge2$ the [path examples](PATH.md) can be replaced at the endpoints by degree-three trees with $d(d-1)$ roots per direction and $d(d-1)$ matched negative requests. One family has $D=\Theta_d(B^d)$. Another has an integral optimal mean and $D=\Theta_d(B^{d-1})$. The path and tree constants differ.

Use $m=d-1$ blocks. Each has a forward tree and a reverse tree with $d$ roots. We first analyze the two whole-side choices per block, which suffice under all $d^2$ requests in each block. The matching proof below preserves these cost choices under the supporting price.

For a vector $C$ the histogram $h=A^{-1} C$, $A_{ij}=\min(i,j)$, comes from successive differences as in [the simplex proof](BOUNDS.md). Use the [merge trees](FIXED.md) when $h_1$ is even and at least $2d$, intermediate entries positive even, and $h_d$ positive odd. Each root has a private path of at least two events. Join all components with a directed spine on $2m$ additional vertices. For each block use an arc from one distinct spine vertex into a forward seed and another from a reverse seed into the next vertex. This gives an orientation of a simple tree of degree at most three. The spine is invisible to the searches. Throughout, $B$ is the sum of the last coordinates of **both** sides across all blocks.

## Two caps

| Family | Parameter | Forward $F$ | Reverse $R$ | Price | Reverse probability |
|---|---|---|---|---|---|
| General | $t\ge1$ | $(12t+5,18t+6)$ | $(14t+5,16t+4)$ | $(t+1,t)$ | $\frac{(t+1)(12t+5)}{t(16t+4)+(t+1)(12t+5)}$ |
| Integral | odd $t\ge23$ | $(22t+11,43t-11)$ | $(32t+11,33t-11)$ | $(1,1)$ | $\frac{2t+1}{5t}$ |

The general histograms are $(6t+4,6t+1)$ and $(12t+6,2t-1)$. The integral histograms are $(t+33,21t-22)$ and $(31t+33,t-22)$. Both prices tie the two sides and the probabilities equalize the two ratios against floors $(F_1,R_2)$. Each probability is strictly between zero and one, forcing support two. Thus $D$ is the reduced probability denominator. It is quadratic in the general case since no numerator factor is proportional to a factor of $t(16t+4)$. The coordinate changes $(2t,-2t-2)$ have gcd two, so here $q$ is also quadratic. In the second case $D=5t/\gcd(5,2t+1)$ and the mean is $b+(4t+2,6t-2)$, integral.

## At least three caps

Let $t$ be even and $t\ge4d^2$. Start with a length-$d$ histogram $g=(0,2d+2,\ldots,2d+2,2d+3)$. For any vector $a$ put $T=\sum a_j$ and $z_i=d a_i-\sum_{j\le m}a_j$ for $i\le m$. Compute $T_0,z_i^0$ this way from $a^0=Ag$. Use
$$
 H=2\max(T_0,m z_m^0),\quad a=A(g+He_1),\quad M=2T+1.
$$
Then $z_i=H+z_i^0>0$ since $z_i^0\ge -T_0$. Also $m z_i/T\le(mH+H/2)/(dH)=1-1/(2d)$.

Use offsets $r_i=i+1$ for $i<m$, $r_m=m^2+1$, and put
$$
 s_i=2(t+r_i),\quad S=\sum_i s_i=2mt+S_0,\quad S_0=m(3m+1),\quad
 u=\sum_{j\le m}e_j,\quad v_i=e_i+u-d e_d.
$$
The two families have the following vectors in block $i$.

| Family | Forward $F_i$ | Reverse $R_i$ |
|---|---|---|
| General | $(t+1)a+2dt e_d$ | $F_i+s_i v_i$ |
| Integral | $M(t+1)a+dT s_i e_d$ | $F_i+T s_i v_i$ |

The base multiplier is odd and all corrections are even. For the general forward side, $A^{-1}e_d=e_d-e_{d-1}$ transfers $2dt$ cells from multiplicity $d-1$ to $d$. For reverse the correction to $(t+1)a$ is $s_i(e_i+u)-2dr_i e_d$. Use $A^{-1}u=e_1+e_{d-1}-e_d$ and the lower bound $-1$ on each entry of $A^{-1}e_i$. Each reverse histogram entry is at least
$$
 (2d+2)(t+1)-4(t+r_i)-2dr_i>2d
$$
using $r_i\le d^2$. In the integral family no decrease exceeds $dT s_i$, while the base entries are at least $(2d+2)M(t+1)$ and $s_i\le5t/2$. This proves the parity and positivity conditions and gives $B=\Theta_d(t)$. Below the stated range, even feasibility may fail. At $d=3,t=2$ the last general reverse side has a final count of $-31$.

## Mean and periods

All switches have coordinate sum zero. The all-ones price ties the whole-side corners. Every switch increases the first $m$ charges and decreases the last, so the forward origin is the floor vector plus the total delivery saving in the final coordinate. The price bound $v$ and reverse probabilities $\alpha_i$ follow by setting the mean equal to $vb$.

| Family | Floors $b$ | $Q=\sum b_k$ | $v-1$ | $\alpha_i$ |
|---|---|---|---|---|
| General | $m(t+1)a-dS_0e_d$ | $m(t+1)T-dS_0$ | $dS/Q$ | $mS(t+1)z_i/(Q s_i)$ |
| Integral | $mM(t+1)a$ | $mM(t+1)T$ | $dTS/Q$ | $S z_i/(T s_i)$ |

Indeed the functional $x\mapsto d x_i-\sum_{j\le m}x_j$ takes value $d$ on $v_i$ and vanishes on the other columns. Along with the sum this proves all equations. The integral mean is $b+dSa$. For the general probabilities put $\delta=dS_0/(mT)\in(0,1)$, using $T\ge2dT_0$ and $T_0\ge2d+3$. Then
$$
0<\alpha_i=\frac{m z_i}T\frac{t+(3m+1)/2}{t+r_i}
               \frac{t+1}{t+1-\delta}
\le(1-1/(2d))(1+3d/(2t))<1.
$$
The integral probabilities omit the final factor and are also interior.

Thus $D$ is the least common denominator of the **marginals**, minimizing over joint laws by [threshold coupling](README.md#prices-and-equality). The $s_i$ have distinct roots $-r_i$. The root of $S$ lies strictly between $-r_m$ and $-m$. The general $Q$ has root $-1+\delta\in(-1,0)$. The remaining nonconstant numerator factor has root $-1$. Nonproportional affine factors have bounded gcd by their coefficient determinant. Hence the general joint denominator has order $t^{m+1}$ and the integral one order $t^m$. The general mean denominator is $\Theta_d(t)$ by its first coordinate.
For a separate coordinate test let $g_j$ be the gcd of the changes in row $j$ and $o$ the all-forward origin. The least positive integer $n$ satisfying $g_j\mid n(y-o)_j$ for every $j$ is the least common denominator of $(y-o)_j/g_j$. This is the column `scalar_d` in [the table](power.tsv). Since all entries of $v_i$ are bounded nonzero integers and the $s_i$ have pairwise bounded gcds, each $g_j$ stays bounded for $d\ge3$. The separate tests impose at most a bounded multiple of $q$.

For $d\ge3$ the minimum support is $d$ for all sufficiently large admissible parameters. Otherwise the [rank bound](BOUNDS.md) for the unique optimal mean on at most $d-1$ plans would give $D(y)=O_d(qB^{d-2})$, contradicting $D(y)=D=\Theta_d(qB^{d-1})$. Thresholds attain support at most $d$.

**A joint law can need more slots.** At $d=3,t=36$ in the integral family the marginals are $4029/6707$ and $20145/28946$. Their least common denominator is 549,974. Independent choices require 194,140,822 slots. The mass of corner 11 can range between $\max(0,\alpha_1+\alpha_2-1)$ and $\min(\alpha_1,\alpha_2)$. This interval has positive length. Rational choices can have unbounded denominators and irrational choices cannot be realized by any finite table, all at the same mean.

## Keeping only matched pairs

Match equal root indices in each block. Let $f_h,r_h'$ count multiplicity-$h$ cells in its forward and reverse trees. Write $p_j,p'_j$ for private lengths. For $d\ge3$ let $s=s_i$ or $T s_i$ according to the family. We have $f_1\ge d(2s+2)$ and $f_d>(d+2)s$ by $H\ge2d(2d+3)$ and $s_i\le5t/2$. Split $f_1$ into even $p_j\ge2s+2$ and set
$$
 p'_j=p_j-s-\sum_{h=\max(2,j)}^d(r'_h-f_h).
$$
Each reverse root saves $s$ deliveries, so the total of $p'_j$ is $r'_1$. For $h\ge2$ the difference $(r'_h-f_h)/s$ equals
$$
 (A^{-1}e_i)_h+(d+1)(\mathbf1_{h=d-1}-\mathbf1_{h=d}).
$$
Every tail from $h\ge2$ sums to at most one by the second-difference formula. Thus $p'_j\ge p_j-2s\ge2$ and the lengths are even.

Trim to one exhausted endpoint per pair. Let $b_h'$ count reverse choices among the first $h$ pairs, and $g_h=(b_h'-k)_+$, $g_0=0$. In a proper mix $0<b_d'<d$, so all reverse strictly beats its deliveries. At $k<d$ subtract uncapped excess occurrences from deliveries. The mixed cost minus the forward cost is
$$
 -s b'_d+\sum_{h=2}^d f_h[(h-k)_+-(h-b'_h-k)_+-(b'_h-k)_+]
 -\sum_{h=2}^d(r'_h-f_h)g_h.
$$
The brackets are nonnegative and the last at least one. Since $g_1=0$ and increments are zero or one, the last sum divided by $s$ is $2g_i-g_{i-1}-g_{i+1}+(d+1)(g_{d-1}-g_d)\le1$. Hence the excess is at least $f_d-ds>2s$, strictly above the reverse premium at every such cap.

For $d=2$ choose positive even $p_j$ totaling $f_1$. Split the delivery saving into even $\sigma_1,\sigma_2$ by rounding half down and up to even integers. Use $p'_j=p_j+f_2-r'_2-\sigma_j$, positive even by the displayed histograms. A proper mix exceeds forward cap one by $f_2-\sigma_j\ge5t-1>2t$ in the general case, or at least $16t-23>10t$ in the integral case. It also loses to all reverse on deliveries.

Thus all mixed choices are dominated and both floors and supporting choices survive. Private allocation matters. At $d=2,t=1$ in the general family, using $(8,2)$ forward and $(2,16)$ reverse instead lets the first reverse and second forward buy 12 deliveries, below the two whole-side totals of 24 and 20.
