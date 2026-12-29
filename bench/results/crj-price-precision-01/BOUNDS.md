# Why the exponents stop at $d$ and $d-1$

In the [rooted game](README.md) assume $d\ge2$. The argument uses two facts about complete deliveries. First, the all-forward and all-reverse plans are both feasible and their delivery counts sum to $B$, so $b_d\le B/2$. Second, among $d$ owners of a single cell at most one starts at its list. Every other owner delivers at least a first neighbor, its initial list end and the shared cell. Thus $B\ge3d-2\ge2d$.

## The simplex of cost vectors

Write $A_{ij}=\min(i,j)$ and $H=A^{-1}$. The unit lower triangular matrix of ones on and below the diagonal times its transpose gives $A$, so $\det A=1$. For a nondecreasing concave vector $c$ with $c_0=0$, let $s_i=c_i-c_{i-1}$ and $s_{d+1}=0$. Then
$$
(Hc)_j=s_j-s_{j+1},\qquad
 c=\sum_{j=1}^d j(s_j-s_{j+1})\,\frac{A_{\cdot j}}j,
 \qquad \sum_j j(s_j-s_{j+1})=c_d .
$$
In particular $H$ is integral. In the basis $A_{\cdot j}/j$ the coordinates are nonnegative with sum at most $B$ for every plan and at most $B/2$ for the floors $b$. Indeed each plan curve is concave, and the lower envelope is concave by intersection of hypographs.

Consider columns formed by differences of several plan vectors from one common plan, and optionally a floor column. In these basis coordinates divide the differences by $B$ and the floor by $B/2$. **Every square minor has absolute value at most one.** The determinant is affine in each underlying point, including the common plan because terms with two copies vanish. A maximum of its absolute value occurs at simplex vertices. The resulting columns are zeros, signed coordinate vectors or differences of coordinate vectors. Expand along a column with at most one nonzero entry and induct. If no such column exists, the row sum is zero.

## A shortest table for some optimum

Take a vertex of the nonempty compact optimal face of the probability program. Let $s$ probabilities be positive. Set the rest to zero and eliminate one positive probability by normalization. The remaining $s-1$ probabilities and $v$ require $s$ independent tight cap equations. Thus $s\le d$. The columns are plan differences and $-b$, on the selected indices $I=\{k_1<\dots<k_s\}$.

Apply the same simplex argument directly to these indices. Put $k_0=0$ and take slopes across the gaps. The new basis has entries $\min(k_i,k_j)/k_j$ and determinant
$$
J(I)=\prod_i\frac{k_i-k_{i-1}}{k_i}
$$
by taking adjacent row differences. Inserting an index $j$ between $a$ and $b$ decreases this product by the factor $j(1/(j-a)+1/(b-j))\le2(d-1)$. This includes insertion after zero. Appending costs $j/(j-a)\le d$. The complete product is $1/d!$, so $J(I)\le[2(d-1)]^{d-s}/d!$.

The selected integer system has an integer right-hand side from the eliminated plan. Cramer's rule bounds a common probability denominator by its absolute determinant, giving
$$
 D\le B^{s-1}(B/2)J(I)\le B^d/(2d!).
$$
Only selected tight rows were used. Enforcing equality on slack rows could change the solution.

## A shortest table for a rational optimal mean

Let $y$ have denominator $q$. Every representation of $y$ uses minimizers of the same [supporting price](README.md#prices-and-equality) $w\ne0$. Eliminate affine dependencies while keeping probabilities nonnegative. This leaves $p+1$ plans with $p$ independent differences in a matrix $\Delta$, where $p\le d-1$ since $w^T\Delta=0$.

Rows $2,\ldots,d$ of $H\Delta$ still have rank $p$. Otherwise a nonzero combination of the differences would be a multiple of $A_{\cdot1}=\mathbf 1$, impossible since $w^T\mathbf 1>0$. Choose $p$ independent rows $J$ there. The system $H\Delta x=H(y-c)$, with $c$ the common plan, has a right-hand side of denominator dividing $q$. The minor estimate, with row $j$ scaled by $j$, yields
$$
 D(y)\le q\,|\det(H\Delta)_J|
 \le \frac{q B^p}{\prod_{j\in J}j}
 \le \frac{qB^p}{(p+1)!}.
$$
For $p\le d-2$ this is at most $qB^{d-1}/(2d!)$ since $2d!/(p+1)!\le2d^{d-1-p}\le B^{d-1-p}$. Rank zero simply gives one plan.

For $p=d-1$, the projected determinant in absolute value equals $|\det[\Delta,\mathbf1]|$ by applying $H$. The signed maximal minors of $\Delta$ form a nonzero normal. Up to sign, write it as $g\nu$, where $g$ is their gcd and $\nu$ is a primitive nonnegative integer vector parallel to $w$. Expansion along the ones column gives
$$
 g\|\nu\|_1=|\det[\Delta,\mathbf1]|\le B^{d-1}/d!.
$$
Solving the original difference system on **any** nonzero maximal minor gives the same unique probabilities on this support. Their denominator divides $q$ times each such minor, hence divides $qg$. Therefore
$$
 D(y)\le qg\le \frac{qB^{d-1}}{d!\,\|\nu\|_1}.
$$
A supporting price with a single positive coordinate certifies value one by the definition of its floor. At value one every draw attains every floor, giving $D(y)=1$. Otherwise $\|\nu\|_1\ge2$. In all cases $D(y)\le qB^{d-1}/(2d!)$.

The divisibility by $qg$ concerns the particular reduced-support witness. The minimum across all witnesses need not divide an arbitrary witness size. Since $q\mid D(y)$, the factor multiplying $q$ in the universal bound may be rounded down.
