# Payload space at the minimum directory rate

A directory controls which answers can be cheap. The [covering argument](directory-rate.md)
determines how small that directory can be. The rest of the store
still has to serve the probes. Can those probes share enough bits
to bring **total** space down to the information content of the graph?

For one subject per target over three IDs, suppose a third of the
reverse queries must finish after one bit. Even with an arbitrary
sublinear directory the answer is no. The exact asymptotic cost is
$5/3$ bits per target, above $\log_2 3$. A one-bit tag and one extra
bit per miss suffice. If half must finish in one bit, a larger
directory recovers the entropy rate. The two conclusions require
the same decoding and worst-case guarantees.

## Space and access model

Use the independent columns of the [systems paper](paper.md), §3.3.
There are $m$ targets. Each reverse answer is a **complete list**,
numbered by a rank from an alphabet of size $C$. For degree $a$ on
$u$ public subjects take $C=\binom{u}{a}$. All $C^m$ combinations
are valid, including those with unused subjects. Every logarithm
below is in base two unless marked $\ln$.

* Each word of $m$ ranks has a deterministic representation with
  $r$ directory bits and $w$ payload bits, padded to those widths.
  Encode or charge lengths, metadata, caches, offsets, end markers
  and any signal whose value can depend on the graph. The directory
  is available at no probe cost. Public tables must be independent
  of the graph. They count separately in a physical implementation.
* A query starts from the same directory and immutable payload every
  time. It can probe arbitrary **individual payload bits**, adaptively,
  with unlimited computation. A multi-bit read of known length is a
  sequence of bit probes. All returned bits count. In particular a
  $b$-bit read cannot compute an arbitrary function of other stored
  bits for free. The result is always exact. No constraint is imposed
  on the work to finish a slow query. The encoding can depend on the
  directory and need not enable a separate forward read.
* On every graph at least $t$ of the $m$ queries finish in at most
  $b$ probes. Which ones finish fast can depend on the probed bits.
  Put $B=2^b$ for $b\ge1$, $C>B$, $L=C-B+1$, $\alpha=t/m$,
  $p=(B-1)/C$ and $u_*=(B-1)/B$. Hold $C,b$ fixed in rate claims.
  The asymptotic statements use fixed fractions, with integral
  counts along the sequence. Rounding is addressed below.
* The quantity $r+w$ measures **all graph-specific bits** under this
  contract. Any extra query support can use more space. These are
  worst-case bounds for a family of graphs. They say nothing about
  the compressed size of a particular RDF input or its latency.

Let $h(x)=-x\log x-(1-x)\log(1-x)$, with zero terms interpreted
by continuity, and define

$$
 \tau(x)=h(x)+x\log(B-1),\qquad \Delta(x)=b-\tau(x).
$$

A tag with $B-1$ fast labels and a miss has entropy at most
$\tau(x)$ when the fast probability is $x$. This equals $b$ only
at $u_*$. Write $R(x)$ for the [minimum directory rate](directory-rate.md#an-explicit-rate).

## Rates

Interpret each rate as a first-order budget. For example, a zero
directory rate permits a sublinear number of bits. It does not
require an empty directory. Public tables can contribute $o(m)$
bits without affecting these rates.

**Theorem 1.** Suppose $p\le\alpha\le u_*$. Among encodings with
$r=mR(\alpha)+o(m)$, the optimal joint space is

$$
 r+w=m\left(\log C+\Delta(\alpha)\right)+o(m).
$$

Equivalently the payload alone needs
$mb+(m-t)\log L-o(m)$ bits, and the [tag and residual decoder](directory-rate.md#a-finite-covering-problem)
achieves this up to rounding. For $u_*\le\alpha\le1$ the optimal
joint rate is simply $\log C$, by counting and the same construction.
The difference at $\alpha<u_*$ persists even if the encoder chooses
how bit probes from different queries may overlap.

**Corollary.** For $b=1$ and $0\le\alpha\le p=1/C$, the directory
rate is zero. Among encodings with $r=o(m)$ the optimal joint space is

$$
 r+w=m\log C+Ct\big(1-h(1/C)\big)+o(m).
$$

Both statements optimize the directory first. They do not say that
a larger directory cannot buy a smaller complete store. Storing
all ranks in the directory always attains the entropy rate and
makes all answers free. [Theorem 2](#all-directory-rates-with-one-bit-probes)
gives the whole tradeoff for $b=1$. Below $p$ we do not establish
the optimum for $b>1$.

### Achievability

For $p\le\alpha\le u_*$,
$\log C-R(\alpha)=\tau(\alpha)+(1-\alpha)\log L$ by expanding the
binary relative entropy. The directory cover uses
$mR(\alpha)+O(\log(m+1))$ bits. Encode one $b$-bit field per query plus at most
$m-t$ base-$L$ digits. The sum gives Theorem 1's upper bound.
The blocked construction with $o(m)$ table bits also works at
this accuracy. It assumes input ranks and sufficiently large blocks.

For the corollary, apply a mode to just the first $Ct$ columns. Name a
most frequent rank in the directory, store one equality bit per
column in that part and reserve $Ct-t$ base-$(C-1)$ residual digits.
At least $t$ columns match the mode. Store the remaining $m-Ct$
ranks as a single base-$C$ number. A scan on a miss may be expensive.
Up to rounding, the tag-bearing part costs

$$
 Ct+(C-1)t\log(C-1)=Ct\big(\log C + 1-h(1/C)\big)
$$

bits. This includes no full public codebook. At $C=3$, $t=m/3$,
there are $m$ tags and room for exactly $2m/3$ residual bits.
The [finite mode study](directory-modal.md) asks how many bits
those residuals require when there are exactly $C$ states and
$m=C(t-1)+1$. Hiding selected mode occurrences can sharpen the
fixed-width cost while preserving the first-order rate.

## Why sharing cannot remove the penalty

The proof uses both the number of fast values and the locations
that their depth-$b$ transcripts could read. Consider a largest
directory class $\mathcal X$ of graphs. Then
$|\mathcal X|\ge C^m2^{-r}$. Let $X$ be a uniformly random word
in that class. Write $\mathsf H$ for Shannon entropy in bits.

A query is **forced** in the class if it always finishes fast.
Let $f$ count forced queries. Their binary decision trees can give at
most $B$ answers. Each remaining query can give at most $B-1$ distinct
fast answers, because some path of length $b$ must continue. Count
every extension of a short terminating path to depth $b$. This
argument works even with adaptive addresses.

For each query, enlarge the set of actual fast answers to exactly $B$
or $B-1$ values as appropriate. Call this its support. Write $H(x)$
for the number of coordinates of $x$ in their respective supports
and $A(x)$ for the number of queries that actually finish fast.
Thus $H(x)\ge A(x)\ge t$ on the class. A supported value may
finish slowly on some graphs.

A nonforced query is *saturated* if it attains all $B-1$ fast values.
Then all $B$ depth-$b$ bit strings occur. Exactly one leads to a slow
answer, and every fast answer has exactly one string. In particular,
all first $b$ bits are read, including on a miss. No path can repeat
a bit address. Such a test would leave one descendant unreachable.
These statements apply only to the first $b$ steps.

```mermaid
flowchart LR
    subgraph Before[Counting answer sets]
      F[Always fast] --> FB[At most B values]
      S[Sometimes slow] --> SB[At most B minus one fast values]
    end
    subgraph After[Checking possible probes]
      SB --> U[Missing fast value]
      SB --> Q[All possible fast values]
      Q --> P[Disjoint pairs of trees sharing a bit]
      Q --> T[Remaining trees have disjoint addresses]
      U --> V[Fewer compatible graphs]
      P --> V
      T --> W[Each transcript fixes b bits]
    end
```

### A finite price for a shared address

Choose any $1<z<L$. Write

$$
 Z=L+(B-1)z,\quad
 \delta_z=r-m\log(C/Z)-t\log z,\quad
 \lambda=\log(Z/(Bz)).
$$

Let $\nu$ be a product distribution on ranks. A forced coordinate
is uniform on its enlarged support. For any other coordinate each
supported value has probability $z/Z$, each outside value $1/Z$.
A compatible word therefore has mass

$$
 \nu(x)=\frac{z^{H(x)}}{(Bz)^f Z^{m-f}}.
$$

Summing over the class gives at most one. Jensen's inequality for
$z^x$ and the class size give

$$
 f\lambda+\big(\mathbb E H(X)-t\big)\log z\le\delta_z.
 \tag{1}
$$

Construct a family of $k$ witnesses on disjoint coordinates.

1. Take each unsaturated nonforced query alone. Its support has at
   least one rank for which it never finishes fast. The event that
   this rank occurs has $\nu$-probability $z/Z$.
2. Among saturated queries, connect any two whose possible first
   $b$ probes include a common address. Take an inclusion-maximal
   matching. For each pair pick one common address. Both trees have
   a path through that address for **each** bit value because all
   depth-$b$ strings occur. Pick one string per tree that produces
   opposite bits at that address.

For the second event, map each supported rank to its unique fast
string and every outside rank to the slow string. Call this the
canonical string. Under $\nu$ every string has mass at least $z/Z$,
since the slow string has mass $L/Z$. The event that the two
canonical strings are the selected conflicting strings has probability
at least $(z/Z)^2$. The actual strings of a single encoded word cannot
agree with both canonical strings on this event. The discrepancy
must be a supported rank that finishes slowly. Outside ranks always
use the unique slow string and a fast answer must be correct.

Each event consumes at least one unit of $H(x)-A(x)$ on
a compatible word. Let $J(x)$ count the events that occur. Then
$J(x)\le H(x)-t$ on the class. Events in this family are independent
under $\nu$ because the coordinates are disjoint. They need not be
independent on the class itself. It follows that

$$
\begin{aligned}
 |\mathcal X|
 &\le (Bz)^f Z^{m-f} z^{-t}\mathbb E_{\nu}[z^{-J}]\\
 &\le Z^m z^{-t} 2^{-f\lambda-k\kappa},\\
 \kappa&=-\log\left(1-\frac{z(z-1)}{Z^2}\right).
\end{aligned}
$$

The first inequality sums $1=(Bz)^f Z^{m-f}\nu(x)z^{-H(x)}$
over the class and then drops the membership test. The second
uses $\mathbb E_\nu[z^{-I}]=1-(1-1/z)\Pr_\nu[I=1]$ for each
indicator $I$. With $\eta=\min(\lambda,\kappa/2)>0$, we have

$$
 f\lambda+k\kappa\le\delta_z,\qquad
 m-g\le f+2k\le\delta_z/\eta,
 \tag{2}
$$

where $g$ counts the saturated queries left after removing matched
endpoints. By maximality, those $g$ queries use disjoint sets of
possible first-$b$ addresses.

### What the remaining tags cost

Let $T$ record the $b$-bit transcripts of the $g$ surviving queries.
Given those transcripts, replay the deterministic probe decisions
to locate all $gb$ bit addresses. These are distinct, including
along each path. Consequently at most $2^{w-gb}$ payloads are
consistent with any fixed $T$. The payload identifies the graph
within the class, so

$$
 m\log C-r\le\mathsf H(X)
 \le\mathsf H(T)+w-gb.
 \tag{3}
$$

For query $i$ let $a_i$ be the probability of a fast answer on $X$.
Its transcript has one slow code and $B-1$ fast codes. For
$0<\alpha\le u_*$, concavity and
$\tau'(\alpha)=\log((B-1)(1-\alpha)/\alpha)\ge0$ give

$$
\begin{aligned}
 \mathsf H(T)&\le\sum_{i=1}^{g}\tau(a_i)\\
 &\le g\tau(\alpha)
 +\tau'(\alpha)\left(\alpha(m-g)+\frac{\delta_z}{\log z}\right).
\end{aligned}
$$

Indeed $\sum_i a_i\le\mathbb E H(X)\le t+\delta_z/\log z$ by (1).
Counting all transcripts with *at least* $t$ fast queries alone
would be insufficient. Such a set can include the uniform tag
distribution even when the actual fast frequency is much lower.

Since $\Delta(\alpha)+\alpha\tau'(\alpha)=\log(B(1-\alpha))$,
substitution into (3) and then (2) proves the finite inequality

$$
\begin{aligned}
 r+w &\ge m\left(\log C+\Delta(\alpha)\right)-K\delta_z,\\
 K &= \frac{\log(B(1-\alpha))}{\eta}
      +\frac{\tau'(\alpha)}{\log z}.
 \tag{4}
\end{aligned}
$$

Use also the unconditional lower bound $m\log C$. The coefficient
in (4) can be large even for small $C$. It is a sufficient penalty
for departures from the minimum directory rate. It need not be sharp.

### Finishing Theorem 1

For $p<\alpha<u_*$ take
$z=\alpha L/((1-\alpha)(B-1))\in(1,L)$. Expanding the rate formula
gives $\delta_z=r-mR(\alpha)$. The penalty in (4) is therefore
$o(m)$ for a sequence attaining that rate. At $\alpha=u_*$,
$\Delta(\alpha)=0$ and direct counting suffices.

At $\alpha=p$, choose $z=1+s$ near one. Since
$Z/C=1+ps$, we have
$\delta_z=r+m(\log(1+ps)-p\log(1+s))=r+O(ms^2)$.
Also $\lambda$ tends to $\log(C/B)>0$, while $\kappa$ and
$\log z$ are both of order $s$. Thus $K=O(1/s)$.
Taking $s=\sqrt{r/m}$ for $0<r=o(m)$ gives penalty
$O(\sqrt{mr})$. Use the limit as $s$ decreases to zero if $r=0$.
This proves Theorem 1. The same rates hold if $t$ rounds a fixed
fraction to the nearest integer. At the lower boundary the
rounding in $\delta_z$ costs $O(\log z)$ and hence $O(1)$ in (4).
In the interior one can keep the limiting $z$ and use continuity.
At the upper boundary use counting.

## All directory rates with one-bit probes

Now $B=2$ and $p=1/C$. For $p\le x\le1/2$ define

$$
 d(x)=\frac{K_2(x,p)}{x},\qquad j(x)=\frac{1-h(x)}{x},
$$

where $K_2$ denotes binary relative entropy in bits. The units are
directory bits and excess joint bits per required fast query.

**Theorem 2.** For $0<\alpha\le1/2$ the optimal joint rate as a
function of the directory budget follows this curve,
parameterized by $\max(\alpha,p)\le\beta\le1/2$.

$$
 \text{Directory budget}=\alpha d(\beta),\qquad
 \text{Joint rate}=\log C+\alpha j(\beta).
$$

Budgets below the left endpoint are infeasible. Budgets beyond the
right endpoint can continue to use the right endpoint. For
$\alpha\ge1/2$ the minimum feasible budget already reaches the
entropy rate. For $\alpha=0$ simply pack all ranks together.
Optimality means minimizing joint space under an upper bound on
directory space. The rate claims allow $o(m)$ extra bits in each
budget.

For three IDs and $\alpha=1/3$, a directory costing just
$\log(9/8)/3\approx0.05664$ bits per target suffices to remove the
entire $0.08170$-bit penalty. These are asymptotic rates. A small
block can spend the saving on overhead.

### Upper bound

Use the cover of Theorem 1 on a public prefix of
$n=\lceil t/\beta\rceil$ columns with $t$ required fast. The
fraction $t/n$ tends to $\beta$. The remaining $m-n$ columns need
one base-$C$ integer and no directory. This attains the claimed
rates. Use all columns if the target was rounded across the left
endpoint. At the lower endpoint the [directory minimum](directory-rate.md)
rules out a smaller budget. On the interval, $d$ is strictly
increasing and $j$ strictly decreasing in the interior, since
$x^2d'(x)=\log((1-p)/(1-x))$ and
$x^2j'(x)=-\log(2(1-x))$.

### Address groups
The conditional distribution of the ranks on $\mathcal X$ can be
correlated. For any disjoint blocks of coordinates $G_i$ let

$$
 d_i=|G_i|\log C-\mathsf H(X_{G_i}).
$$

Each $d_i$ is nonnegative. Subadditivity of entropy and
$\mathsf H(X)\ge m\log C-r$ imply $\sum_i d_i\le r$, allowing
uncovered coordinates. This bounds how much the directory can
bias many disjoint portions of the graph at once.

Make one block for each forced query. Omit queries that never
finish fast. Every remaining query finishes fast for exactly one
value of its first bit. Group these queries by the address of
that bit. Their first address is determined by the directory.
There are two kinds of block.

* **Exceptional.** These include the forced singletons and any
  address group that uses both bit values for fast answers. Within a
  block, revealing at most one bit determines which members finish
  fast and fixes those ranks. At least one member finishes fast on
  every graph in the class. If $A_i$ counts these answers, the
  entropy chain rule gives
  $d_i\ge\mathbb E A_i\log C-1\ge\mathbb E A_i\log(C/2)$.
  The expected number of exceptional fast answers is therefore at
  most $r/\log(C/2)$, even if one address serves many queries.
* **Ordinary.** On the active bit value all $k_i$ members finish
  fast. On the other value none do. Write $a_i$ for the probability
  of activation on $X$. Activation requires all $k_i$ ranks to be
  specified values. This event has probability $C^{-k_i}$ on an
  unconstrained uniform block. Even when all those ranks match,
  the bit need not be active. Applying the log-sum inequality to
  membership in this tuple gives
  $d_i\ge K_2(a_i,p^{k_i})$ when $a_i\ge p^{k_i}$, by monotonicity
  in the first argument above $p^{k_i}$.

### A lower bound for every directory budget

Let $\mu>0$, $\rho=1/(1+\mu)$ and

$$
 F(x)=2^{1-\rho}-(1-x)^\rho,\qquad
 c_\mu=\frac{1}{\rho}\log\frac{F(p)}{p^\rho}.
$$

Concavity gives $x^\rho+(1-x)^\rho\le2^{1-\rho}$, so
$c_\mu\ge0$. We will prove that the following inequality holds for
**every finite encoding**,

$$
 r+\mu(r+w-m\log C)\ge t c_\mu.
 \tag{5}
$$

Its essential step is that $F(p^k)\ge F(p)^k$ for integers $k\ge1$.
To see this let $g(v)=\ln F(e^{-v})$. It is convex on $v>0$.
Indeed, $F(x)$ has a positive constant term and positive coefficients
for all positive powers by the binomial expansion of $(1-x)^\rho$.
The log of the resulting sum of exponentials is convex, by taking
finite truncations and then passing to the limit. At $v_0=\ln 2$,

$$
 g(v_0)=-\rho v_0,\qquad g'(v_0)=-\rho.
$$

The tangent there passes through the origin. Thus $vg'(v)-g(v)$
is zero at $v_0$ and nondecreasing beyond it. This says $g(v)/v$
is nondecreasing there. Apply it to $v=\ln C$ and $kv$.

Consider an ordinary block of $k$ queries and activation probability
$a$. Put $y=p^k$. The preceding inequality yields

$$
 Q=(y2^{kc_\mu})^\rho+(1-y)^\rho
   =F(p)^k+(1-p^k)^\rho\le 2^{1-\rho}.
$$

Using $\theta=(y2^{kc_\mu})^\rho/Q$ and expanding both relative
entropies gives

$$
\begin{aligned}
 K_2(a,y)+\mu(1-h(a))-kac_\mu
 &=\mu+\rho^{-1}\left(K_2(a,\theta)-\log Q\right)\\
 &\ge0.
\end{aligned}
$$

For $a\ge y$ we may replace $K_2(a,y)$ by the larger $d_i$. For
$a<y$ apply the inequality at $a=y$. The entropy loss rises as $a$
decreases below $y\le1/2$, while $kac_\mu$ decreases. Since
$d_i\ge0$, both cases give

$$
 d_i+\mu(1-h(a_i))\ge k_i a_i c_\mu .
 \tag{6}
$$

Taking $k=1$ and $a=1/2$ in the relative entropy inequality also
gives $c_\mu\le2K_2(1/2,p)=\log(C^2/(4(C-1)))<\log(C/2)$.
The exceptional block bound therefore pays for all its expected
fast answers at the same price using only $d_i$.

Sum over the blocks. We have $\sum_i d_i\le r$. The ordinary groups
use distinct physical addresses. Their activation bits have entropies
$h(a_i)$, so the joint entropy of the payload is at most
$w-\sum_{i\text{ ordinary}}(1-h(a_i))$, by subadditivity. This
remains true even if a forced query uses an ordinary address. On
the class the payload encodes $X$ exactly. Hence
$r+w-m\log C$ bounds the sum of ordinary bit losses from above.
There are at least $t$ fast answers in expectation. These facts
and (6) prove (5).

### Matching the curve

For $k=1$ the bound on $Q$ is equality. Choose
$\beta=\theta=1-2^{\rho-1}(1-p)^\rho$. This ranges continuously
from $p$ to $1/2$ as $\mu$ increases from zero to infinity.
The relative entropy at $a=\theta$ vanishes, giving
$c_\mu=d(\beta)+\mu j(\beta)$. For that $\beta$, (5) implies

$$
 r+w\ge m\log C+t j(\beta)-
 \frac{r-t d(\beta)}{\mu}.
 \tag{7}
$$

At a directory budget $t d(\beta)+o(m)$ this proves the claimed
joint lower bound for interior parameters. At $\beta=p$ take the
first-order limit with each fixed $\mu>0$ and then decrease $\mu$
to zero. In particular, if $r=o(m)$ then the excess joint rate is
at least $\alpha j(\beta)$ for each $\beta>p$, and continuity gives
the corollary. At $\beta=1/2$ the joint lower bound follows from
counting. Smaller budgets imply a strictly positive gap whenever
the optimum point has $\beta<1/2$. This completes the proof.

## Relationship with previous work

[Makhdoumi et al.](https://arxiv.org/pdf/1308.5239)
study source coding with local decoding. [Pananjady and Courtade](https://people.eecs.berkeley.edu/~courtade/pdfs/PananjadyCourtade_LocalDecodableTIT2018.pdf)
allow adaptive bit probes and variable code length, with bounds
for sparse binary words and additional attention to the cost
of recovering rare symbols. [Vatedka and Tchamkerten](https://arxiv.org/pdf/1909.06444)
obtain constant average single-symbol locality close to entropy for
memoryless sources. That average need not put a specified fraction
below a fixed probe count on every input. The
[queries-with-sketch model](https://doi.org/10.4230/LIPIcs.CCC.2026.41)
studies unrestricted computation with a short summary and probes
to a systematic input. Here the directory and payload can be coded
jointly. Our argument uses the possible **addresses** below depth
$b$ in an arbitrary exact decoder. A covering of admissible answer
sets alone leaves the payload question open.

We claim no priority for entropy inequalities, covering codes or
the tag encoding. The distinction to scrutinize is the penalty in
(4) and the exact rate tradeoff from (5), subject to a per-input
count of exact fast answers. Measuring CPU cache misses
or proving a lower bound for a representation with fixed payload
layout would require separate work.

## Checks

Run `python3 -B -m docs.vldb.directory_joint` from the repository root.
The [audit](directory_joint.py) also runs from `docs.vldb.navigation`.

* For three ternary columns on three or four distinct two-bit
  payloads, enumerate every injective mapping up to symbol renaming
  in each column and column order. A query can stop on any subset
  of first-bit outcomes that determine its answer. Constant answers
  can use both branches. The 488 classes yield 13,092 terminal
  policies. Of the 6,148 that always answer at least one query fast,
  2,284 have a mixed address and 816 share an activation direction.
  Check (5) at three prices using the actual class entropy deficit
  in place of $r$, which the proof permits.
* For two six-valued ranks, enumerate all ordered pairs of saturated
  two-level trees on three or four physical bits, up to relabeling
  fast values. There are 23,040 pairs, including 20,160 with an
  adaptive second address. Allow arbitrary slow answers via an
  extra suffix. Of 22,656 overlapping pairs, 192 still cover all
  27 words with at least one rank in the fast supports when one
  actual fast answer is required. The proof prices the possible
  loss of a second fast answer on those words. Check (2)'s weighted
  count with integers at $z=2$ for both one and two required answers.
* For seven alphabets up to 256 and five positive prices, test group
  sizes from one through 64 and evaluate (6) at six probabilities.
  These 2,240 groups and the one-bit checks use floating-point
  arithmetic with tolerance. The analytic proofs hold independently
  of the numerical checks.
