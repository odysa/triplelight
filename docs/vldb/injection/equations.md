# Combining component counts across SPARQL result bags

Suppose one query counts all pairs of independent witnesses of shapes
$A,B$, and another counts pairs of shapes $B,C$. Their positive lengths
determine the ratio $A/C$ even if none of the isolated lengths is known.
For instance, $AB=6,BC=9$ and $AX+CX=25$ imply $AX=10,CX=15$.
The shared $X$ can be absent in a different instance. A sound rewrite
must still give zero on both sides in that case.

This is a **post hoc** study of exact lengths. It uses offline references.
No new graph evaluation is necessary. It keeps the earlier interval
predictions and the [HDT diagnostic](../../../bench/results/wd-cardinality-paths/RESULTS.md)
separate. The method checks arithmetic agreement of bag lengths.
It cannot establish typed answer identity or turn a failed request into
a completed request.

```mermaid
flowchart LR
  subgraph Earlier
    I[Mandatory witnesses] --> B[Projection intervals]
    B --> E[Exact when bounds meet]
  end
  subgraph Here
    T[Positive bag patterns] --> Q[Tagged sums of independent factors]
    O[Measured lengths] --> M[Positive products and zero sets]
    Q --> M
    M --> R[Group proportional products]
    R --> L[Linear consequences of measured sums]
    L -->|New exact terms| M
    L --> C[Additional length checks]
    E -->|Separate ablation| C
  end
```

## Relation to prior work

The algebra of sums and products for positive queries is standard.
See [Green, Karvounarakis and Tannen, PODS 2007](https://www.cs.ucdavis.edu/~green/papers/pods07.pdf).
Kwiecień, Marcinkowski and Ostropolski-Nalewaja give a component-exponent
span criterion for bag determinacy of Boolean conjunctive queries
([PODS 2022](https://doi.org/10.1145/3517804.3524168),
[Observations 28–30 and Lemma 31](https://arxiv.org/pdf/2112.12742#page=6)).
That paper concerns determination across structures and includes an
undecidability result for unions. Here the observations are particular
measured values. We extend the simple product calculation to proportional
terms in tagged sums, retain an explicit zero test, and state exactly
which consequences are complete under a real-valued relaxation. We make
no novelty claim for exponent span or the general method of solving
linear equations.

## Which variables survive?

We reuse the [positive grammar](projections.md) on the frozen `SELECT *`
queries. Every branch must be free of optionals, filters, bindings,
solution modifiers and opaque or unsafe path constructs. Retain fresh
intermediate variables of sequences and separate branches of alternatives.
Under a repeated or optional path operator, the admitted choices remain
a set on endpoints. No result term is identified by a numeric or string
value comparison.

A variable that appears in different atoms connects those atoms,
including when it occurs in predicate position. Fixed IRIs do not have
to be chosen and never connect two components by themselves. The
[compiler](factor_forms.py) optionally removes an atom implied by the
remaining facts if its removal preserves **all** variables. Hidden
witnesses are never discarded in this step. This is sound because each
full assignment has a Boolean truth value per atom. Removing a repeated
identical atom also preserves that value.

Each connected component has a nonnegative integer cardinality $x_i$.
Two components share an indeterminate only when a consistent renaming
preserves every role, constant and admitted operation, possibly after
reversing both endpoints and all link directions of a closure. A
self-pair of a star or zero-or-one path is Boolean true on a fixed
constant and an active-domain test on a variable. The latter test has
the same size across labels, even if the graph has predicate-only IRIs.
The implementation sorts exact encodings over candidate renamings.
If a color class search exceeds 4,096 permutations, it keeps one
injective renaming and may miss identities.

An assignment to one component is freely combinable with an assignment
to any disjoint component. A branch with exponent vector $t$ therefore
contributes $x^t=\prod_i x_i^{t_i}$. Isomorphic, independent copies give
powers. Tagged branches add, even if visible outputs are identical.
Ordinary projection preserves total bag mass. The exact answer size is
a polynomial in the $x_i$ with nonnegative integer coefficients.

## Exact identities under observed products

Consider **only** a feasible finite set of pure-product equations
$x^e=n_e$, where $n_e\ge 0$. Relax components to independent real
variables $x_i\ge 0$ except for the displayed constraints. Let $E$
have one row $e$ per positive observation. Let $F$ be the union of
their supports. For every zero observation, keep the residual support
$Z_e=\operatorname{supp}(e)\setminus F$. Feasibility precludes an
empty $Z_e$.

**Criterion.** A term $x^t$ is identically zero exactly when some
$Z_e\subseteq\operatorname{supp}(t)$. Among surviving terms, form
classes by $t-u\in\operatorname{rowspan}_{\mathbb Q} E$. Within a class
with representative $u$, choose integers $a_e$ and $D>0$ so that
$D(t-u)=\sum_{n_e>0} a_e e$. Substitute

$$
x^t = r_{t,u}\, x^u,\qquad
r_{t,u} = \left(\prod_{n_e>0} n_e^{a_e}\right)^{1/D}.
$$

Two signed polynomials agree on every feasible real point exactly when
the resulting weighted coefficient sums agree in every class. The
constant is represented by exponent zero.

**Proof.** All coordinates in $F$ are positive. Each zero equation
forces at least one of its remaining coordinates to vanish. Conversely,
given a candidate support with no complete forbidden $Z_e$, choose all
of $F$ and that support positive and set the rest to zero. A feasible
point already supplies values on $F$. The other selected coordinates
can be assigned one. This makes the candidate term positive and
preserves every equation.

Within one class, all exponents on coordinates outside $F$ are equal.
Cancellation uses only the coordinates in $F$, so the ratio identity
persists even if a shared free factor vanishes. The positive root is
unique. The resulting weighted sums therefore suffice.

For necessity, subtract the two polynomials. For each surviving class
fix a feasible support as above containing its representative.
Discard terms that vanish on this support and restrict the exponent
columns and $E$ to the selected coordinates. This does not identify
any new classes. Deleted columns of the retained exponents and of $E$
were all zero. For integer rows, rational and real span membership
agree by elimination. In the positive coordinates, every point has form
$x=x_0\exp(z)$ componentwise with $Ez=0$, for any one feasible $x_0$ on
this support. Distinct classes restrict to distinct linear forms on
$\ker E$. For the finite set of classes, choose $v$ in the kernel
outside their pairwise equality hyperplanes. On $z=sv$ the resulting
exponentials have distinct rates. Their linear independence follows
by dividing by the fastest growing exponential and taking
$s\to+\infty$, then repeating. A single class needs no separation.
Hence each surviving class has zero weighted coefficient in the
difference. The argument applies to every original surviving class.

This describes the exact boundary for pure-product observations in the
stated real model. It does **not** characterize every consequence on
integer counts. For instance $AB=1$ forces $A=B=1$ on nonnegative
integers but permits $A=2,B=1/2$ in the relaxation. Some numeric
assignments also have no realizing RDF graph.

## Exact arithmetic and the combined rule

For a feasible integer instance, $r_{t,u}$ is rational, since all
coordinates used in the exponent difference belong to $F$. Reduce
the numerator and denominator of the powered ratio by their greatest
common divisor. Both must be perfect $D$th powers. The
[implementation](factor_span.py) checks exact integer powers and roots,
never floating-point logarithms. Sparse rational elimination retains
a representation in the original rows and checks dependent equations.

Add the observed sums and the unit equation after reducing every term.
A target in their row span then has a known value. A nonnegative sum
with zero residual forces every remaining term to zero. A strictly
positive residual forces every factor shared by all the remaining terms
positive. A single remaining term must have an integral quotient.
Feed uniquely determined products back to the previous calculation.
[Each productive pass](factor_counts.py) fixes a new product or
certifies another positive factor. There are finitely many requested
products, single factors and observations. All checks reject
inconsistent numeric premises.

The combined rule need not find all consequences of **sum** constraints.
With $X+Y=2$ and $XY=1$, nonnegative reals force $X=Y=1$, yet the
linear equations after product reduction cannot separate
them. Sparse elimination and exact powers can still have large
intermediate coefficients. This is an offline reference technique.
