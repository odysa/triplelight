# Which count probes can never be avoided?

A reference checker can see the query shapes before seeing a single
row of data. It may even have verified some lengths already. Can it
decide which further **complete counts every sound solution must buy**,
regardless of how expensive they turn out to be? This note characterizes
that set, gives a complexity boundary at two factors, and uses it to
separate two classes of hidden-price instances. The [replay](../../../bench/results/wd-product-probes/mandatory.md)
also shows why an optimal *number* of requests can still incur excess work.

```mermaid
flowchart LR
  subgraph Earlier
    E["All outcomes and prices"] --> C["Minimum certificate for that outcome"]
  end
  subgraph Here
    R["Catalog and prior responses"] --> S{"Remove inferred products"}
    S --> P["Find feasible dependence circuits"]
    S --> N["Find competing zero witnesses"]
    P --> T["Every other pending label is mandatory"]
    N --> T
    T -->|buy and update| S
    T --> U["Unresolved after closure"]
    U --> F["Heuristic prices only in replay"]
  end
```

## 1. Domain and quantifiers

Adopt the [full vector model](product_probes.md). A row with known
nonzero integer exponent vector $e_i\ge0$ has support $S_i$ and returns
$v_i=x^{e_i}$ for one nonnegative real vector $x$. There are $n$ rows,
each with at most $d$ distinct factors. A certificate for one answer vector
is a set of probes whose answers force every row over this domain. Earlier
answers $K$ are given for free and assumed consistent. A *mandatory*
pending row belongs to **every** certificate on **every** completion
consistent with $K$. An *optional* one can be omitted on some completion,
though its value is still undetermined by $K$. Set aside any already
implied rows as a third class.

This is a relaxation of the problem of verifying SPARQL bag lengths.
A real-valued counterexample to inference may disappear when requiring
integers or a shared graph. For example $xy=1$ leaves $x$ free here.
The replay uses integer witnesses and refuses inexact roots, truncated
search or inconsistent evidence. We give no complexity result for full
SPARQL, no claim about the elapsed cost of a particular plan, and no
access to partially explored frontiers in this model.

[Querying mandatory elements under uncertainty](https://drops.dagstuhl.de/storage/00lipics/lipics-vol244-esa2022/LIPIcs.ESA.2022.49/LIPIcs.ESA.2022.49.pdf#page=7)
and comparing [priced information](https://doi.org/10.1006/jcss.2002.1828)
with a certificate are established ideas. Our problem concerns the joint
sign and rank constraints of product recovery. We vary an important
assumption in section 4, hiding the price of each answer until the probe is paid.

## 2. Exact conditional tests

Let $F_0$ be the union of supports of the known positives, and
$V_i=S_i\setminus F_0$ the residual support of row $i$. Take the
distinct inclusion-minimal $V_z$ among prior zero rows as *blockers*.
No blocker is empty. A set $A$ of remaining factors can be switched
on simultaneously iff it contains no blocker. In any compatible
completion, retain the factors in $F_0$, set the factors of $A$ to one
and the rest to zero. This preserves all known responses. In particular
the individually possible positive rows, called live rows, are exactly
those whose residual contains no blocker.

First infer every row in the rational span of known positive exponents
and every nonlive row. The span uses the positive-root identity in
[the certificate proof](product_probes.md#2-the-cheapest-certificate).
Every other unobserved row is pending.

A live row with nonempty residual can take either sign. If a row is
wholly on $F_0$ but independent of the known span, set all remaining
factors to zero and perturb the logarithms on $F_0$ within the kernel
of the known rows to vary it.

To test omission of a pending $i$, giving the verifier every answer
except $i$ can only help. The [offline characterization](product_probes.md#2-the-cheapest-certificate)
then gives two separate tests.

**Positive omission.** There must be a circuit of exponent rows
containing $i$ whose joint residual support avoids all blockers.
Indeed an omitted positive row lies in the span of the other positives,
so a minimal dependence containing $i$ exists. Conversely activate
exactly the union of the circuit's residuals. The other circuit members
suffice to recover its positive value. Known positive rows can occur
in that circuit and cost nothing.

The [search](product_mandatory.py) first computes a basis of live rows
and the fundamental circuit of each nonbasis row. Every row in a
dependence belongs to some fundamental circuit. For a basis member
this follows by expanding the nonbasis terms of the dependence in
the basis and inspecting its nonzero coefficient. Mark all pending
members of blocker-free circuits as omittable. If a remaining pending
member lies on any circuit, take a blocker $B$ in the union of one
such fundamental circuit. Branch on each $x\in B$, deleting all rows
that use $x$, then take the union of the answers. Every feasible
completion excludes at least one $x$ in $B$. No feasible witness is
lost. Every branch removes at least one row and no descendant can
branch on $B$ again. With $z$ blockers and $d\ge2$ this gives
$O(d^z)$ rational rank systems before memoization. At $d=1$ no live
row meets a blocker. The implementation rejects a search exceeding
100,000 rank systems per classification.

**Zero omission.** Choose $x\in V_i$, and $k\ne i$ with $x\in V_k$.
For each $y\in V_k\setminus V_i$, choose one live row covering $y$
but avoiding $x$. The union of these chosen residuals must contain no
blocker. This witness omits $i$ when it is zero. Switch on the chosen
supports while leaving $x$ off. The other positives certify that every
factor of $k$ outside $i$ is positive. Since $v_k=0$, at least one
shared factor vanishes. Conversely let $F$ be the union of **all**
positive supports on a completion omitting zero $i$. Some other zero
$k$ must have nonempty $S_k\setminus F\subseteq S_i\setminus F$
by the offline theorem. Pick $x$ in that residual and select positive
witnesses for each required $y$. There are at most $d-1$ such
witnesses. Enumeration is polynomial for fixed $d$. The implementation
has a separate 100,000 support-state limit and rejects overflow.

With no observed zeros the first test reduces to removing a row and
checking whether rank drops. The second simplifies as well. Write
$C_y$ for the rows using factor $y$. A mandatory label is exactly a
row whose deletion lowers rank and which satisfies the following
condition.

> For every $x\in V_i$ and every other row $k$ using $x$, some
> $y\in S_k\setminus S_i$ satisfies $C_y\subseteq C_x$.

Indeed all rows avoiding $x$ can then be positive simultaneously.
An already forced positive $y$ always has a prior row avoiding $x$.
For width two even with blockers, at most one live covering row is
needed, so the zero test remains simple. The positive test can become
hard even then.

## 3. Hardness with earlier zeros

**Theorem.** Deciding whether a particular unobserved label is mandatory
is coNP-complete even for squarefree pairs on a simple bipartite graph
with prior answers on a matching, all values either $0$ or $4$.
The decision of positive omission is NP-complete in the same family.

Membership follows by guessing an activating subset of factors and
checking support inclusions and exact rank on the corresponding positive
rows. Matching priors here are always consistent. For general exponent
rows the same argument applies under the consistency promise.

For hardness we use a [forbidden-pairs path](https://doi.org/10.1016/j.dam.2009.03.018)
construction. This classical path problem is prior work. We give the
[full reduction](product_blockers.py) because the bipartition, matching
and positive anchors are constraints on the actual product catalog.

Start at an even vertex $s$. Use a series of stages, each with even
entrance and exit, identifying consecutive exit and entrance vertices.
Each internal vertex is fresh.

1. For each variable of a 3-CNF use two internally disjoint paths,
   choosing false or true. Each starts with an odd vertex. On the path
   for one value, add an even vertex $z_\ell$ and another odd vertex
   for each literal occurrence $\ell$ made false by that value. End
   both paths at the stage exit.
2. For each clause add three paths of length two, one through an odd
   vertex $u_\ell$ per literal occurrence. Add the prior edge
   $z_\ell u_\ell$ of value zero for each occurrence.
3. Attach an odd terminal $t$ to the final exit. Attach two fresh
   pendant edges of value four at $s$ and $t$, forcing both endpoints
   positive. Add the unobserved target $st$.

The prior edges form a matching. All other stage and terminal edges
are unobserved. Every edge represents the product of its endpoint
variables.

In a satisfying assignment activate the chosen variable paths, one true
literal path per clause, both terminal edges to the leaves, and the
final link to $t$. Give active vertices value two and the rest zero.
Every prior constraint holds. An active path from $s$ to $t$ avoiding
the target has odd length. The product of its odd-numbered answers
divided by the product of its even-numbered answers is exactly $st$.
So the target can be omitted.

Conversely any active simple path joining the anchors without the
target must choose one branch at every stage. A prior zero edge
is unusable and its endpoints cannot both be active. The selected
variable branches therefore satisfy the selected literal of each
clause. For an unsatisfiable formula take **any** completion and
remove the target. The positive component containing $s$ excludes $t$.
Multiply the even vertices of this component by two and the odd
vertices by one half. Every other positive product is unchanged and
every zero keeps a zero factor. The target changes. It is mandatory.
This perturbation uses the real domain. It gives no corresponding
hardness proof over positive integers.

At fixed posted prices this also creates a gap for the **minimum over
compatible completions** of the remaining certificate price. Give the
target cost $M>n$ and all other unpaid edges cost one. A satisfying
formula yields a price below $n$, an unsatisfiable one a price at least
$M$. Arbitrarily large polynomial gaps are possible using binary
prices. For a *given* complete vector the cheapest certificate remains
polynomial-time by basis and residual selection.

## 4. Hidden independent probe prices

Suppose every request succeeds. Arbitrary strictly positive prices are
fixed before any random choices and independent of the response model.
A probe reveals its price only after charging it. The solver has to be
exact on every input. The comparator pays only for a sufficient subset
in addition to the free priors.

Close the transcript by inferring all forced answers and buying all
currently mandatory labels, repeating until resolved or stalled. An
unpaid mandatory label stays mandatory after any other observations.
Indeed any certificate omitting it with those extra observations,
together with those observations, would have sufficed earlier. The
same argument shows it cannot become inferred before it is bought.
Inferred rows add no information. Hence for a fixed completion the
purchased set is independent of the order of mandatory purchases.
Each step of one ordering must eventually occur in the other ordering
unless already paid.

**Dichotomy.** If this closure solves every compatible completion it
attains the exact optimum at every price vector. Otherwise no
zero-error randomized algorithm has a finite worst-case expected
competitive ratio, even against oblivious inputs.

For the first assertion, every purchased row is needed in *every*
certificate on the true completion, by the same augmentation argument.
For the second, take one stalled transcript, giving unit cost to all
closure purchases. Any exact terminating strategy must eventually
probe outside this purchased set. Otherwise two compatible completions
with different unresolved answers would be indistinguishable. Some
first outside probe $i$ has positive probability, including the
possibility of wasting a probe on an inferred row. Pick a completion
of that same transcript admitting a certificate omitting $i$. This
is possible by stalling or by inference. Give $i$ hidden price $M$
and all other labels price one. Until the first outside probe the
distribution of observations and costs is unchanged, so its probability
of being $i$ is independent of $M$. Expected cost grows without bound
and the comparator pays at most $n$. The chosen completion and price
vector depend on the strategy, never on the realized coins.

Posted prices or known relationships between prices and values change
the information available in this argument. Failed probes also require
a separate policy. We retain these failures in the replay below.

## 5. Exactly the solvable catalogs at width two

With no prior values, support size at most two and arbitrary positive
powers, the finite-ratio catalogs have a direct test.

* All supports are distinct.
* In each pair support at least one endpoint appears nowhere else,
  counting unary rows as well.

Equivalently they consist of disjoint stars with an optional single
unary at the center, plus isolated unary rows.

**Sufficiency.** A star without a unary has mandatory rows. Each
private leaf makes its row independent, and prevents its residual
being covered by a different zero. With a center unary that row is
mandatory first by the incidence test. If zero it settles the star,
otherwise the remaining edges are individually necessary. A single
edge and isolated unary obey the same rule.

**Obstructions.** A dependence among exponent rows already prevents
success on the all-positive completion. Every member of a circuit can
be omitted on that input. The mandatory purchases are all coloops,
meaning rows whose deletion lowers rank. They cannot span a circuit
member, since such a representation would contradict their own
independence from the other rows. This excludes duplicate unaries
and a pair between two endpoints both having unaries.

For a repeated pair with neither endpoint unary, choose all factors
zero. For one with exactly one unary, activate just that unary factor.
In both cases the repeated pair supplies multiple representatives
of the same minimal nonempty zero residual. No representative of
that residual is necessary on this completion, yet some representative
is required. Closure cannot solve it.

It remains to consider distinct supports. Components use disjoint
factors. Each nonempty component needs at least one mandatory row
initially, since observing other components cannot help. By the
incidence condition, a mandatory unary at $x$ requires each neighbor
of $x$ to occur only with $x$. Distinct supports make them private
leaves. A mandatory pair $xy$ rules out a unary at either endpoint,
and requires every other neighbor of each endpoint to occur only with
that endpoint. The component is then a star, or two nonempty stars
joined by the central edge $xy$.

In the latter case only that central edge can be mandatory initially.
If it returns zero, all leaf rows are still undetermined. To omit a
given leaf row on the $x$ side, make a leaf product on the $y$ side
positive, which forces $x=0$. The symmetric choice works on the other
side. Thus no further purchase is mandatory. The central-zero
completion stalls. This proves necessity.

## 6. What the checker actually buys

The [prefix routine](product_prefix.py) also accepts an unavailable
response. It removes that label as a target and as a source of
information. A successful mandatory purchase remains necessary in
the reduced successful problem. Otherwise adding back all missing
rows as observations on a compatible full completion would contradict
its earlier necessity. This statement concerns an existing full
witness. It does not infer anything about a failed query's answer.

The [WDBench replay](../../../bench/results/wd-product-probes/mandatory.md)
charges every historical failure even when a policy could have
skipped it. It measures the price of complete successful responses
in a frozen trace. None of the proofs predicts which experimental
queries will time out.
