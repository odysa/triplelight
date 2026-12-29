# Four possible plans and the cost of one missing corner

Use the [fair-bit model](README.md). Both constructions have two switchable blocks A, B and a fixed background. Every block demands the complete product of its forward and reverse roots. Feasibility requires one whole side of each block by exhaustion. Every extra purchase strictly increases the supporting price, which includes the linear charge. Consequently a minimizing plan has just the chosen sides. Bits record the reverse choices in A and B, in that order.

## One extra request

Start with the [14-demand family](../small/QUADRATIC.md), for even $j\ge4$ with $j\not\equiv2\pmod3$. Put $t=5j$. The four price-minimal workloads in signature order $00,10,01,11$ are $o,o+x,o+y,o+x+y$, where

$$
\begin{aligned}
 o&=(12t+24,24t+36,27t+39)+(a+b+c,a+2b+2c,a+2b+3c),\\
 (a,b,c)&=(3j+3,21j-39,36j+36),\\
 x&=(2t+1,-7t-2,-7t-5),\qquad y=(t+2,-2t-7,-5t-7).
\end{aligned}
$$

The coordinates are caps 1, 2 and 3, with all higher caps repeating the third. Both increments are orthogonal to $(7,1,1)$. Add one demand between a forward root of A and a reverse root of B. It requires A forward or B reverse on this face, forbidding exactly $10$. Both endpoints $00,11$ survive, so the cap minima $b=12(10j+2,16j+2,19j+5)$ are unchanged. The same price exposes the remaining signatures. The lattice is unchanged since $y$ and $x$ are still differences along $00,01,11$.

In either case the two reverse probabilities
$$
 D=25j^2-1,\qquad p=\frac{15j^2+j}{D},\qquad q=\frac{20j^2-3j-1}{D}
$$
satisfy $o+px+qy=(13/12)b$. The chain law has masses $1-q,q-p,p$. Equality in the supporting price bound forces the same means for every optimal law since the first two coordinates have determinant $3D$. Thus both games have ratio $13/12$ and least slot count $D$. Indeed $p$ is reduced since $15j+1$ differs from three times the odd factors $5j-1,5j+1$ by $4,-2$ and $j$ is coprime to both.

Direct substitution gives $9/16<p<10/16$ and $12/16<q<13/16$. The marginals are interior, unequal and noncomplementary, so no two signatures suffice. The first four digit pairs are $11,01,00,10$. Both marginals are non-dyadic by their odd denominators. The original game attains two mean bits by the digit criterion. Every three-plan optimum, including the unique optimum after the added request, needs at least $2+1/16$ mean bits. Otherwise only one prefix could remain unfinished at each depth through four, forcing all four signatures.

### Exact comparison at $j=4$

The 741-vertex graph gives $(p,q)=(244,307)/399$. Every minimum-slot law for 14 demands has counts $(z-152,244-z,307-z,z)$ for integers $152\le z\le244$. The two endpoints are also the only three-plan laws with arbitrary weights. For denominator 399 the unfinished-prefix counts in the [Knuth–Yao sum](README.md) repeat every 18 steps since $2^{18}\equiv1\bmod399$. Sum the first 18 terms and multiply by $2^{18}/(2^{18}-1)$.

| Constraint on the 14-demand law | Best counts in signature order | Least mean bits |
|---|---|---:|
| Three plans | $(92,0,63,244)$ | $639094/262143$ |
| Exactly 399 slots | $(54,38,101,206)$ | $526210/262143$ |
| Any optimal law | $(35848,24596,65987,135712)$ | $2$ |

The first row also describes the unique 15-demand optimum. The second follows from checking all 93 integers. In the last row the unique paired digits repeat after 18 positions and give reduced denominator $262143=657\cdot399$.

## A degree-three tree with a much larger bit-optimal denominator

Here **13 demands** suffice. For any integer $m\ge4$ set $n=m+1$ and
$$
 p=\frac{2^{m-1}}{2^m-1},\qquad q=\frac{2^{n-1}}{2^n-1},\qquad
 D=(2^m-1)(2^n-1),\qquad (u,v)=D(p,q).
$$

The odd factors are coprime as the second is twice the first plus one. The following table prescribes the charges of three disjoint demand products. Again all caps above three equal cap three.

| Block | Forward × reverse roots | Forward charge | Reverse charge |
| --- | --- | --- | --- |
| A | $2\times 1$ | $(9,14,14)$ | $11$ at all caps |
| B | $3\times 2$ | $(13,20,21)$ | $16$ at all caps |
| Background | $5\times 1$ | $H$ | $H_3+2$ at all caps |

Choose
$$
 b=(2u+3v,\ 3(D-u)+4(D-v),\ 3(D-u)+5(D-v)),\qquad H=b-(22,27,27).
$$

The two changes $x=(2,-3,-3)$ and $y=(3,-4,-5)$ preserve the supporting price $(3,1,1)$. The background is forced forward. Taking individual minima gives $b$, and probabilities $p,q$ of the reverse choices give expected costs $(1+1/D)b$. Thus $\mu=1+1/D$. The determinant of the first two coordinates is one, so every optimum has these marginals. The chain $00,10,11$ with masses $1-p,p-q,q$ attains the minimum slot count $D$ and minimum support three.

Every digit pair is legal and the costs are affine. The first coordinate has ones precisely at positions $1\bmod m$, the second at positions $1\bmod n$. Their joint ones therefore give the forced $11$ mass

$$
 \sum_{i\ge0} 2^{-1-imn}=\frac{2^{mn-1}}{2^{mn}-1}.
$$

The numerator is coprime to the denominator. All pairs repeat after $mn$ digits. Hence
$$
 L_*=2,\qquad D_{\mathrm{bits}}=2^{mn}-1,\qquad \log D_{\mathrm{bits}}=\Theta((\log D)^2).
$$
The slot count grows superpolynomially in graph size. Its binary encoding has length quadratic in $\log D$. A sampler can simply test the first-one position modulo $m,n$.

### Realizing the table

A path with $e$ arcs ending at a sink contributes $2e+1$ events. A path entering an existing tail contributes two private events per new arc, excluding events of that tail. Reverse paths are read backwards and use disjoint vertices.

* In A, two forward roots point into the same two-arc tail. They give four private and five shared events. The reverse path costs 11.
* In B, two roots point into a three-arc segment ending at a sink. The third points straight to that sink. Six events are private, six shared twice, one shared three times. The two reverse paths cost 3 and 13.
* In the background the necessary counts of cells of multiplicities one, two and three respectively are
$$
 a=2H_1-H_2=7u+10v-7D-17,\quad
 b'=2H_2-H_1-H_3=6D-5u-6v-5,\quad
 c=H_3-H_2=D-v .
$$
Here $a$ is even and at least 10, $b'$ is odd and at least 3, and $c$ is odd and positive. Use $D\ge465$, $1/2<q<p\le8/15$, $q\le16/31$, and even $u,v$. Two roots enter a tail of $b'-2$ events. Extend the first entering path by $(a-10)/2$ arcs. Another two roots enter one new vertex with a single arc to a tail of $c$ events. This supplies the two remaining pair-only events. The fifth root enters that tail directly. A reverse path of odd cost $H_3+2$ completes the block.

There are four forward components and four reverse components. Link them into an alternating undirected path of components, each new arc going from a queried reverse leaf to a queried forward leaf. Reusing one leaf per component gives maximum undirected degree three. These arcs are never inspected. They enter forward roots and leave reverse roots. No searches can meet. This yields an oriented tree on $27+(H_1+H_3+5)/2=\Theta(D)$ vertices. The first two blocks have 11 and 16 vertices respectively. The two forward background trees have $(H_1+2)/2$ vertices together, and the remaining reverse path has $(H_3+3)/2$. At $m=4$ the tree has 1,501 vertices, $D=465$ and $D_{\mathrm{bits}}=1,048,575$.

The [checks](verify.py) generate both request variants at $j=4,6$ and trees at $m=4,5$. They compute owner sets by BFS and enumerate all whole-root covers in both adjacency orders. Beyond those cases they check arithmetic only.
