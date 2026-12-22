# A constant error bound for covered incidence matrices

Use the [occupancy notation](occupancy.md) with natural logarithms.
Let $a,b\ge1$ and $\max(a,b)\le n\le ab$. Put $P_b=P(n,b,0)$.
For any orientation,

$$
 0\le \ln\frac{F(a,b,n)}{A(a,b,n)P_b}
 \le \frac{2(b-1)}{a}.
$$

Choosing $a\ge b$ loses less than two nats per predicate at every
density before numerical approximation. With $b=1$ the error is
zero. The lower bound follows from extending independent draws
without replacement as in the occupancy calculation.

## Random order and marks

Draw a uniform matrix $X$ with the given edge count and all rows
nonempty. Give its edges independent uniform priorities on $[0,1]$.
Read each row in increasing priority. At position $k$ from zero,
retain the original column with probability $1-k/b$. Otherwise
emit a uniformly chosen earlier **original** column of this row.
Use fresh choices at every step.

Given row sizes, each row is initially an independent uniform
subset. Conditioning just on earlier entries and emissions,
the next original entry is uniform over unseen columns. Each of
the $b$ possible outputs therefore has probability $1/b$. Thus
the emissions form an independent uniform word and cover with
probability $P_b$.

Now condition on $X$ also covering every column, an event of
probability $F/A$. Mark the minimum-priority edge in each column
$j$. Let $K_j$ be its zero-based position in its row and
$\phi_b(k)=-\ln(1-k/b)$. Retaining all marks suffices to cover.
Given the matrix and priorities these retentions are independent.
By Jensen's inequality,

$$
 \ln\frac{F}{A P_b}\le \sum_j \mathbb E[\phi_b(K_j)].
$$

All expectations on the right use the uniform fully covered matrix.
Fix that matrix. In a column of degree $c$ the marked row is uniform
among its $c$ incident rows. Given this winner, of degree $d$, the
winning priority $T$ has density $c(1-t)^{c-1}$ and the other
$d-1$ priorities in its row are independent of it. Thus
$K_j\mid T$ is binomial with $d-1$ trials and success probability
$T$, with unconditional mean $(d-1)/(c+1)$. Integrating gives
masses proportional to $(d+c-2-k)!/(d-1-k)!$, decreasing in $k$.
Any such nonincreasing mass function is a mixture of uniforms on
prefixes $0,\ldots,l-1$, by taking weight $l(p_{l-1}-p_l)$
with a terminal zero.

For a prefix uniform $K$, convexity gives
$\phi_b(k)\le(l/b)\phi_l(k)$. Since
$\ln(l!)\ge l\ln l-l+1$ by integration,

$$
 \mathbb E\phi_b(K)\le(l-1)/b=2\mathbb E K/b.
$$

This also holds for the mixture. For a uniform fully covered
matrix condition on all columns except $j$. Its degree $c$ is
fixed. Its rows form a uniform $c$-subset including all $r$ rows
missed by the other columns. Consequently the marked row satisfies

$$
 \mathbb E[d-1\mid\text{other columns}]
 =\frac{(c-r)(n-c)}{c(a-r)}\le \frac{n-c}{a},
$$

with zero on the left when $r=a$.

## Two columns

For another column of degree $c'$ we have
$\mathbb E[c'/(1+c)]\le1$. Indeed, hold every other column and the
number of entries of the pair in each row fixed. Write $t=c+c'$
and let $s$ rows contain both. Before conditioning on coverage
of the pair, $c$ has distribution $s+\mathrm{Bin}(t-2s,1/2)$.
Replacing $s$ independent pairs of fair coins by their means can
only decrease the expectation of a convex function. Removing the
two extreme outcomes $0,t$ if necessary also decreases it, by
symmetry and convexity. Apply this to $1/(1+c)$ to get

$$
 \mathbb E[1/(1+c)]\le
 \mathbb E[1/(1+\mathrm{Bin}(t,1/2))]
 = (2-2^{-t})/(t+1)\le 2/(t+1).
$$

The expectation here conditions on the fixed data above.
Multiplication by $t+1$ and subtraction of one gives the claim.
It still holds if the companion column is optional, since then
only zero is excluded. Summing over companions gives
$\mathbb E[(n-c)/(1+c)]\le b-1$. Summing the marked-row
inequality over the $b$ columns proves the two-nat bound.

## Prescribed set sizes

For the support count $C(U,\mathbf a)$, fix a largest set of
size $g$, leaving $m=U-g$ required and $g$ optional columns.
Let $h$ be the sum of the remaining set sizes, $r$ their largest,
and $D=\prod_i {U\choose a_i}$. Assume feasibility. For $m=0$
the count equals $D$. Otherwise $h\ge m>0$ and

$$
 0\le\ln\frac{C(U,\mathbf a)}{D P(h,m,g)}
 \le\frac{2m(r-1)}{h+1}.
$$

Use the remaining sets as independent rows on $U$ columns with
their prescribed sizes. Mark just the required columns conditional
on their coverage. Their winning rows satisfy $d\le r$ pointwise.
The two-column proof still applies since fixing each row's number
of entries in the pair preserves all row sizes. For each required
column, $\mathbb E[(h-c)/(1+c)]\le U-1$, or
$\mathbb E[1/(1+c)]\le U/(h+1)$. The marked-position estimate
with $b=U$ gives the result. Fixing the first set causes no
loss because the probability is the same for every such set.
This error can grow with the sizes. Intersect the bound with
the other bounds for the same count.

## One nat by retaining any incident edge

The same experiment yields a stronger estimate. For $b\ge2$,

$$
 \ln\frac{F}{A P_b}
 \le \frac{b-1}{2a}\left(1+\frac{2}{b}+
                           \frac{5n-8}{2ab}\right).
$$

This time require each column to retain **some** original edge.
For a column of degree $c$, let $k_i$ be the positions at its
incident rows, whose degrees are $d_i$. Given the priorities the
probability all its edges are replaced is $\prod_i(k_i/b)$.
Different columns use disjoint retention coins. Thus Jensen as
before bounds the log gap by the sum over columns of the
expectations of

$$
 L=-\ln(1-\prod_i(k_i/b)).
$$

Within one column, conditional on the matrix, the $k_i$ are
independent uniforms on $0,\ldots,d_i-1$.

**Degree at least two.** By convexity,
$L\le\phi_b(k_1)\prod_{i>1}(k_i/b)$, so the conditional expectation
is at most $2\prod_i ((d_i-1)/(2b))$. Given all other columns,
if any row is forced into this column its factor vanishes.
Otherwise the incident rows are a uniform $c$-subset and the
average product of their outside degrees is at most the $c$th
power of the population mean. To see this, replacing any pair
by its average increases or preserves the sum of products, as
only terms using both members can change in total. Repeatedly
average the maximum and minimum to converge to equal values.
Therefore, with $\beta=3(n-2)/(2ab)$,

$$
 \mathbb E[L\mid c]\le 2\left(\frac{n-c}{2ab}\right)^c
 \le \frac{n-c}{ab(1+c)}\beta\qquad(c\ge2).
$$

The second inequality uses $(1+c)/2^{c-1}\le3/2$.

**Singleton.** For $K$ uniform on $0,\ldots,d-1$, retain the first
term of the log series and bound all remaining powers of $d/b$
by $(d/b)^2$. Since $\mathbb E\phi_d(K)\le(d-1)/d$,

$$
 \mathbb E\phi_b(K)
 \le\frac{d-1}{2b}+\left(\frac{d}{b}\right)^2
                  \mathbb E[\phi_d(K)-K/d]
 \le\frac{d-1}{2b}(1+d/b).
$$

Given this singleton column, its row $i$ and all outside column
degrees, draw the other columns independently as uniform subsets
of their prescribed sizes, then condition on covering all rows
except $i$. This is exactly the required conditional law.
The conditioning can only reduce the probability that row $i$
is present in any specified list of columns. Indeed forcing $i$
into each indicated column, replacing a uniformly chosen member
where necessary, gives the independent law conditioned on these
inclusions, and can only harm coverage of the other rows.
Apply this observation to one and two distinct columns and sum.
For $D=d-1$ and $\mu=(n-1)/a$ this gives
$\mathbb E D\le\mu$ and $\mathbb E[D(D-1)]\le\mu^2$. Thus

$$
 \mathbb E[L\mid c=1]\le\frac{n-1}{2ab}\alpha,\qquad
 \alpha=1+\frac2b+\frac{n-1}{ab}.
$$

**Summation.** In the two-column calculation we also have
$\mathbb E[c'\mathbf 1_{\{c=1\}}/(1+c)]\le1/2$.
For $s>1$ the expression vanishes. For $s=1$ the expectation is
$(t-1)/2^{t-1}\le1/2$. For $s=0$ both columns are required,
so $t\ge2$ and the answer is $t(t-1)/(2(2^t-2))\le1/2$,
by induction from $t=2$, since $2^t\ge2t$. Consequently the singleton
part of $\mathbb E[(n-c)/(1+c)]$ is at most $(b-1)/2$ and the
whole expectation is at most $b-1$. Since $\alpha\ge\beta$,
summing over $b$ columns bounds the log gap by
$(b-1)(\alpha+\beta)/(2a)$ as claimed.

**Uniform consequence.** Use $a\ge b$. For $n\le 2b^2/5+2$,
$\alpha+\beta\le2+2/b+1/b^2$, giving a gap below one nat.
For larger $n$, the union bound for a missing letter in the
independent word gives

$$
 1-P_b\le b(1-1/b)^n<1/2.
$$

For $b\ge6$, use $b\exp(-2b/5-2/b)$, decreasing from a value
below $1/2$. For $b=2,3,4,5$, use $n\ge4,6,9,13$ respectively.
Thus $F\le A$ gives a gap at most $\ln 2$ in this range.
As $b\to\infty$, the gap is at most $1/2+O(\ln b/b)$ uniformly
over $a\ge b$ and the density. Indeed use the new estimate up to
$n=2b\ln b$ and the missing-letter bound thereafter.
All these statements concern the combinatorial approximation
before the numerical enclosure of its terms.

## Independent checks

```sh
python3 -W error -B -m unittest test_marked
```

[The tests](test_marked.py) use integer arithmetic. They append
whole row subsets and track union sizes, separately append letters
one at a time, and check both incidence estimates on 6,903 oriented
shapes through 13 by 13. They also check the one-nat limit on the
3,822 shapes with $a\ge b$, the prescribed-size estimate on
1,641 feasible profiles, and the two-column inequalities on 3,277
conditionings including optional companions. Direct enumeration
of the independent emissions through width five checks the
replacement rule. In each ratio check the lower polynomial
$(1+x/16)^{16}\le e^x$ suffices to certify the upper endpoint.
