# A finite bracket for a whole role alphabet

Use the [occupancy notation](occupancy.md) with natural logs.
Let $C(U,\mathbf k)$ count tuples of labelled subsets of a
$U$-element universe, of prescribed sizes $k_i$, with full union.
Use the exact boundary cases there. In the interior, choose any
order ending in a largest size, and write

$$
 1\le k_i<U,\quad k=k_p=\max_i k_i,\quad
 S=\sum_{i=1}^p k_i>U,\quad \ell=S-U.
$$

Keep the same log capacity

$$
 L=\inf_{\mathbf x>0}\ln
 \frac{\left(\prod_i(1+x_i)-1\right)^U}{\prod_i x_i^{k_i}}.
$$

For each $i$ put $s_i=U-k_i$, $r_i=k_i$ except that
$r_p=\min(k,\ell)$, and $v_i=r_i s_i/(r_i+s_i)$.
All these numbers are positive. The following bounds are
independent of the numerical method used to enclose $L$.

$$
 L-\frac12\sum_i\ln(8v_i)
 \ \le\ \ln C(U,\mathbf k)\
 \le\ L-\frac12\sum_i\ln(2e v_i)+\ln(U/k).
$$

The width is at most $p\ln(4/e)/2+\ln p$, or less than
$0.279p+\log_2 p$ bits. Here $U/k<p$ since $S>U$.
The same calculation also gives a stronger lower endpoint
using the binomial atoms below.

The two sides use different tilts. For the lower endpoint,
optimize one variable at a time after the previous coefficient
extractions. For the upper endpoint hold the **original** optimal
tilt throughout and bound successive conditional probabilities.

## Elementary estimates for sums of independent indicators

For integers $t\ge1$ and $j\ge0$ define

$$
 G_t=\frac{t!\,e^t}{t^{t+1/2}},\qquad
 H_j=\frac{(j+1/2)^{j+1/2}e^{-j-1/2}}{j!}.
$$

The sequence $G_t$ decreases and is log-convex. Indeed its log
increment $1-(t+1/2)\ln(1+1/t)$ is negative by integrating
$1/x$ on $[t,t+1]$ and using the midpoint lower bound. Its
derivative as a function of $t$ is positive by the trapezoid
upper bound on the same integral. The log increment of $H_j$
is the integral of $\ln x$ on $[j+1/2,j+3/2]$ minus
$\ln(j+1)$, which is nonpositive by concavity. Finally
$G_t H_t=(1+1/(2t))^{t+1/2}e^{-1/2}>1$, using
$\ln(1+x)>x/(1+x)$ for $x>0$.

### Upper mass with a failure floor

If each success probability is at most $1-\delta$, where
$0<\delta\le1$, then the sum $X$ satisfies, at every integer
$r\ge1$,

$$
 \Pr[X=r]\le\frac1{\sqrt{2e r\delta}}.
$$

For $\delta=1$ this is immediate. Otherwise realize each
indicator as an independent Bernoulli draw of probability
$1-\delta$, gated by its own independent eligibility draw
of probability equal to the desired success probability divided
by $1-\delta$. Given the gates the law is binomial on the
$m$ eligible trials. When $m<r$ the atom vanishes.

For $m\ge r$, maximize the expression below over $q\in[0,1]$.
Differentiation gives $q=r/(m+1/2)$, whence

$$
 \max_q\sqrt{r(1-q)}{m\choose r}q^r(1-q)^{m-r}
 =\frac{H_{m-r}}{G_r H_m}\le H_0=\frac1{\sqrt{2e}}.
$$

Use $q=1-\delta$ and average over gates. The constant cannot
be reduced for all such laws. Take $m=r$ and the maximizing
$q$, then let $r$ grow. Interchanging successes and failures
gives the same result with a success floor and a target number
of failures. No mean assumption enters this estimate.

### Lower mass at an integer mean

Take $r+s$ independent indicators with probabilities summing to
$r$, where $r,s$ are positive integers. Then

$$
 \Pr[X=r]\ge B(r,s)
 ={r+s\choose r}\left(\frac{r}{r+s}\right)^r
                  \left(\frac{s}{r+s}\right)^s
 \ge \frac1{\sqrt{8rs/(r+s)}}.
$$

Among the minimizing probability vectors on this compact set
choose one with the most coordinates equal to zero or one.
For a pair of remaining probabilities with fixed sum, the atom
is affine in their product by conditioning on the other trials.
For unequal interior probabilities the product is strictly
between its minimum (a boundary coordinate) and its maximum
(equal coordinates). A nonconstant affine price improves toward
an endpoint. A constant one allows one more boundary coordinate.
Thus all remaining probabilities are equal.

The resulting atom is either one or $B(r',s')$ with
$1\le r'\le r$, $1\le s'\le s$. The binomial price $B$
decreases in both arguments. For example the ratio on increasing
$r$ by one is $(1+1/r)^r/(1+1/(r+s))^{r+s}\le1$.
Finally $B(r,s)\sqrt{rs/(r+s)}=G_{r+s}/(G_r G_s)$ increases
in both arguments by log-convexity. At $r=s=1$ it is $1/\sqrt8$.

## Coefficient extraction

Start with $P(y)=(y-1)^U$. At every stage apply this outer
polynomial to the product of the unprocessed $1+x_i$.
Extracting $x_i^{k_i}$ leaves the next outer polynomial

$$
 P_{\rm next}(y)=y^{k_i}P^{(k_i)}(y)/k_i!.
$$

Degree stays $U$ and all roots stay in $[0,1]$ by Rolle's
theorem with multiplicities. All coefficients of the
multivariate polynomial remain nonnegative. The requested
coefficient is positive, as one can cycle through the $U$
labels, taking $k_i$ consecutive ones for each set.

Fix positive values for all later variables, put
$y=\prod_{j>i}(1+x_j)$, and let $\lambda$ range over the
$U$ roots of the current $P$. Tilt the current variable by
$x_i>0$. The normalized coefficients of $P(y(1+x_i z))$
in $z$ have the law of a sum of $U$ independent indicators.
Indeed each factor after normalization is a probability
generating function with success probability

$$
 \frac{x_i}{1+x_i-\lambda/y}.
$$

### Lower bound

For each extraction choose the current tilt giving mean $k_i$.
This is possible since the mean rises continuously from the
number of forced successes to $U$. For $i<p$ we have $y>1$
and no forced successes. Before the last extraction the root
at one has multiplicity $\max(0,U-\sum_{i<p}k_i)$.
Each derivative reduces a positive multiplicity by its order,
down to zero. Once gone the largest root is below one and
cannot return. Thus the last extraction, with $y=1$, has
$k-r_p$ forced successes. Removing them, the mean is $r_p$
among $r_p+s_p$ trials.

The lower atom estimate therefore applies with $r_i,s_i$.
At this tilt the coefficient in the current variable equals
the unnormalized value divided by $x_i^{k_i}$, times the
target atom. It is at least the infimum of that quotient
times $B(r_i,s_i)$. Divide by the remaining monomial and
take the infimum over the later variables. The factor $B$
is independent of them. Iterating gives

$$
 \ln C\ge L+\sum_i\ln B(r_i,s_i)
       \ge L-\tfrac12\sum_i\ln(8v_i).
$$

### Upper bound at the joint optimum

Use the [shared tilt](occupancy.md#counting-support-tuples-by-a-one-dimensional-tilt)
with

$$
 D=1-\prod_i(1-Dk_i/U)>0,\qquad
 p_i=\frac{x_i}{1+x_i}=\frac{D k_i}{U},
 \qquad D_i=1-\prod_{j\ge i}(1-p_j).
$$

In particular $D_1=D$ and $D_p=p_p$.
At this fixed tilt, $C e^{-L}$ is the probability of all
prescribed exponents. The chain rule expresses it as a product
of successive probabilities given all earlier exponents.

Conditioning here is exactly the preceding coefficient
extractions. By the root formula the conditional indicator
probabilities are between $p_i$ and $p_i/D_i$. For $i<p$ the
failure floor $\delta_i=1-p_i/D_i$ therefore satisfies

$$
 k_i\delta_i=k_i(1-p_i)\frac{D_{i+1}}{D_i}
 \ge v_i\frac{D_{i+1}}{D_i}.
$$

The product of these last ratios is $p_p/D=k/U$.
For the final atom use the success floor $p_p$ and target
$U-k$ failures. Write $s=U-k$. The fixed-point equation gives

$$
 1+\frac{D s}{U(1-D)}
 =\frac{1-p_p}{1-D}
 =\prod_{i<p}(1-p_i)^{-1}
 \ge 1+\frac{D(s+\ell)}{U}.
$$

Consequently $D\ge\ell/(s+\ell)$ and

$$
 s p_p\ge \frac{k}{U}\frac{s\ell}{s+\ell}
        \ge \frac{k}{U}v_p .
$$

Multiplying the upper atom bounds yields
$C e^{-L}\le (U/k)\prod_i(2e v_i)^{-1/2}$, proving the claim.

### Numerical use

Given an enclosure of $L$, all further logarithms in the
main display use integers. Write
$\ln v_i=\ln r_i+\ln s_i-\ln(r_i+s_i)$ and
$\ln(2e)=\ln 2+1$. Compute the common correction once and
round outward when halving. Take one largest size as the
last one even if several tie. No sorted copy is necessary.
This calculation uses linear work in the number of predicates
after the capacity calculation.

### Integer verification

```sh
python3 -W error -B -m unittest test_atoms
```

[The checks](test_atoms.py) compare the formulas with exact
inclusion-exclusion on 7,498 interior size profiles through
$U=11$, using two to five sets, and eight larger controls.
Bracket the positive root by binary rationals. For two sets
take the exact root $U\ell/(k_1 k_2)$. At the root use

$$
 \exp L=\frac{U^{pU}}{D^\ell\prod_i k_i^{k_i}(U-k_iD)^{U-k_i}}
$$

to get a rational enclosure by evaluating the opposing factors
at opposite endpoints. Compare even the larger capacity against
the lower atom estimates and the smaller capacity against the
upper one. Use $87/32>e$ in upper-mass checks. This rational
inequality follows by summing through $1/5!$ then bounding
the remaining series by $(1/6!)/(1-1/7)$. Separate checks
cover all 8,256 pairs $1\le r\le m\le128$ in the scaled binomial
maximum and 6,400 lower binomial constants.

Two dense cases defeated an initial 32-bit verification grid
for the stronger lower endpoint, where the exact count and
the checked estimate are very close. The tests preserve these
inconclusive intervals at $U=11$ with five size-ten sets and
$U=64$ with sixteen size-63 sets. Repeating with 64 and 256
fractional bits respectively certifies both. No floating-point
tolerance enters any comparison.
