# How many graphs have this predicate census?

A large relation with one edge per active subject may still describe
an arbitrary permutation. Conversely a predicate with all its
possible edges needs no bits to choose among them once the two sets
of active terms are known. Counting triples alone misses both cases.

This study bounds the bits needed for **reconstruction** at fixed
labelled role alphabets and predicate populations. There is no
time or query interface in the model. The [measurement](README.md)
collects the populations from the same SPO and POS feeds. We use
only the number of triples and distinct subjects and objects per
predicate. Even the measured maximum degrees are withheld.

```mermaid
flowchart LR
   subgraph Before
     N[Edge count per predicate] --> C[Choose arbitrary cells in global grid]
   end
   subgraph After
     P[Edge and support counts] --> L[Cover every subject label]
     P --> R[Cover every object label]
     P --> M[Fill local grids without empty rows or columns]
     L --> X[Multiply counts]
     R --> X
     M --> X
     X --> B[Bound log count in bits]
   end
```

## What must be represented?

Give both encoder and decoder the dictionary including role sets,
their order and all triples of counts $(n_p,a_p,b_p)$ as side
information. $U,V$ are global subject and object counts. An active
predicate has $n_p$ distinct edges between $a_p$ subjects and $b_p$
objects. Global roles must occur somewhere. Labels shared between
the two alphabets retain their identity. The model permits loops,
the same ordered pair under multiple predicates and arbitrary
unconstrained RDF binary relations within these roles.

Let $C(U,\mathbf{a})$ count tuples of sets of these sizes with
union exactly the $U$ labelled subjects, and $F(a,b,n)$ count
binary $a$ by $b$ matrices with $n$ ones and no empty line. Then
the exact family size is

$$
T=C(U,\mathbf{a}) C(V,\mathbf{b}) \prod_p F(a_p,b_p,n_p).
$$

Indeed the graph determines both support tuples. Number the elements
of each set by increasing ID. Each local incidence matrix now has a
unique numbering. Conversely the two support tuples and these matrices
reconstruct the triples, with global and local coverage by construction.

Every fixed-width lossless representation of this family needs at
least $\lceil\log_2 T\rceil$ bits. An ordinal in a fixed enumeration
attains that width without a useful time guarantee. This includes
graph-dependent hints or caches available during decoding. A format
that specializes to a particular graph can use far less space on that
graph. A fixed external dictionary has a separate observed cost.
Encoding the profile, giving efficient access and constructing the
index all require their own accounting.

## A finite bracket

For integers $h,r,f$ let $W(h,r,f)$ count words of length $h$
using each of $r$ required letters at least once and any of $f$
optional letters. Write $P(h,r,f)=W(h,r,f)/(r+f)^h$.
Let $A(a,b,n)$ count matrices with all **rows** occupied and
unrestricted columns. Then

$$
 A(a,b,n)P(n,b,0) \le F(a,b,n)
 \le \min\{A(a,b,n),W(n,a,0) W(n,b,0)/n!\}.
$$

Take both orientations. For the lower bound, condition a uniform
row-surjective matrix on all row sums. Draw the prescribed number
of column IDs independently for each row, with replacement. Keep
the distinct IDs and extend uniformly without replacement to the
prescribed size. By label symmetry each row subset is uniform,
independently across rows. No covered column can be lost. Before
extension the probability of covering all columns is exactly
$P(n,b,0)$, irrespective of the row sums. The upper bounds drop
one coverage constraint or order the $n$ edges and allow repeated
cells. Every distinct-edge matrix has exactly $n!$ edge orderings.

For $C(U,\mathbf a)$ put $g=\max a_p$, $h=\sum a_p-g$ and
$D=\prod_p {U\choose a_p}$. Fix the first largest set, say $j$,
and apply the same extension to the remaining blocks. The $g$
labels already covered are optional. This gives

$$
 D\,P(h,U-g,g) \le C(U,\mathbf a)
 \le \min\left\{D,
 {U\choose g}\frac{W(h,U-g,g)}{\prod_{p\ne j}a_p!}\right\}.
$$

The upper bound uses the possible orderings within each remaining
set. If $g=U$ the answer is $D$. If $\sum a_p=U$ it is
$U!/\prod_p a_p!$. For $F$ with $n=\max(a,b)$ the larger side
has only singletons, so one surjection counts the matrix exactly.

## Less than one nat for the incidence constraint

The two coverage events need care. Take $a=b=n=2$. Among six
two-cell subsets, four meet both rows and four meet both columns.
Multiplying the marginal proportions predicts $8/3$ matrices.
Exactly two meet both constraints.

Let $L_{a,b}=A(a,b,n)P(n,b,0)$. The [marked coverage
argument](marked.md) gives

$$
 L_{a,b}\le F(a,b,n)\le L_{a,b}\exp(2(b-1)/a).
$$

The stronger retention argument there replaces $2(b-1)/a$ with
$(b-1)(2ab+4a+5n-8)/(4a^2b)$ when $b\ge2$. With $a\ge b$
and the cap at $A$, the resulting error in the natural log is
strictly below one nat **per predicate** at every population
and density. At exact scalar means the two coefficient
uncertainties below add at most $\ln 9$. Thus the analytic gap of
this evaluation is below $1+\ln 9<3.198$ nats for each local
incidence matrix. The code adds numerical error separately, including
factorial approximation, the finite slot correction, outward
rounding and any displacement of the trial tilt. The same marking
argument tightens the global support bracket when one set is
fixed. The separate capacity bound below controls that part when
the remaining sets are large.

## An elementary control without marking

The two orientations give a finite approximation even with no
assumption on the aspect ratio or density. Before the numerical
step below, the log gap per matrix is at most $O(\log^2 n)$
**in total**. Use natural logs here and take $n\ge 4$.

* If $b\le n/\ln n$, the probability of missing some column in $n$
  independent draws is at most $b e^{-n/b}\le 1/\ln n$. The
  row bound and its extension differ by at most
  $-\ln(1-1/\ln n)$ nats. The same holds with the sides exchanged.
* Otherwise both sides exceed $n/\ln n$. Draw $n$ independent
  uniform cells and extend their distinct values to a uniform
  $n$-subset. The two coordinate strings are independent before
  extension, so $F\ge{ab\choose n}P(n,a,0)P(n,b,0)$.
  Equivalently first show $A\ge{ab\choose n}P(n,a,0)$ and use
  the preceding lower bound. Compared with the ordered-edge upper
  bound, only the collision term remains.

$$
 \sum_{i=0}^{n-1} -\ln(1-i/(ab))
 \le \frac{n(n-1)}{2(ab-n+1)}
 \le \frac{\ln^2 n}{2(1-\ln^2 n/n)}.
$$

Here $\ln^2 n/n\le4/e^2<1$. This conclusion concerns $F$ on **fixed**
supports. The initial gap on choosing the supports may be larger.
For example, the independent-set count overestimates disjoint
partitions even if every local matrix is forced.

## Evaluating the counts without a table of size n

For $a$ required rows, $f$ optional rows and $b$ cells per row use

$$
 G(x)=((1+x)^b-1)^a(1+x)^{fb},\quad M=(a+f)b .
$$

The coefficient of $x^n$ counts subsets of size $n$ meeting every
required row. Setting $f=0$ gives $A$. To estimate $W(n,a,f)$, take
$b=2^{112}$ as a formal slot count. Give each letter occurrence an
independent uniform slot. With probability at least
$1-{n\choose 2}/b$ all slots differ. Even equal slots are legal if
their letters differ. Each ordered distinct-cell sequence has one
word and slot assignment. Thus the coefficient times $n!/b^n$
lies between $(1-{n\choose 2}/b)W$ and $W$. This costs no slot
array and loses less than $2^{-48}$ nats for $n\le2^{32}$.

Write $x=e^s$, $p=x/(1+x)$, $q=1-p$, $D=1-q^b$ and

$$
 H(s)=\ln G(e^s)-ns = a\ln D-n\ln p-(M-n)\ln q .
$$

Normalize the coefficients of $G(e^s z)$ to probabilities.
The random exponent $X$ is the sum of $a$ positive-conditioned
binomials and $f$ ordinary binomials with parameters $b,p$.
Then $H'=\mathbb{E}X-n=abp/D+fbp-n$ and $H''=\mathrm{Var}(X)$.
For $a<n<M$ the unique minimum $s_*$ has mean $n$. At either
endpoint use the exact coefficient instead. At the minimum,

$$
 H(s_*)-\tfrac12\ln(18(n+1))\le\ln [x^n]G(x)\le H(s_*).
$$

To see this, the gap is exactly $-\ln\Pr[X=n]$.
Binomial masses are log-concave with interval support, retained
under truncation and [independent summation](https://arxiv.org/abs/math/0502548).
Jensen on their sum's linearly interpolated log probabilities
bounds the gap by the entropy of $X$. For a truncated summand
with mean $m=bp/D$, its variance is $m(1+(b-1)p-m)\le m$.
Ordinary binomials also have variance at most their mean.
So $X$ has variance at most $n$. Adding independent uniform noise
of width one preserves entropy as differential entropy and adds
$1/12$ to the variance. The Gaussian upper bound gives the claim
since $2\pi e<18$ ([Massey's inequality](https://www.isiweb.ee.ethz.ch/archive/massey_pub/pdf/BI527.pdf)).

## Variance and numerical guard

Bisection merely suggests a tilt. The code uses a probability $p$
on the grid $1/K,\ldots,(K-1)/K$ with $K=10^{70}$, evaluating
$q^b$ by repeated squaring with outward rounding at every product.

For scalar extraction use an even smaller allowance. At any
trial tilt let $\mu,V$ be the mean and variance. The negative
log probability of the target $n$ satisfies

$$
 \max\{0,\tfrac12\ln(V+1/4)\}
 \le -\ln\Pr[X=n]
 \le \tfrac12\ln(18(V+1/12)) + |\mu-n|\ln(MK).
$$

The first inequality follows from [Bobkov, Marsiglietti and
Melbourne, Theorem 1.1, Eq. 1.4](https://arxiv.org/pdf/2007.11030#page=2)
for integer log-concave laws. For the second, the interpolated
negative log mass at $\mu$ is bounded by entropy as above.
Between two consecutive feasible sizes, every smaller subset
admits at least one addition and every larger subset at least one
deletion, since it has more than $a$ cells. Both degrees in this
inclusion relation are at most $M$. Double counting therefore
bounds either adjacent coefficient ratio by $M$. The odds of the
chosen grid tilt lie between $1/K$ and $K$. The interpolation
slope is thus at most $\ln(MK)$ in magnitude.

The [tail argument](scalar.md) also gives
$-\ln\Pr[X=n]\ge(\ln(1+2V)-\ln(1+2|\mu-n|))/2$.
Use the larger of the two lower bounds and zero. At an exact
mean this limits uncertainty on one log coefficient to
$\tfrac12\ln 9$ nats, independently of the number of edges. For outward evaluation of $V$, use the
required-row variance formula on the endpoints of the interval
for $D$, capped above by $bp$. The formula decreases in $m$
for $m\ge\max(1,bp)$, and $m$ decreases in $D$.

The displacement term uses both endpoints of the same interval
for the mean and bounds the logarithm by the bit length of $MK$.
A poor proposal could widen the result. All code paths charge
the actual enclosure, even in tests with intentionally bad tilts.

Use the [correctly rounded Decimal logarithm](https://docs.python.org/3.11/library/decimal.html#decimal.Decimal.ln)
on positive integer arguments below $10^{1000}$ at 100 significant
digits. After multiplying by $K$, the rounding error is less than
one tick. Guard integer truncation on both sides. For $\ln(n!)$
above 256, bound the [change in the factorial remainder](telescoping.md#optional-tighter-factorial-enclosure)
from the exact factorial at 256. This costs less than
$1/(1260\cdot256^5)$ nats per factorial before rounding. Only the final intervals are converted to integer
bit bounds. For the stated size range the number of fixed-precision
operations per predicate is bounded, including small cases by
inclusion-exclusion. The report uses memory linear in the predicate
count, with bounded caches for repeated shapes.

## Counting support tuples by a one-dimensional tilt

The global coverage constraint can change an exponential number
of choices. Here is a second check that limits the loss on that
term to a logarithmic number of bits per predicate. In this
section let $k_i$ be the support sizes for one role, $n=\sum k_i$
and $U$ the role alphabet. The exact boundary cases above leave
$1\le k_i<U<n$. Define

$$
 Y=\prod_i(1+x_i),\quad P(y)=(y-1)^U,\quad
 L=\inf_{\mathbf x>0}\ln\frac{P(Y)}{\prod_i x_i^{k_i}}.
$$

Each of $U$ labels chooses a **nonempty** set of predicates.
The coefficient at $\mathbf k$ counts the valid tuples. We claim

$$
 0\le L-\ln C(U,\mathbf k)
 \le \frac12\sum_i \ln\big(18(1+\min(k_i,U-k_i))\big).
$$

**Why extraction works.** Nonnegative coefficients give the upper
bound. Multivariate real stability would be an unsafe assumption.
With three equal coordinates $x_i=e^{2\pi i/3}-1$ the polynomial
vanishes in the product of upper half planes. Instead use the
following closure along the actual sequence of coefficients.

Extracting $x_i^k$ replaces the outer $P$ by
$y^k P^{(k)}(y)/k!$, where $y$ is the remaining product.
The degree stays $U$. All roots stay in $[0,1]$ by Rolle's
theorem including multiplicities. Therefore, fixing all remaining
positive variables except the next one, that one-variable
polynomial has only real roots in $[-1,0]$. All coefficients
are nonnegative and the targeted coefficient is positive because
some covering tuple exists.
To construct such a tuple, visit the labels cyclically, consuming
$k_i$ successive labels for set $i$.

Under any positive tilt the normalized univariate coefficients
are a sum-of-Bernoullis law, by factoring at the real roots.
Choose a tilt giving mean $k$ (take the limit at a support
endpoint). Its variance is at most $\min(k,U-k)$ by counting
both successes and failures. The entropy proof above bounds the
loss of this extraction uniformly in the fixed remaining variables.
Divide by their monomial, then take their infimum. Repeating
over the predicates adds the losses, proving the lower bound.

**Evaluation.** Put $p_i=x_i/(1+x_i)$ and let $D$ be the
probability of a nonempty selection, $1-\prod(1-p_i)$. The
gradient in log coordinates is $U p_i/D-k_i$. Setting it to
zero therefore needs just the positive root

$$
 d=1-\prod_i(1-d k_i/U),\qquad p_i=d k_i/U .
$$

The right side is strictly concave on $[0,1]$, with derivative
$n/U>1$ at zero and value below one at one. The positive root
is unique. A stationary point is a global minimum since the
objective in log coordinates is a log-sum-exp minus an affine
function. At a trial $d$, use the **actual** nonempty probability
$D$ when evaluating

$$
 U\ln D-\sum_i [k_i\ln p_i+(U-k_i)\ln(1-p_i)] .
$$

The gradient has one-norm $n|d/D-1|$. The root is at least
$(n-U)/n$ by $\prod_i(1-d k_i/U)^{-1}\ge1+nd/U$.
Bisection uses integer multiples of $1/K$ and outward product
bounds. All optimum and trial odds are in $[1/(UK),U]$ since
$K>n$. Subtract the gradient norm bound times the bit length
of $KU^2$ as a guard on optimization error. This is the
support analogue of the scalar tangent check.

### Tightening the support estimate

A [binomial comparison](atoms.md#lower-bound) gives a stronger
lower endpoint. Let $p$ be the number of predicates. Place one
largest size $k$ last and let $s_i=U-k_i$, $r_i=k_i$ except
$r_p=\min(k,n-U)$. Let $B(r,s)$ be the probability of $r$
successes out of $r+s$ independent trials of probability
$r/(r+s)$. The [conditional probability ratios](telescoping.md)
cancel between successive extractions. With
$J=L+\sum_i\ln B(r_i,s_i)$ this yields

$$
 J\le\ln C(U,\mathbf k)\le J+2\ln(U/k).
$$

For two sets $J$ is exact. In general $U/k<p$, so the support
uncertainty for a whole role with 8,604 predicates is less than
27 bits before rounding. This bound applies to the support
count alone. The incidence matrices have their own bounds.
The evaluator uses this bracket with the capacity displacement
and rounding guards, intersected with the separate coverage estimates.

[Mitwalli](https://dml.cz/bitstream/handle/10338.dmlcz/132830/MathSlov_52-2002-2_10.pdf)
studies the intersection of random subsets of specified sizes.
Take complements to relate it to union coverage.
[Brändén, Leake and Pak](https://arxiv.org/abs/2008.05907)
develop capacity bounds for contingency tables. Our calculation
uses this general comparison between a coefficient and a capacity,
with a direct univariate closure argument for nonempty subsets.

## Prior work and verification

[Barbay, Claude and Navarro](https://arxiv.org/abs/1201.3602)
study compact representations with operational guarantees.
[Cameron, Prellberg and Stark](https://arxiv.org/abs/math/0511008)
already study the incidence matrices counted by $F$, including
asymptotics for prescribed dimensions. Counting by ranks, inclusion
and exclusion, exponential tilting, and the entropy inequality are
established. Our use is a finite error budget for mixed predicate
shapes and shared role dictionaries. The observation about the
two orientations does not establish priority for a combinatorial
bound.

From this directory run the following, with `root` the verified
[census output](README.md). For complete information give both
the role-support intervals and the conditional incidence interval.
The looser comparator chooses edges independently from the full
grid at the same per-predicate edge counts and allows unused labels.

```sh
python3 -W error -B -m unittest test_population test_occupancy test_marked \
    test_atoms test_scalar test_telescoping
python3 -B occupancy.py "$root"
```

The verification walks all 4,096 two-predicate masks on a two by
three grid and groups those with the stated coverage. It checks the
predicates separately against exact inclusion-exclusion up to nine
by nine and on larger controls, enumerates four-set size profiles,
tests poor numerical tilts and probes the edges of the input range.
