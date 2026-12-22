# Product probes sharing the cost of a factor

Consider a batch of independent-component joins. The batch exposes
only *complete* product answers to its checker. Evaluating one request
could pay a setup cost reusable by every other request sharing a
component. Does an optimal checker have to know that price in advance?

In the model below the paid set of factors in an optimal certificate
is unique, even though the certificate is usually nonunique. We
characterize exactly when a solver can attain that optimum without
knowing prices. Deciding whether such a policy exists is coNP-complete,
even for simple pairs with no prior results. A small RDF family
realizes the hard instances while preserving every two-column index
prefix count. The [study](../../../../bench/results/wd-product-probes/shared/README.md)
also finds almost no savings in factors on the measured WDBench inputs.

```mermaid
flowchart LR
  subgraph Earlier
    A["Request a product"] --> B["Pay per complete scalar"]
    B --> C["Rank and minimal zero representatives"]
  end
  subgraph Here
    D["Known product supports"] --> E["Unavoidable factors on every completion"]
    E --> F["Open products using only protected and previously exposed factors"]
    F --> G["Pay once per new factor and receive product values"]
    G --> E
    F --> H["Stall witness or exact optimal closure"]
  end
```

## 1. What the checker may do

Use the [monomial catalog](../product_probes.md) and its goal of
recovering all scalar answers. Each row has a nonempty support
$S_i$ of variables and a positive integer exponent for each member.
The hidden vector has nonnegative real coordinates. Every label
succeeds and returns exactly the product of its powered factors.
Querying a label now charges $g_x>0$ for each factor $x\in S_i$ that
has **never** occurred in an earlier probe. We call that first use
*exposure*. An exposed factor can occur in any number of subsequent
probes at no further charge.

Probes never return individual factor values unless a label itself
determines one. A solver cannot ask for an arbitrary uncatalogued
component, stop a probe halfway, read a partial frontier, or extract
individual bindings from a result. Prices are arbitrary, chosen before
any algorithm coins. There are no constraints linking them to values.
Even revealing every newly charged price after payment will satisfy
the lower bound. Earlier free labels $K$ are consistent and expose
their supports for free. All comparisons exclude that common cost.

This is an information model for a checker with reuse. TripleLight
can also inspect component postings directly. Its physical costs vary
with compression, seeks, joins and eviction. For related work on
[priced information](https://doi.org/10.1006/jcss.2002.1828),
mandatory queries and forbidden pairs, see the
[previous conditional study](../product_mandatory.md). Our new
questions concern complete response inference under this one-time
factor charge. We give no optimality bound on physical SPARQL plans.

## 2. The offline paid set is unique

For fixed answers $v$ let $F$ be the union of the supports of positive
rows. Write $\mathcal Z$ for the inclusion-minimal distinct members of
$\{S_i\setminus F:v_i=0\}$. None is empty. Define

$$
R(v) = F \cup \bigcup_{Z\in\mathcal Z} Z .
$$

**Theorem 1.** Every sufficient certificate must expose every factor
of $R(v)$. A certificate exposing exactly that set exists. If $T$
was exposed by free earlier observations, the exact additional charge
is $\sum_{x\in R(v)\setminus T}g_x$.

**Proof.** Missing a factor of $F$ would permit setting that factor
to zero without changing any purchase. This changes some positive
answer. Next fix a minimal residual $Z$. Preserve all coordinates in
$F$, turn on all of $Z$ and turn off every other non-$F$ coordinate.
A purchased zero could become positive only if its residual were
contained in $Z$, hence equal to $Z$. Omitting all representatives of
$Z$ would allow changing a required answer. Therefore a representative
of every minimal residual is necessary.

Conversely observe every positive row and one representative of
each minimal zero residual. All other zeros follow, since some
factor of a contained minimal residual must vanish. This certificate
exposes exactly $R(v)$. With free observations, append the same
certificate and pay only for new factors. These arguments work even
over nonnegative integers and even when every hidden variable must be
zero or one.

The cheaper [basis certificate](../product_probes.md#2-the-cheapest-certificate)
for the independent scalar ledger also exposes exactly $R(v)$ in the
absence of priors. Its positive basis covers all of $F$. With priors,
no new factor outside $R(v)$ is required. Every strictly positive
factor price therefore gives the same optimal set.

## 3. A hidden-price dichotomy

A factor is *protected* at a transcript if it is already exposed or
belongs to $R(v)$ for **every** compatible completion. Open every
row wholly supported by protected factors. Repeat to closure. A
factor once protected stays protected as answers accumulate.

Let $F_0$ be the union of observed positive supports. The residual of
each observed zero after deleting $F_0$ is a blocker. An activation
outside $F_0$ is consistent precisely when it contains no blocker.
To see this, keep the values on $F_0$ from any completion, set new
active factors to one and the rest to zero. Consequently at closure
any unopened row whose union with $F_0$ contains a known zero support
is zero. Any other unopened row could take either sign, since it
contains an unexposed variable.

**Theorem 2.** For a fixed catalog and initial state the following
conditions are equivalent.

* Some zero-error policy has finite worst-case expected competitive
  ratio against obliviously chosen hidden prices and values.
* The protected closure resolves all compatible completions.
* There is a policy paying exactly the optimum on
  every completion and price vector.

Whenever a closure reaches a solution each newly paid factor belongs
to the true $R(v)$. Theorem 1 proves optimality.

Suppose instead that closure stalls. Charge one throughout the
closure. Any zero-error terminating solver must eventually go outside
the set of labels covered at the stall. Otherwise two completions
with different answers produce identical observations. With positive
probability its first outside probe is a particular label $i$.
That label uses an unprotected variable $x$. Choose a completion of
the stalled transcript whose $R(v)$ excludes $x$. Give $x$ price $M$
and all other variables price one.

Until this first outside choice the observations and prices of all
earlier probes are unchanged, including adaptive probes on rows whose
answers are already implied. The first-choice probability for $i$ is
therefore independent of $M$. Expected price is unbounded as $M$ grows,
while the comparator pays at most the number of factors. The chosen
input depends on the strategy, never its realized coins.

The same obstruction works if we start with **any** consistent
disclosure of all labels inside some exposed vertex set $T$.
It suffices that every outside label use at least one unprotected
factor and some outside label have two possible values. The
first-outside proof then uses this disclosure in place of a
reachable stall. Conversely any actual stalled closure is a
disclosure of this form.

## 4. Computing protection

Here is an exact [support search](core.py) for an unexposed factor
$x$. We seek a possible final positive support $F\supseteq F_0$
avoiding $x$. It has to be a union of full rows, contain no known
zero support, and for every row $i$ using $x$ there must be a row
$k$ avoiding $x$ with

$$
\varnothing\ne S_k\setminus F\subseteq S_i\setminus F .
$$

By Theorem 1 these are necessary and sufficient for excluding $x$
from $R(v)$. A witness forces every $x$-row to be zero by a
residual avoiding $x$. Conversely if $x$ is omitted, a minimal
residual witnessing each such zero provides the corresponding $k$.
To realize the witness use the activation construction of section 3.
Search never requires unobserved numerical values.

Start at $F_0$. If a row $i$ lacks a witness at the current
activation $A$, branch over potential $k$ sharing at least one
still-inactive factor with $i$ other than $x$. For each such $k$,
some $y\in S_k\setminus(S_i\cup A)$ must still be activated.
Choose one such $y$ and try every activating row containing it and
avoiding $x$. Add the entire support to $A$. Reject inconsistent
extensions or an extension already activating the chosen zero $k$.
Recheck **all** obligations after each step. Earlier witnesses can
be invalidated by growth. Any feasible final activation extending
$A$ supplies one valid branch through its own $k$ and positive
cover of $y$. Each step strictly increases $A$. Memoization and
a per-classification 100,000-state refusal bound the implemented
search. Refusal never certifies necessity.

**Pairs.** Consider supports of size one or two. An avoidable $x$
has no unary request. No neighbor $y$ can be active, else $xy$ is
positive or has residual $\{x\}$. For each neighbor $y$ we thus need
a unary $y$ or another neighbor $z$ of $y$ active outside the closed
neighborhood of $x$. Form the largest possible $A$ ignoring blockers,
the union of all supports disjoint from this closed neighborhood.
If it cannot cover every neighbor there is no witness. If it covers
them all and violates no blocker it is a witness. Otherwise branch
strictly outside the neighborhood. In particular initial protection
without priors takes polynomial time on pairs. The difficulty is
predicting what **future** observations can do.

## 5. A two-center obstruction

**Theorem 3.** Deciding the finite-ratio property of Theorem 2 is
coNP-complete, even with no initial observations, binary factors and
distinct squarefree pairs. Only two vertices need ever be avoidable.

Membership follows from the arbitrary-disclosure characterization.
To witness a stall, specify an exposed set, the signs observed inside
it, and a compatible activation. Exhibit a live outside label and,
for each outside label, an unexposed factor with a compatible
activation omitting it from $R$. These conditions are polynomial
to check. The answers on the disclosed positive rows may all be
chosen as one. Thus the witness also suffices over the unrestricted
real or nonnegative integer model. If prices are fixed and known
up front, the unbounded-price conclusion no longer follows.

For hardness use a [simple graph](twins.py) whose edges request the
product of their two endpoint factors. Take any 3-CNF and add
$(v\lor\neg v\lor v)$ for every variable, so that each sign occurs.
Construct two centers $x,w$. Replace each clause by two adjacent
vertices of type $Y$, and each *signed* variable by two adjacent
vertices of type $Z$. Connect as follows, suppressing repeated edges.

* $x$ joins all $Y$ and $w$ all $Z$. The centers are nonadjacent.
* Every pair of opposite signs of one variable receives all four
  edges between the corresponding twin pairs.
* Every occurrence of a literal connects its clause twins to its
  literal twins by all four edges.

Each twin pair has equal closed neighborhoods. Each twin is always
necessary by the pair criterion. To avoid one twin its partner would
need some active neighbor outside their common neighborhood. There
is no such vertex. Consequently all noncenter factors can be paid
and every center-free edge queried first.

If a center-free edge is positive, at least one center has a
positive neighbor and is mandatory. Open every product using this
newly exposed vertex and the twins. With at most one unexposed
factor left, either it is necessary or all answers are already
determined. Indeed a certificate avoiding that factor would be
contained entirely in the observed rows and settle the whole vector.

It remains to study the transcript where all center-free products
vanish. The center $w$ can be omitted on a compatible completion.
Activate $x$ and one clause twin per clause. All clause activations
are seen on their edges to $x$. Every literal occurs somewhere,
forcing each of its twins to zero through an active clause neighbor.

The other center $x$ can be omitted iff the formula is satisfiable.

* If satisfied, activate $w$ and one literal twin for each true
  sign. Opposite signs never activate together. Every clause has
  an active literal neighbor, forcing all its twins to zero.
* If $x$ can be omitted, all clause vertices must be inactive and
  each must have an active neighbor outside the closed
  neighborhood of $x$. Thus each clause has an active
  literal. The zero edges between opposite signs prevent any
  conflict, so extend the active signs to a satisfying assignment.

For a satisfiable formula the all-zero transcript therefore stalls.
Every outside probe touches an avoidable center. The two displayed
activations have different answers on the outside edges. For an
unsatisfiable formula $x$ is mandatory here and the single remaining
factor argument completes the policy. The reduction is polynomial
and proves the theorem. Unlike the earlier
[forbidden-pairs test](../product_mandatory.md#3-hardness-with-earlier-zeros),
this construction has no priced prior and needs no multiplicative
perturbation.

## 6. Realization in a single RDF graph

For each binary factor $i$ of value $h_i$ choose fresh IRIs $s_{ia},p_{ib},o_{ic}$
for $a,b,c\in\{0,1\}$. Include the four triples

$$
(s_{ia},p_{ib},o_{ic})\quad\text{where}\quad
a\oplus b\oplus c = 1-h_i .
$$

For every fixed pair of coordinates there is exactly one choice
of the third, independent of $h_i$. Also attach a fixed two-edge
chain with predicate $q$ from $o_{i0}$ through $u_i$ to $t_i$ and
one tag triple at $t_i$ with object `"accepted"@en`. All chain nodes
are fresh. Every factor has seven triples. The graph size, term sets
and **all one- and two-position prefix cardinalities in all six
permutations** are independent of the assignment. This is a direct
$2\times2\times2$ parity switch.

Join the atom $s_{i0}\ p_{i0}\ ?a$ to the tag on $?b$ and require
a positive $q$ path from $?a$ to $?b$. There is exactly one matching
binding when $h_i=1$ and none otherwise. The fixed tag can occur
many times, but only the chain local to $i$ is reachable. A product
row uses two such patterns with disjoint variable names. One can
write the path as a two-step sequence, positive closure or inverse
closure with endpoints swapped. Verify all three and a count variant
using the [generated RDF and query shapes](parity.py).

The visible answer for a positive row even has a fixed typed binding.
No information about the individual inputs follows from an empty
row alone. The parity switch preserves occurrence counts. It changes the
contents of the corresponding ranges and may change graph summaries
outside the stated marginals. A single full scan of
the graph, an isolated membership lookup or a query returning the
individual operands could bypass the restricted information model.
The complete-graph checks in the experiment are separate controls,
never visible to the purchase policy. The reduction does not show
that arbitrary resource prices can be realized as elapsed SPARQL
execution costs on these tiny graphs.
