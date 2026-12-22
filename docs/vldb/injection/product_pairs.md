# Randomized recovery of products with at most two distinct factors

A graph of product requests can have a high-degree vertex hiding the
only useful positive answer. Uniformly probing different pairs can be
linearly worse than a certificate. We show how to sample using *factor*
orders to obtain a sharp leading competitive ratio. All guarantees
use the [scalar oracle](product_probes.md) and charge one per complete
response. For graph-query implications and negative controls see
[the paired replay](../../../bench/results/wd-product-probes/pairs.md).

```mermaid
flowchart LR
    subgraph Earlier
      U["One representative per minimal class"] --> V["Uniform class or separator priority"]
    end
    subgraph Here
      A["Buy missing known-support rank and unary rows"] --> B{"Remaining pairs?"}
      B -->|yes| C["Freeze graph at first choice"]
      C --> D["Random order of graph vertices"]
      D --> E["First completed edge on frozen graph"]
      E -->|retired| D
      E -->|live| F["Buy one answer"]
      F --> A
      B -->|no| G["Reconstruct every length"]
    end
```

## 1. Scope

There are $n\ge1$ labeled nonconstant monomials of nonnegative
variables. A single unknown assignment is fixed before any random
choices. Exponents and names are visible, values are seen only on a
probe. The goal is exact recovery of all values. For the offline
minimum $c=r+z$, $r$ is the rank of the positive rows and $z$ counts
distinct minimal zero supports after deleting the union $F$ of the
positive supports. The comparator ranges over all nonnegative real
assignments with those observations, even when a smaller certificate
would be valid with integrality or graph constraints.

**Theorem.** With at most two distinct factors per row, there is a
zero-error adaptive policy with expected requests $P$ bounded by

$$
 P \le c + \frac{m(B-1)}{m+B-1},\qquad m=n-c,\qquad B=\binom{c+1}{2}.
$$

Use zero for $0/0$. Thus $P/c\le 1+\sqrt{n/8}$. The leading coefficient
$1/\sqrt 8$ is best possible against oblivious inputs. Powers and
repeated rows are allowed. The bound assumes no initial observations,
all answers complete and unit price.

## 2. How the policy works

After every response retire rows whose exponents lie in the positive
span and rows whose residual contains the residual of an observed zero.
Residuals delete the union of the **observed** positive supports.
Probe remaining rows with empty residual first. Then probe remaining
rows with singleton residuals. Within each step take the smallest
original label. Repeat to closure. A singleton probe either reveals one
positive factor or identifies a zero factor.

If anything remains, all residuals are distinct unordered pairs after
keeping the least label per class for selection. Freeze this simple
graph once, at the first nontrivial pair choice. Use a sole option
directly whenever available. Use the following rule to choose among live pairs.

1. Draw a fresh independent uniform permutation of vertices of the
   **frozen** graph.
2. Take its first completed edge. Break ties by the earlier other
   endpoint, or use a fixed label rule.
3. Reject it if retired, repeating from step 1. Otherwise probe the
   representative and return to closure.

No new pair appears. A row loses eligibility or shrinks toward a
singleton as discoveries accumulate. Agreeing on an edge's sign
settles all copies when negative. Additional positive powers on that
support are handled by the known-support rank test.

Let $w_e$ be the probability of winning an unrestricted draw for edge $e$.
Assign each frozen edge an independent exponential clock with rate
$w_e$. Scanning them by first arrival, skipping retired edges and taking
each closure immediately gives the same probe distribution. For a live
set $L$, both rules pick $e\in L$ with probability $w_e/\sum_{j\in L}w_j$.
Memorylessness gives this at every subsequent choice. A single remaining
edge may ignore its clock.

This is the standard [exponential clocks method](https://drops.dagstuhl.de/storage/00lipics/lipics-vol144-esa2019/LIPIcs.ESA.2019.59/LIPIcs.ESA.2019.59.pdf#page=5).
We derive the rates from permutations, so the algorithm can sample
without computing them. For $v$ vertices and $s$ edges, $w_e\ge
1/\binom v2$ by placing its endpoints first. With $k$ remaining pairs
the expected number of draws is at most $\binom v2/k$, giving at most
$\binom v2 H_s$ expected draws overall, each using $O(v+s)$ work for a
permutation and scan. Here $H_s$ is the harmonic sum. Rejection admits
no deterministic time limit. State updates, exact rank, elimination
and integer arithmetic in reconstruction are also outside the price.

**Rate of a positive edge.** For every positive pair $S$ there is a
set of at most $c-1$ other coordinates meeting every competing edge.
Use pivot columns of the positive span projected outside $S$, plus
one member of each minimal zero residual, as in
[the support witness](product_probes.md#4-fixed-maximum-width).
With both endpoints of $S$ before this set there is no tie. This
permutation event gives $w_S\ge1/B$.

## 3. Paying for earlier negatives

Every positive purchase increases rank. Thus exactly $r$ are paid.
Singleton zeros bought in the initial closure represent different
minimal final zeros. They have already removed their factors from the
remaining graph. If the graph has no positive edge, it costs one per
remaining distinct pair, all necessary. We can therefore suppose
there is a positive pair and at least two choices.

Call vertices in $F$ active for this proof, independently of when the
policy discovers them. An inactive vertex may in fact be nonzero if
none of its rows is positive. In the remaining graph every active vertex
is in a positive edge. As soon as the earliest edge in a positive
connected component arrives, closure discloses that component in full.
Every edge from a disclosed vertex to a fresh one has a singleton
residual until that fresh vertex is classified. No pair draw intervenes.

The order in which the positive vertices within the component enter
the disclosed set depends only on its first edge and the fixed label
order. A positive singleton option cannot be retired by a negative.
All rows on its singleton have the same sign. Negative probes leave
the positive support and basis unchanged, even if some negative
probes become unnecessary. All other positive components are disjoint.
Consequently the subsequence of positive choices is unchanged by
negative interleavings. This independence is used below.

The remaining minimal final zeros are of two types.

* A singleton $b$ for each inactive vertex adjacent to an active one.
* An edge with both endpoints inactive and neither such a singleton.

Each second-type edge costs exactly one. Any other edge $T$ with two
inactive endpoints touches at least one singleton $b$. Fix one such
endpoint. Let $\mathcal P_b$ contain **all** positive edges of the
components adjacent to $b$, including nonincident positive edges in
those components. Write $\tau_b$ for their first arrival and
$W_b=\sum_{S\in\mathcal P_b}w_S\ge1/B$.

Closure at $\tau_b$ identifies $b$ as a zero before another pair is
chosen, whether or not a witness has already been purchased. Thus
$T$ costs only if its clock rings before $\tau_b$, with probability

$$
 \frac{w_T}{w_T+W_b} \le f(w_T),\qquad
 f(u)=\frac{Bu}{1+Bu}.
$$

Now group all edges from active vertices to a given singleton $b$.
They can cost a pair probe only before $\tau_b$. At most one further
unary probe identifies $b$. To avoid counting one label twice,
condition on the **identity** of the first edge in $\mathcal P_b$.
It is independent of $\tau_b$ and of all negative clocks. Designate
the edge $e$ from $b$ to the first adjacent vertex activated in that
component. Resolve simultaneous activation by a fixed rule. As proved
above, this designation needs no information about negative clocks.

If $e$ has been bought earlier, its residual becomes $\{b\}$ as soon
as the vertex is activated. There can be no subsequent unary probe
for $b$ and no earlier one was possible. If it has not been bought,
one unary probe suffices. This group's price is at most one plus the
number of **other** edges of the group arriving before $\tau_b$.
This remains true for label ties and repeated powers.

Take expectations, then average over the identity just conditioned on.
After charging $c$ necessary probes we have extra terms bounded by

$$
 \sum_T \lambda_T f(w_T),\qquad 0\le\lambda_T\le1.
$$

For a group incident to a singleton and active vertices the coefficients
remove one representative in total, fractionally over possible first
edges. Other excess inactive edges have coefficient one. There are
at most $m=n-c$ units of coefficient mass since positive labels of
rank $r$, earlier singleton witnesses, the reserved representatives
and required inactive edges are disjoint.

At least one positive edge accounts for rate $1/B$ or greater, so
$\sum_T\lambda_Tw_T\le1-1/B$. For $m>0$ pad to mass $m$ by adding
rate zero. Concavity and monotonicity give the claimed excess bound

$$
 m f\left(\frac{1-1/B}{m}\right)
 =\frac{m(B-1)}{m+B-1}.
$$

For $m=0$ all purchases are necessary.

**Converting to a ratio.** Let $R=B-1=(c-1)(c+2)/2$. For $c=1$ there
is no excess. If $m\le c^2$, then
$c^2(m+c)-2mR=c^3-m(c-2)\ge0$. Combine with
$(m+R)^2\ge4mR$ to get $mR/[c(m+R)]\le\sqrt{(m+c)/8}$.
For $m\ge c^2$, the derivative of $m/[(m+R)\sqrt{m+c}]$ has the sign
of $Rm+2Rc-m^2$. This is nonpositive at $c^2$ since
$c^4-Rc^2-2Rc=c(c-2)^2(c+1)/2$, and is decreasing thereafter.

## 4. Exact finite obstruction on a complete family

For any $d\ge1$ use the $n=\binom Nd$ products on all $d$-subsets of
$N\ge d$ symbols, with exponents one. Hide one subset $S$, setting its
symbols to one and the rest to zero. Here $c=1+N-d$. Over these inputs
the best possible worst expected request count, requiring correctness
also away from this family, is

$$
 \frac{n+1}{2}+\frac{N-d}{d+1}.
$$

Fix coins giving correctness on the finite alternatives below. Until
$S$ is hit, probes follow the all-zero order. Every label is necessary
on that transcript. Repetition cannot lower its mean first occurrence
for uniform $S$ below $(n+1)/2$. For each outside symbol $b$ the solver
must ask for some other $d$-subset of $S\cup\{b\}$, since turning on $b$
changes only those answers. Each $(d+1)$-set contributes exactly one
earliest $d$-subset in the all-zero order. When this subset is hidden,
the corresponding probe is still owed after the hit. Distinct $b$
require distinct probes. The mean extra is therefore at least
$\binom N{d+1}/n=(N-d)/(d+1)$. Averaging over coins proves an oblivious
lower bound.

A uniform random label order until the first positive and one witness
per uncovered outside symbol attains this mean for **every** hidden
subset by symmetry. If an unexpected answer occurs, finish by buying
any unresolved labels. For $d=2$ the frozen-graph policy already has
uniform edge rates here and uses exactly the missing witnesses. This
gives leading ratio $\sqrt{n/8}$. For arbitrary $n$ choose the largest
complete pair graph fitting the budget and pad with duplicate labels.
Duplicates reveal no new information and the number added is
$O(\sqrt n)$.

## 5. Separation from uniform classes

For $N\ge4$ use the $N-1$ edges $ab,bu,uv_i$ with $N-3$ leaves $v_i$,
only $a,b$ positive. The offline price is two. Uniform class selection
costs $(N+1)/2$ in expectation, since $ab,bu$ are necessary and each
leaf precedes $ab$ with probability one half.

With earlier-endpoint ties and $(N)_j=N(N-1)\cdots(N-j+1)$ the rates are

$$
 p_{ab}=\tfrac13+1/(N)_3,\qquad
 p_{bu}=1/(2N)+1/(N)_2+1/(N)_3,\qquad
 q=\frac{1-p_{ab}-p_{bu}}{N-3}
$$

for the positive, bridge and each leaf respectively. The positive wins
when both $a,b$ precede $u$ or when the prefix is $a,u,b$. The bridge
wins with $b$ first and $u$ before $a$, or with prefix $u,b$ or
$u,a,b$. The expected cost is $2+(N-3)q/(q+p_{ab})<4$.

## 6. A cheap test for the absence of any savings

At any width all rows are indispensable on **every** assignment if and
only if each row contains a coordinate private to that row. Such a
coordinate forces each positive to contribute rank and each zero to
have a residual incomparable with any other.

Conversely suppose row $i$ has no private coordinate. Among its
coordinates choose $x$ with inclusion-minimal incidence set $C_x$,
where $C_y$ lists all rows using $y$. Set only $x$ to zero and
everything else to one. The residual of $i$ consists of exactly its
symbols $y$ with $C_y\subseteq C_x$, hence with $C_y=C_x$. This
residual is contained in every other residual from $C_x$. Since
$|C_x|\ge2$, some request can be omitted. It need not be $i$ itself,
as illustrated by $x,xy$ with $i$ the first row.

For distinct simple pair rows this condition is equivalent to the graph
being a star forest, since every edge must touch a degree-one vertex.
This structural test says nothing about a particular assignment when
the condition fails.
