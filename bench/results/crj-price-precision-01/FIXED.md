# A fixed tree can require arbitrarily many slots for different means

Three effective caps are necessary and sufficient. With one cap the only optimal mean is its floor. With two caps the value is one, which forces both floors, or the [supporting price](README.md#prices-and-equality) must have two positive coefficients. In the latter case both mean inequalities are tight. Either way the mean is unique and rational by finite linear programming. Joint laws can still differ.

With three caps one tree already realizes **every positive mean denominator** $q$.

| Tree | $B$ | Floors $b$ | Optimal ratio | All optimal means | $D$ |
|---|---:|---|---|---|---:|
| 29 vertices | 86 | $(26,38,42)$ | $35/34$ | $(455/17,38+2\beta,735/17)$ for $0\le\beta\le19/34$ | 34 |
| 43 vertices | 158 | $(38,62,76)$ | $20/19$ | $(40,62+2\beta,80)$ for $0\le\beta\le1$ | 3 |

On the second tree $\beta=1/(2q)$ gives $D(y)=\operatorname{lcm}(3,2q)$. The integral means at $\beta=0$ and $1/2$ need three and six slots respectively. Any irrational $\beta$ in range gives a mean with no finite table.

## Two blocks in every dimension $d\ge3$

Use two complete $d\times d$ blocks of negative requests, each with one forward and one reverse tree. Omitting any forward exhaustion requires all reverse exhaustions in that block. Start with the forward histograms $f,g$ of numbers of distinct addresses at each owner multiplicity. Use $s=2$ for the first family and $s=6$ for the second.

* Set $g_1=2d+2$, $g_d=3$, and every other $g_j=2$, except $g_3=4$ when $d>3$.
* For $s=2$, take $f_1=2d$, $f_2=4$, $f_d=3$, with every remaining entry two.
* For $s=6$, take $f_d=17$, $f_2=2$ at $d=3$ or eight otherwise, and the remaining entries at indices $3,\ldots,d-1$ equal to two. Put
$$
 f_1=\sum_{j=3}^d(j-2)(f_j+g_j)-6-g_1
     =2d^2+8d-36+2\mathbf1_{d>3}.
$$

The reverse histograms are
$$
 f+2s e_1-s e_2+s e_{d-1}-s e_d,\qquad g-2e_1+4e_2-2e_3.
$$
At $d=3$ the two middle changes in the first histogram cancel. All four histograms $h$ have even $h_1\ge2d$, positive even intermediate entries and positive odd $h_d$.

Give the $d$ roots private paths of $h_1-2(d-1),2,\ldots,2$ events, each consuming half as many arcs. Merge the first two paths and then add one root at a time. Place $h_j/2$ arcs between merges of $j$ and $j+1$ roots. From the last merge use $(h_d-1)/2$ arcs to the terminal vertex. A nonterminal list delivers a neighbor and an end. The terminal delivers an end. Reverse all arcs for reverse search trees.

Connect the four components by arcs from $R_1[1]$ to $F_1[1]$, $R_1[2]$ to $F_2[1]$, and $R_2[1]$ to $F_2[2]$, numbering roots from one. No designated search uses a connector. The result is an orientation of a simple tree of maximum degree three. Each component has $(1+\sum_j h_j)/2$ vertices and contributes $\sum_j jh_j$ deliveries to $B$.

## Price and attainable denominators

Multiplying histograms by $A_{ij}=\min(i,j)$ gives two switches $s(e_1-e_d)$ and $2e_2$. With all-forward origin $o$, put $b=o-s e_d$ and $T=b_1+b_d$. The price $e_1+e_d$ has strictly positive increments as a cell charge $m+\mathbf1_{m>0}$, although intermediate cap coefficients vanish. Its minimum $T+s$ is attained exactly by the four whole-side choices. Extra purchases strictly increase the price.

The reverse marginals $\alpha,\beta$ attain the lower bound $1+s/T$ exactly for
$$
 \alpha=b_1/T,\qquad 0\le\beta\le\min(1,s b_2/(2T)).
$$
The two paid coordinates force $\alpha$. Only cap two constrains $\beta$. These marginals can be read from the mean and realized by common thresholds. Writing $h=\operatorname{den}\alpha$ gives $D=h$ and $D(y)=\operatorname{lcm}(h,\operatorname{den}\beta)$ for rational targets.

* At $s=2$ we have $q=D(y)/\gcd(2,D(y))$ since both switches scale marginals by two. All attainable $q$ are multiples of $\gamma=h/\gcd(h,2)$. Every such multiple works by taking $\beta=1/(2q)\le b_1/T\le b_2/T$, since $\gamma=T/\gcd(T,2b_1)$. This choice needs $2q$ slots. At $d=3$ the 29-vertex tree has $h=34$, so exactly the multiples of 17 occur and every such mean needs $2q$ slots.
* At $s=6$ the formula for $f_1$ gives $o_d-2o_1=6$. Thus $b_d=2b_1$, $\alpha=1/3$ and any $\beta\in[0,1]$ works. Only the second mean coordinate can be fractional. With $2\beta=n/q$ in lowest terms,
$$
 D(y)=\operatorname{lcm}\left(3,\frac{2q}{\gcd(2,n)}\right).
$$
Taking $n=1$ supplies every $q$. For odd $q$, taking $n=2$ halves that table size. This shows the necessity of the factor $q$ even at fixed $B$.

## The same conclusions with $2d$ matched requests

Use only the diagonal pairs. In the first reverse tree move $s$ private events from root one to root two and another $s$ from one to $d$. In the second move two private events from root two to three. Root two there starts at the first merge and still has a nonempty searched list. The connectors are unchanged and the roots remain distinct. These changes preserve histograms and vertex counts.

For comparison the original allocation also works with the diagonal and two extra pairs $(F_1[d],R_1[1])$ and $(F_2[3],R_2[2])$. Trim to one exhausted endpoint per diagonal pair, retaining an endpoint covering the extra pair if present.

Here is a joint proof. Within one block let $a,r$ be its forward and reverse histograms, $p,p'$ the private lengths, $I_j$ the reverse choice, $u_h=\sum_{j\le h} I_j$ and $c_h=\min(k,u_h)$. Relative to the forward side, the excess at cap $k$ is
$$
\Delta_k=\sum_j(p'_j-p_j)I_j+\sum_{h=2}^d(r_h-a_h)c_h+
\sum_{h=2}^d a_h[\min(k,h-u_h)+c_h-\min(k,h)].
$$
The brackets are nonnegative. In a proper mix the last bracket is at least one for $k<d$.

For block one the first two sums give $s(P-c_2+c_{d-1}-c_d)$. In the matching $P=I_2+I_d$. In the original allocation $P=2I_1$ and the extra pair forces $I_d\le I_1$. The expression is at least $-s$ since $c_d-c_{d-1}\le I_d$ and $c_2\le I_1+I_2$. Thus $\Delta_d\ge-s$ and every intermediate $\Delta_k>0$ as $f_d>s$. At $k=1$ a negative expression in the matching requires $I_1=1,I_2=I_d=0$, adding another unit bracket at two. In the original case it requires $I_1=I_d=0$, adding one at $d-1$. Hence $\Delta_1>s$ since $f_d+2>2s$. A proper mix costs at least all reverse on each cap and strictly more at the supporting price.

For block two the first two sums are $4c_2-2c_3$ plus $-2u_2+2I_3$ in the matching, or $-2I_1$ with $I_3\le I_2$ in the original allocation. They are nonnegative at $k\ge2$ and at least $-2$ at $k=1$. The last shared count is three, so $\Delta_1>0$ for every proper mix. All forward dominates these mixes. This proves that both variants preserve all floors and the exact minimizing choices.
