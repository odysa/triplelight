# Lower bounds from other query answers

A result limit makes some complete responses impossible. This experiment asks
which **additional** original WDBench bags provably exceed 100,000 rows, using
the query text, graph metadata and previous independent reference sizes.
A lower bound can establish this exclusion without enumerating an answer.
It cannot turn a refusal into a success, verify a partial body, or give
an exact cardinality, latency or resource estimate.

[Results and replay](../../../bench/results/wd-injection-bounds/README.md)
include the 2,658-query application, 128,700 tiny inequalities, counterexamples
and a separate nested-OPTIONAL differential on four small graphs. The ledger
is a *conditional* implication from previously certified input sizes. It
does not consult the new HDT jobs, any TripleLight answers or snapshots.

```mermaid
flowchart LR
  subgraph Before
    A[Earlier reference bags and thresholds] --> E[Exclusions observed directly]
    S[Original SELECT text] --> Q[Original trials]
    Q --> T[All statuses including refusals]
  end
  subgraph Added
    S --> G[Two syntax readers]
    G --> B[Positive branch witnesses]
    A --> B
    H[Mapped graph metadata] --> B
    B --> V[Check bindings, coverage and OPTIONAL boundaries]
    V --> C[Disjoint sums and independent products]
    C --> X[Additional excluded bags]
  end
  E --> U[Deduplicated count only]
  X --> U
  T --> L[Unchanged performance ledger]
```

## Which implication is being used?

Consider a finite RDF graph with one copy of each triple and ordinary
SPARQL bag evaluation over this graph. Use only the pinned normalized
`SELECT *` forms. There is no initial binding, aggregation, solution
modifier, graph switch, service, expression or solution filter. Inputs use
absolute IRI constants and variables, which may bind to arbitrary RDF
terms. Require equality of RDF terms here, including the entire IRI.
The reader rejects blank-node patterns and literal query constants.
Algebraic details follow [SPARQL 1.1 sections 18.3–18.6](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra)
and the [sequence erratum](https://www.w3.org/2013/sparql-errata).

For each branch, keep even the variables that projection would hide.

* Translate inverse by exchanging endpoints. Expand a sequence with a
  fresh intermediate variable. Translate unquantified alternatives into
  separate tagged bag branches. Distribute over products subject to a
  branch limit. Two identical branches count twice. A single assignment
  to a branch's visible and hidden variables gives at most one witness
  of that branch.
* Under one `?`, `*` or `+`, an alternative of oriented unit links is an
  endpoint-set relation. Multiple routes between the same two endpoints
  do not give extra occurrences here. An opaque body inside `?` or `*`
  may still justify identity. Refuse any other use of an opaque operator,
  including a negated link. The two readers compare operator positions
  but record no excluded predicate within a negated property set.
* The identity relation for two syntactic variable endpoints uses
  active subjects and objects. Being only a predicate does not suffice.
  At a constant endpoint the explicit constant itself also qualifies,
  even if absent from the graph. The checker excludes source branches
  where a potentially inactive term supplied by another nullable
  constant path or predicate slot can leak into a two-variable nullable
  path without evidence of activity. This also avoids relying on engine
  behavior around supplied bindings.
* Input facts are a positive, single-branch pattern with no optional
  groups and no opaque operator. Each input has a certified lower size,
  including exact sizes and strict row thresholds. Auxiliary facts allow
  one empty assignment, one arbitrary subject per distinct subject, and
  one distinct triple assignment per stored triple. The graph registration
  supplies 92,498,623 subjects and 1,253,567,798 triples. A target never
  uses itself as a size anchor.

### A single witness

Let $S$ be one such source and $T$ a selected positive part of a target
branch. A certificate maps **target** variables to **source** variables or
fixed terms. It preserves target constants and every repeated occurrence.
Each target triple becomes a source atom. A path atom may also follow from
a supported source relation, its inverse, a certified identity, or a
composition of witnessed links. For example, a forced walk of positive
length using only allowed oriented predicates supports a `+` condition.
Transitive closure here is over symbolic terms. It never inserts a
zero-length witness for `+`. The mapping must cover **every variable of
the source**, including hidden sequence witnesses.

For each source assignment, evaluate the mapped terms. Certified atoms
make the result a target assignment. Recover the value of each source
variable using one target variable mapped to it. Thus two distinct source
assignments remain distinct on selected variables. This argument holds
even when variables coincide in value or later projection yields equal
display rows. Projection preserves multiplicity. It would fail after
`DISTINCT`. If each selected assignment can be completed independently
while preserving its selected bindings, then the full target bag has at
least the source size. We need no claim that all target rows arise this
way. [embedding.py](embedding.py) checks these conditions separately
from the search. Both use the same symbolic facts.

For plain conjunctive queries this sufficient condition is classical
variable-onto containment under bag-set semantics. See Chaudhuri and
Vardi, [Optimization of Real Conjunctive Queries, Proposition 7.5](https://www.cs.ucdavis.edu/~green/courses/ecs289f-w10/p59-chaudhuri.pdf#page=10).
Here we apply that witness argument to output limits with explicit path
multiplicities and left-join scope restrictions. We make no completeness
or priority claim for query containment.

### Left joins and the independent right operand

Each selected group must select its entire mandatory part and all
ancestors. A group may have trailing optional children in the original
order. Evaluate a selected child as an **independent right operand**.
Require two further properties at each selected group.

1. Starting from the variables of its mandatory atoms, accumulate the names
   bound by selected children. Each omitted child blocks every as-yet
   unbound name in its *entire* subtree. No later selected child may
   require one of these blocked names.
2. Every variable mentioned both inside the group and anywhere outside
   it must be bound within the group's own selected part. Outside
   includes ancestors and all siblings, even omitted ones.

Induct on the selected tree. Within a selected group, the mandatory part
supplies a compatible solution on its own variables. Each omitted
`OPTIONAL` yields at least one extension, possibly unchanged. Its new
bindings cannot alter any previously bound value or obstruct any later
selected child by rule 1. By induction the independently evaluated bag of
a selected child has a compatible extension of its selected assignment.
Every name that can interact with the current left solution is covered
locally by rule 2. All shared values agree under the single certificate,
so at least one join succeeds. The resulting row still has every selected
binding. This establishes the required completion and injectivity.

Blocking alone misses a nested conflict. Suppose the outer mapping fixes
`?x=a`, the middle required pattern yields two values of `?y` and the
inner optional succeeds only with `?x=e` where `e≠a`. Evaluated on its
own, the middle arm binds `?x=e` in both rows. The outer optional keeps
only the unmatched left row. Substituting `a` before evaluating the inner
optional would manufacture two matches. A second mutation has the same
escaping name in *two omitted* subtrees. Requiring a local boundary proof
also blocks that case. The condition is conservative and differs in
purpose from testing entire queries for well-designedness. See Pérez,
Arenas and Gutiérrez, [Semantics and Complexity of SPARQL](https://marceloarenas.cl/publications/iswc06.pdf).

### Composing lower bounds

A maximum over valid certificates is always safe. A sum or product needs
additional evidence.

* Sum separate tagged bag alternatives. Within a branch, sum a partition
  on one selected variable if every contributing proof binds it to a
  different fixed IRI. Use the maximum per cell. Never add bounds for
  overlapping partitions on different variables.
* Multiply independent mandatory components with disjoint variable sets,
  including predicates and all hidden witnesses. Equal constants do not
  create a binding dependency. Treat an unknown factor as a zero lower
  bound. This gives no proof of emptiness. Trailing optional groups
  preserve at least one output per incoming row.
* [optional.py](optional.py) tries selected root-child subsets of size
  one and two and every longer prefix. It first checks both left-join
  conditions. It then factors the selected positive atoms and proves
  each component separately. These attempts cannot weaken the original
  bound because the algorithm takes a maximum.

[separator.py](separator.py) also tries a dynamic program on up to six
mandatory atoms. For atom subset $U$ of a branch $T$, let
$B(U)=V(U)\cap V(T\setminus U)$. Store a lower bound per tuple of **fixed
IRI** values on $B(U)$. A base cell consists of a checked witness with
every boundary variable fixed, optionally strengthened by a disjoint sum.
For each bipartition $U=L\cup R$, join the two tables on all common
variables. A compatible pair contributes a product to its projection onto
$B(U)$. Distinct joint tuples giving that same projection differ in an
internalized variable, so the corresponding witnesses are disjoint. Add
these products. Take the maximum across decompositions and base proofs.
Induction from the base cells proves each entry. At the root the boundary
is empty, so the single cell bounds the complete mandatory bag. For example,
a two-edge chain with two fixed intermediate terms and respective side
counts $(2,3)$ and $(7,11)$ gives $2\cdot3+7\cdot11=83$.

## Limits

This is an offline audit. Search over assignments and subset tables can
be exponential. We use one deterministic witness per source in the
basic pass, restrict the enhanced tables, and leave unsupported cases
unproved. Checking all clause inequalities on finite masks can expose a
bug but cannot prove universal correctness of an implementation. A wrong
prior reference or graph mapping can propagate into dependent bounds.
The derivation excludes candidate-worker evidence, so comparison to that
worker remains meaningful. Neither the 122 new threshold crossings nor
the 321 nontrivial exact-size checks independently reconstruct a typed bag.

## Scope audit for the previously observed nested issue

[The separate exposure check](scope_risk.py) marks a child when it
mentions a variable also used anywhere outside that child, yet its own
mandatory part need not bind it. This syntactic screen counts 1,291
optional right operands in the 498 original OPTIONAL cases. Two queries
have nested groups. Only one operand is flagged. The flag itself says
nothing about an actual incorrect answer.

For a bag $A$ of partial mappings, consider a left join of $A$ with an
independent copy of $A$, without a join filter. Every row joins itself,
so there are no fallback rows. If $w_i$ is the multiplicity of mapping
$i$ in the support, its total size is

$$
\sum_i w_i^2 + 2\sum_{i<j,\, i\sim j} w_iw_j,
$$

where $i\sim j$ denotes compatibility. This equals $\sum_i w_i$ exactly
when every mapping has multiplicity one and different mappings are
pairwise incompatible. Under those conditions the bag itself is
unchanged, since the only pairs are self-pairs.

The checker recognizes that particular safe shape in the single flagged
original. A unary key anchor has at most one solution per key. An
optional single outgoing property either produces one unbound extension
or one solution for each distinct object of that key. No two distinct
solutions are compatible. Its outer self left-join therefore changes
neither terms nor multiplicities. Even probing this specific copy with
a complete outer mapping must produce exactly its self-match. In the
unbound case there was no object to be restricted away. The earlier
independent typed reference has 192 rows. This check does not re-execute
that query or rule out other errors.

The finite check tries all 19,683 bags of partial assignments to two
variables over two terms with multiplicity at most two. Exactly 35
meet the criterion. It also compares an original synthetic self-join and
its reduced pattern on all 260 tiny graphs. The general
[nested-OPTIONAL counterexamples](../../../bench/results/wd-injection-bounds/scope/README.md)
show why collapsing arbitrary left joins would be unsound.
