# Exact residual cardinalities with dynamically separated BGPs

This is a reference interpreter for original WDBench `SELECT *` forms.
Its purpose is to check bag cardinalities, including cases which would
be expensive to materialize. The interpreter emits no bindings. No count
changes a timeout, memory refusal or missing typed answer.

The [earlier study](hdt.md) combines a graph-wide subject scan with a
fixed-order residual interpreter. The latter handles repeated variables
and trailing optional basic graph patterns but restricts products to
signed 64-bit. It can consume one iterator per prefix even for independent
branches. Here we compare two interpreters that share recognition, ordering,
arbitrary-precision arithmetic and memoization. One adds a conditional
factorization step. Both operate on the same mapped numeric triples.

```mermaid
flowchart TD
    Q[Original SELECT] --> P[ARQ syntax and restricted algebra]
    P --> U[Single residual]
    U --> S[Join next triple or enter one OPTIONAL]
    S --> U
    P --> A[Separated residual]
    A --> G[Components over unbound names]
    G -->|Connected| J[Join next triple or enter one OPTIONAL]
    J --> A
    G -->|Separated| X[Product of restricted residuals]
    X --> A
    U --> T[Independent size or recorded refusal]
    A --> T
```

## Fragment and units

A task consists of a required basic graph pattern `R`, a sequence `A`
of flat optional basic graph patterns, and a partial mapping `μ`. The
initial required and optional blocks are nonempty. Every predicate is a
fixed IRI, and endpoint terms are variables or IRIs. The graph is an RDF
set with simple matching. Projection, grouping, path constructors, named
graphs, nested optionals, joins after the first optional, blank-node pattern
labels, filters, assignments and variable predicates are outside the
fragment. Existing [size syntax](../../../bench/vldb/crj/reference/sizes/SizeShape.java)
handles the outer form. The residual compiler additionally checks predicates,
variable classes and widths.

A solution to a positive BGP assigns every one of its names. A fully bound
atom can still reject the mapping. A syntactically repeated atom in the
same BGP constrains the same RDF fact and adds no multiplicity. Distinct
witness assignments count separately. No equality test identifies numeric
literals by value. Repeated positions require RDF term identity after
dictionary role normalization, including shared subject/object IDs.
One unit is one output mapping occurrence under bag semantics.

## Conditional product

Fix an incoming mapping `μ`. Give each required atom its own hyperedge.
Give each trailing optional block **one indivisible hyperedge** containing
all names used by that entire block. Remove already bound names from every
edge. Two edges belong to the same component when linked by a chain of
overlapping remaining names. Keep empty edges as separate components.
A task's component restriction contains its selected required atoms and
selected optional blocks in their original relative order.

**Claim.** The cardinality for this fixed incoming row is the product of
component cardinalities with that same mapping. This includes components
with no required atoms.

**Proof.** Before the first optional, the required atoms of distinct
components agree on any shared input values and have disjoint unbound
names. Compatible choices combine freely. A failed fully bound atom makes
the whole product zero. A component without required atoms initially
contributes exactly the incoming row. Suppose the intermediate result is
the Cartesian product of the component bags, with `μ` included only once.
The next optional belongs to one component. Every binding that could
restrict its right operand is an initial bound name or was introduced by
that same component. Thus a match replaces that component's row with
each compatible extension, multiplying prior multiplicity. Absence of a
match keeps it once, independently of the other components. This preserves
the product, proving the claim by induction over all the optional blocks.

Treating the individual atoms of an optional as separate left joins would
be unsound. For example, let one atom have two matches and a disconnected
second one have none. The block has no match and contributes one unchanged
row. Splitting the block would incorrectly contribute two. Another unsafe
shortcut is to treat names from a failed optional as certainly bound.
A later optional may introduce those names for the first time.

## Recurrence and compiler

An empty residual contributes one. An unresolved product evaluates both
children on the same incoming values. The evaluator can stop on an exact
zero. When required atoms remain, select a triple and sum the residual
size after each compatible match. The compiler prefers shared bound terms,
then fewer free positions and lower HDT estimates. Estimates assign
order only. Every hit contributing a unit is checked against all three
positions. When no newly assigned variable is live in the suffix,
multiply the number of compatible hits by the common continuation size.

With no required atoms, enter the first optional by making **all** of
its atoms required and retaining the later optionals. Any fully successful
right match has at least one continuation, because every later operation
is an optional BGP. Thus this branch contributes zero exactly when the
right block failed. Only in that case evaluate the remaining optional
suffix under the unchanged input mapping. This step allows the previously
indivisible arm to factor after the guard is installed. A later filter,
correlated expression, or mandatory atom would invalidate the positivity
argument. No interrupted branch is a zero.

The finite plan indexes each residual by its required-atom mask, remaining
optional mask and the subset of **live currently bound** names. The two
branches of a left join can therefore use different continuations.
Unbound is distinct from all dictionary IDs. At a fixed node, two incoming
mappings agreeing on these live values have the same residual count, by
induction over the recurrence above. Unused values cannot restrict any
later atom. Each completed closed residual has a private slot. Nodes with
one or two live values compete for a direct-mapped 65,536-slot table
keyed by the node and all those values, with equality after hashing.
A collision evicts an earlier value only. Wider separators run without
caching. The collision experiment sets the shared table to a single slot
on the tiny graph only.

The [compiler](../../../bench/vldb/crj/reference/residual/SeparatorPlan.java)
allows 62 atoms, 62 named bindings and 8,192 nodes. Conditional presence
can require many plans even on short queries. The [evaluator](../../../bench/vldb/crj/reference/residual/SeparatorCount.java)
uses exact arbitrary-precision products and sums, subject to a cooperative
2.5 second per-cell deadline, 20 million iterator setups including
estimates, 150 million consumed hits and 200 million recursive calls.
Iterator internals and temporary memory outside the Java heap are unmetered.
A deadline, work limit, syntax refusal or width limit yields no size.
The outer wall budget protects against blocking library calls and unfinished
captures, which must be preserved separately.

No worst-case speedup follows. A factorization may introduce plan nodes,
extra calls and cache evictions. A split may choose a costly component
first, even when a cheap early failure exists in a different component.
The two arms are evidence about search work and independent size coverage.
Elapsed differences under the shared JVM and warmed graph do not establish
a native query performance result.

## Delayed reuse and a separation in iterator work

Consider one required atom `?s anchor fixed` with unique subject `a`.
It is followed by `k` one-triple optional groups `?s p ?x_i`, and
only then by `k` groups `?x_i r ?u_i` in the same index order.
All indexed variables are distinct. Let `a` have `n` different
`p` neighbors, each with one `r` hit. With `n ≥ 2` and `k ≥ 4` the
bag cardinality is `n^k`.

Remove finite implementation caps for this argument. Count only consumed
RDF hits. Hold fixed the specified chronological interpreter, which
neither factors independent blocks nor represents a remaining live
domain symbolically. The unsplit interpreter has at least `n^k` hits.
The first `k−1` optional groups introduce `n^(k−1)` distinct assignments.
Each introduced name is live for a later group. No complete prefix
inputs coincide, and the last early group still has at least `k−1` live
names, beyond the two-value cache. Its `n` compatible hits must be
visited for each of those prefixes. Last-use folding cannot discard
the new name that the delayed group needs.

Before binding `?s`, the first `k` groups belong to one component.
After the unique required match their only common argument is fixed.
Each delayed group now belongs to the same component as its earlier
partner. The separated interpreter visits at most `1 + 2kn` hits,
including the required match. This is a separation for **the stated
evaluation rules**. It gives no lower bound for arbitrary SPARQL engines.
It omits plan construction, cost inside library seeks, integer bit
complexity and any materialization or serialization. Both reference
interpreters count only.

The finite fixture uses the existing 21 triples. The unique `?s p a`
match has subject `a`. Its four `p` successors have outgoing `p`
degrees 4, 1, 2 and 0, so the generalized multiplicity per pair is
`4+1+2+max(1,0)=8`. Widths 1 through 7 require exact counts `8^k`,
at most `1 + 11k` hits for the separated interpreter and at least
`4^k` for the unsplit interpreter. The generator checks the first three
widths by explicit bag enumeration and every width by degree arithmetic.
The same bounds must hold when the direct-mapped memo has a single slot.

### Exact state counts for this compiler

A second separation concerns the compiler itself. For this count only,
consider its uncapped expansion. It always builds both success and failure
arcs of each optional before execution. It neither reasons about actual
data values nor removes provably successful arms. Each atom occurrence and
each optional block has its own bit. These are **compiled states**,
including arcs that need never be taken on the particular fixture.

Immediately before early optional `i+1`, the compiler has one state for
each subset of the first `i` newly bound names. The subject is still
live and bound. All `i` earlier names remain syntactically live because
their delayed arms have not yet been entered. Each such subset contributes
one optional and one extension node. After the first `k` arms, each
suffix with `j` delayed groups left has one state for each subset of its
`j` potentially bound names. Earlier names have ceased to be live and
are removed from the key. Again each subset contributes exactly two
nodes. All equal keys are interned, different positions have different
remaining masks, and there is one initial extension and one empty node.
Thus the chronological compiler builds

$$
 2\sum_{i=0}^{k-1} 2^i + 2\sum_{j=1}^k 2^j + 2 = 6\cdot2^k - 4
$$

nodes. The separated compiler builds `k−1` product nodes. Each of the
`k` fragments has one early optional, its one extension, and two
bound-or-unbound states for the delayed optional with their respective
extensions. The shared empty node and initial extension bring the total
to `7k+1`. This counts the stated compiler's plan space, with no claim
that a lazy compiler would have to build the same states.

```mermaid
flowchart LR
  A[Unique required subject] --> B[Chronological expansion]
  B --> C[All subsets of earlier bound names remain live]
  C --> E[8192 node guard reached at width 11]
  A --> F[Remove the bound separator]
  F --> G[One independent fragment per pair]
  G --> H[78 plan nodes at width 11]
```

At width 11 the uncapped chronological plan would have 12,284 nodes.
The registered implementation stops at 8,192 without evaluating a
partial plan. The separated plan uses 78 nodes. Width 30 includes 61
atoms and 61 variables within the explicit width limits, and yields an
exact `8^30 = 2^90` result with 211 separated nodes. The two stress
controls are separate from the ordinary 3,432-case tiny suite.
