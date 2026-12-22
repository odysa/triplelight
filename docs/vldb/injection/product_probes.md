# How many complete product counts must a checker buy?

A batch of independent-component joins often asks for the same
cardinalities in several combinations. A single negative answer may
rule out many larger products. An exact positive answer instead gives
a multiplicative equation. What is the worst cost of deciding **which
complete counts to ask for**, before knowing which answer type will arrive?

We study a query-answer oracle. It charges scalar answers individually.
The edge clock in Competitive Reachability Joins charges search work
and permits partial discoveries. The guarantees below apply only to
the former problem. In particular they give no time, I/O or memory
bound on SPARQL evaluation. See the [experiments](../../../bench/results/wd-product-probes/README.md)
for a negative comparison on WDBench.

```mermaid
flowchart LR
  subgraph Earlier
    P["All measured lengths"] --> Q["Solve for further lengths"]
  end
  subgraph Here
    A["Known product shapes"] --> B["Choose one unresolved request"]
    B --> C["Buy its complete count"]
    C -->|positive| D["Expand the exponent basis"]
    C -->|zero| E["Shrink forbidden supports"]
    D --> F["Retire determined requests"]
    E --> F
    F -->|pending| B
    F --> G["Reconstruct and verify whole batch"]
    P --> H["Minimum offline certificate"]
    H --> I["Price comparison"]
    G --> I
  end
```

## 1. Model and prior work

Let $n$ labeled rows have known nonzero vectors $e_i$ of nonnegative
integer exponents. A single hidden vector $x$ has nonnegative real
coordinates. Request $i$ returns $v_i=x^{e_i}$ exactly. Its support is
$S_i=\{j:e_{ij}>0\}$ and the maximum support size is $d$. Equal products may
occur under different labels. A probe can request only a row
in the catalog. There is no data access outside the oracle. The goal is
to determine every $v_i$ with zero error.

For one instance the offline comparator buys a sufficient subset whose
answers uniquely force the whole vector over this real domain. It knows
the truth for **selection** only. It must certify its inference to a
checker without that knowledge. Inputs are fixed independently of any
random coins. Unit prices apply to the competitive results. The offline
algorithm also accepts posted nonnegative integer prices.

For SPARQL we normalize one product of independent **bag** lengths,
dividing out any known positive multiplicity. See the [component
model](equations.md) for the parser, treatment of path semantics,
canonical names and restrictions on projections. True component
lengths are integers. The comparator forgets integrality, graph
constraints and all facts absent from the supplied shapes. For example,
$xy=1$ fixes both positive integer factors but leaves their ratio free
over the reals. The implementation assumes an integer witness for exact
root evaluation. Sums and failed requests are excluded from the oracle.

* The [priced information](https://doi.org/10.1006/jcss.2002.1828)
  and [instance-optimality](https://drops.dagstuhl.de/storage/00lipics/lipics-vol151-itcs2020/LIPIcs.ITCS.2020.56/LIPIcs.ITCS.2020.56.pdf#page=5)
  literature motivates the comparison against the cheapest certificate.
* Positive-product determinacy by linear span and the role of support
  already occur in [Kwiecień and collaborators](https://arxiv.org/pdf/2112.12742#page=6)
  on conjunctive queries under bag semantics. The greedy basis rule
  below is the usual linear matroid argument.
* Our width argument uses the polynomial independence principle behind
  [skew Bollobás set pairs](https://people.cs.uchicago.edu/~laci/babai-frankl-book2024.pdf#page=160).
  The parts investigated here are the joint per-instance certificate,
  sharp probe tradeoffs for full vector recovery, and a way to compute
  priorities without searching for a smallest transversal. We make no
  claim that general certificate pricing, span or set-pair bounds are new.

## 2. The cheapest certificate

Write $F=\bigcup_{v_i>0}S_i$, and let $r$ be the rank over the rationals
of the positive exponent rows. Reduce each zero row to its residual
$S_i\setminus F$. Let $\mathcal Z$ contain the inclusion-minimal
distinct residuals, and put $z=|\mathcal Z|$. None is empty.

**Theorem 1.** The minimum number of probes in an offline certificate is
$c=r+z$. At arbitrary posted prices the minimum cost is the cost of a
cheapest basis of positive rows plus the cheapest representative for
each member of $\mathcal Z$.

**Sufficiency.** The basis covers all of $F$, since a coordinate zero
in the entire basis is zero throughout its span. All these factors are
positive. For a positive exponent vector write
$D e_i=\sum_j a_j e_j$ over basis rows with $D>0$ and all coefficients
integral. Then $v_i^D=\prod_j v_j^{a_j}$ has a unique positive root.
We implement the product with exact integer powers and quotients,
checking divisibility and the final root. For zeros, a residual in
$\mathcal Z$ must contain a zero factor. Every larger residual containing
it is also zero.

**Necessity.** Set all variables outside $F$ to zero, preserving every
known zero. If the purchased positives miss one rank, a perturbation of
$\log x_F$ in their joint kernel changes some unpaid positive and
preserves all purchases. Next suppose one $Z\in\mathcal Z$ has no
purchased representative. Keep $F$ unchanged, switch on all coordinates
in $Z$, and set every other coordinate outside $F$ to zero. A purchased
zero could become positive only if its nonempty residual were contained
in $Z$. By minimality it would equal $Z$, which is excluded. But the
unpaid row for $Z$ becomes positive.

The two necessities concern disjoint purchases. Process positive rows
by increasing price, retaining each independent row. At each step a
minimum basis containing the retained prefix can exchange some row for
this new one. The exchanged row is extendible beyond the prefix and so
cannot be cheaper. This proves optimality, including zero prices.
If some requests have already been answered, assigning them price zero
gives the exact further cost. At unit price on new rows it is the
remaining rank deficit plus the number of as yet unrepresented members
of $\mathcal Z$, computed with the **final** $F$.

## 3. The adaptive rule

Keep the support $A$ and exponent basis of observed positives. Eliminate
products in their span. Eliminate products whose residual outside $A$
contains the current residual of an observed zero. Recompute after each
purchase. These implications remain valid as $A$ grows. If anything
remains, choose as follows.

1. Buy an unspanned row wholly supported on $A$ if one exists.
2. Otherwise form classes of equal nonempty residual support and keep
   **inclusion-minimal** classes. Choose one class and buy one representative.

A positive chosen in step 2 introduces a new coordinate, hence is
independent. A zero retires the entire class and all supersets. In the
absence of a positive purchase, remaining minimal classes stay minimal
and no new minimal class appears. Any nonminimal survivor still contains
one of the original surviving minima. When a positive is unresolved,
there is a positive minimal class or step 1 applies. In fact every
residual subset of a positive row is positive.

After all true positive rows are determined, $A=F$ and the basis has
rank $r$. All further probes are for distinct outstanding members of
$\mathcal Z$. This also proves exact termination on a purely positive
or purely negative remainder.

**Theorem 2.** For $n\ge 2$ the optimal worst-case ratio to $c$ is
$n/2$ for deterministic algorithms and $(n+2)/4$ in expectation for
zero-error randomized algorithms on oblivious instances. Both ratios
are one for $n=1$.

**Upper bound.** A deterministic minimal-first policy is exact when
$c=1$ and pays at most $n$ otherwise. For the randomized algorithm
choose uniformly among minimal classes, with a fixed representative
in each. In a state with $m$ unresolved rows let $h$ be the remaining
certificate size from Theorem 1. A remainder with $h\le 1$ is
homogeneous and paid exactly.

Suppose $h=2$ with both signs unresolved. One positive rank and one
minimal zero are missing. If step 1 applies the policy pays two.
Otherwise project the unobserved positives outside $A$. They are
nonzero and collinear, so they form one minimal class. The first
positive arrives at a uniform position $K$ among $b$ current minimal
classes. At most one further probe is necessary. For $b<m$ the
expectation is at most $(b+1)/2+1\le(m+2)/2$. For $b=m$, all rows
are distinct minimal classes. Some other class represents the
outstanding final zero. With probability $1/2$ it precedes the
positive, saving the last purchase. This gives the same bound.

For a mixed remainder with $h=3$, the first positive satisfies
$\mathbb E K\le(m+1)/2$, since step 1 buys immediately or at least one
minimal class is positive. The remaining deficit is at most two. Thus

$$
 \mathbb E[\mathrm{cost}]
 \le\mathbb E\left[K+\frac{m-K+2}{2}\right]
 \le(3m+5)/4.
$$

Dividing by three is enough. For $h\ge4$ at most $m$ purchases are
possible. Taking $m=n,h=c$ at the root proves the randomized claim.

**Lower bound.** For $n\ge2$ let
$Q_0=\prod_{j=1}^{n-1}x_j$ and
$Q_i=y_i\prod_{j\ne i} x_j$ for $1\le i<n$.
Hide one leaf $i$ by setting $x_i=0$, with all other variables one.
Only $Q_i$ is positive. The pair $Q_i,Q_0$ certifies everything, so
$c=2$. Every correct solver must probe $Q_i$ to distinguish the
all-zero vector. It must also probe $Q_0$ since setting every $x$ to
one, leaving $y_i=1$ and setting all other $y$ to zero changes only
$Q_0$.

Until the hit, distinct leaves appear in the order of an all-zero
transcript. Hiding the last leaf costs at least $n$ probes. Hiding a
uniform random leaf gives at least $n/2$ expected leaf probes plus one
center probe for every fixed coin string. For randomized algorithms
fix coins in the probability-one set correct on this finite collection
of instances. Averaging gives some fixed hidden leaf with the stated
lower bound.

## 4. Fixed maximum width

The general lower family has $d=n-1$. The following policy exploits
small $d$ without knowing which labels are positive or what $c$ is.
Let $B_d(k)=\binom{d+k-1}{d}$.

**Theorem 3.** For positive $n,d$ the number of requests under the
polynomial priority below is at most
$\min\{n,B_d(c)+c-1\}$. Width one can be solved optimally. For fixed
$d\ge2$ the deterministic minimax ratio has leading term
$n^{1-1/d}/(d!)^{1/d}$. A randomized lower bound gives half of this
leading term.

**Why a positive support has a short witness.** Fix any positive
support $S$. Project the span of positive rows onto coordinates
outside $S$. Its dimension is at most $r-1$ since the positive row
on $S$ projects to zero. Pick a set of pivot columns of this projected
space, so restriction to those columns is injective on the space.
Every positive support $T\not\subseteq S$ meets these columns.
For each minimal zero residual choose one of its elements. Combined,
these give a set $H$ of at most $c-1$ coordinates disjoint from $S$
that meets **every** catalog support $T\not\subseteq S$.

**Priority without finding $H$.** Assign different positive integer
codes $a_j$ to all coordinates. Represent each distinct original
support by the $d$ nonleading coefficients $u_S$ of the monic polynomial

$$
  p_S(t)=t^{d-|S|}\prod_{j\in S}(t-a_j).
$$

Let $\nu(S)$ be the least $k\ge1$ such that there is a rational
polynomial of total degree at most $k-1$ on coefficient space,
nonzero at $u_S$ and zero at every $u_T$ for $T\not\subseteq S$.
A positive support satisfies $\nu(S)\le c$. Indeed
$\prod_{j\in H} p(a_j)$, with $p$ the monic polynomial described by
the coefficient variables, separates these points. Each factor is
affine in those variables.

At most $B_d(k)$ distinct supports have $\nu\le k$. Order those
supports by decreasing size. Each separator vanishes on all previous
supports and is nonzero on its own. Their evaluations have triangular
full rank in a polynomial space of dimension $B_d(k)$. Distinct
exponents on a common support only get one place in this bound.

For $m$ distinct supports maintain an echelon basis of evaluations on
these $m$ points. At degree zero use the constant function. For each
new degree retain the old basis and multiply the newly independent
features by each coordinate. All lower products are already in the
span. This produces the next evaluation space by linearity. A
separator exists precisely when the unit vector of $S$ lies in this
space plus the span of the unit vectors of all strict subsets in the
catalog. Scale its own value to one to see the equivalence. Distinct
coefficient points admit interpolation by degree $m-1$, multiplying
one separating affine factor for each competing point. This gives
polynomially many rational arithmetic operations, though neither the
number nor the size of these operations is charged as an oracle call.

**Online counting.** Use step 1 as before. Among step 2 candidates,
choose a row with smallest $\nu$ on its **original** support. Until
the positive span is complete, there is always a positive candidate.
Hence every probe in this phase has $\nu\le c$. The first probe of
each distinct support costs at most $B_d(c)$ in total. Repeated
purchases on a support must be positive, since a zero would have
retired it. They cost at most $r-1$ when $r>0$ because every paid
positive is independent. The remaining phase pays at most $z$ more.
When $r=0$ the policy pays exactly $z$. Width one has only unary
supports, so the first response on each coordinate settles all its
powers and is necessary.

In the implementation, any packing of $L$ disjoint supports proves
$c\ge L$. The positive packed rows are independent and each negative
packed row contains a different minimal zero residual. If
$m\le B_d(L)$ we can skip separator construction. Independent
coordinate groups also admit separate execution since both rank and
the number of minimal zeros add. Their bounds sum to at most the
global bound since $B_d(k)/k$ is nondecreasing.

**Sharp leading behavior.** For $c\ge(d!n)^{1/d}$ use the upper
bound $n/c$. Otherwise use $B_d(c)/c+1$. At fixed $d\ge2$ both give

$$
  \frac{n^{1-1/d}}{(d!)^{1/d}}+O_d(n^{1-2/d}+1).
$$

For the matching deterministic lower bound take all
$n'=\binom{N}{d}$ products on distinct $d$-subsets of $N$ variables.
Set exactly one hidden subset's variables to one and all others to
zero. Only that product is positive. Its rank is one and every
inactive coordinate gives a minimal singleton zero, so $c=N-d+1$.
The all-zero transcript forces a probe on every support in some
order. Choose the hidden support last or uniformly, for lower costs
$n'$ or $(n'+1)/2$ respectively. For general $n$ take the greatest
$N$ with $n'\le n$ and pad with labeled duplicates. Only the first
visit to a support counts toward the lower bound. Since
$n-n'=O_d(N^{d-1})$, this proves the leading claims.

## 5. What the checker can and cannot validate

[The code](product_exhaust.py) checks every nonempty catalog of
squarefree products on three symbols and every binary truth assignment.
For each, it compares all candidate certificates against every vector
from $\{0,1/2,1,2\}^3$. This grid suffices for that finite study.
Zero witnesses use binary assignments. For a positive exponent missing
from the paid span, an orthogonal direction changing it can be taken
in $\{-1,0,1\}^3$. At rank two, use the cross product of two independent
binary rows. At rank one, use a free coordinate or the difference of
two coordinates in its support. At rank zero use a unit vector.
Perturb the positive factors by powers of two in that direction.
Every positive truth value starts at one, so this stays on the grid.

These lower examples also have [RDF realizations](product_rdf.py).
Use one independent six-IRI block per symbol $j$ with vertices
$u_j,v_j,a_j,b_j,c_j,w_j$ and one common predicate $p$. Keep
$a_j\to c_j\to w_j$ fixed. In the active block add $u_j\to a_j$
and $v_j\to b_j$. Otherwise swap their objects. Every labeled
subject-predicate outdegree and predicate-object indegree is identical
across assignments. The pattern
`u_j p ?x . ?x p+ ?y . ?y p w_j` has exactly one row
$(a_j,c_j)$ when active and no row otherwise. Use fresh variables per
factor occurrence. The middle step can instead use a direct edge or
the inverse path with swapped endpoints. A positive full bag is
therefore identical for that request across all positive worlds.
All-zero and contrasting instances use the same labels and degrees.

This proves indistinguishability only in a model hiding the graph
except for purchased answers and these degree marginals. A physical
engine may read individual adjacencies, correlate dictionary ranks,
use execution feedback or exploit additional indexes. The calibration
query exposing each full graph is explicitly **outside** the oracle.
It tests the representation used for the experiment.
