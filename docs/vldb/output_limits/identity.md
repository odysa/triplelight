# Counting guaranteed zero-step path witnesses

The [archived union](archived.md) used the engine's disk index for some
row exclusions. A syntactic calculation independently establishes 16 of
them. It also confirms one existing HDT result. Across all 2,658 WDBench
requests, this raises the independent count above 100,000 rows from 836
to **852**. The combined count stays at **998**.

```mermaid
flowchart LR
    subgraph Before
        S[Snapshot probes] --> A[Lower bounds on path answers]
        H[HDT references] --> B[836 independent row exclusions]
    end
    subgraph After
        C[HDT subject and object domains] --> D[Available graph nodes]
        E[Python expression walk] --> F[Identity multiplicity per component]
        G[Independent ARQ syntax] --> F
        F --> I[17 certified answers]
        D --> I
        I --> J[One overlap and 16 new independent witnesses]
        B --> K[852 independent row exclusions]
        J --> K
        A --> L[998 after subtracting all overlaps]
        K --> L
    end
```

## A bag lower bound

Consider SELECT * over mandatory property paths with variable endpoints,
followed by zero or more positive OPTIONAL groups. The restricted syntax
has no filters, subqueries, grouping, slicing or duplicate elimination.
Let $N$ count distinct RDF terms used as subjects or objects in the active graph.
For each path $P$, define the following integer $w(P)$.

| Expression | Weight |
|---|---:|
| A fixed link or a negated property set | 0 |
| Inverse of $P$ | $w(P)$ |
| Alternative of $P$ and $Q$ | $w(P)+w(Q)$ |
| Sequence of $P$ and $Q$ | $w(P)w(Q)$ |
| Zero or one, or zero or more | 1 |
| One or more | $\min(1,w(P))$ |

For every active graph node $a$, the path from $a$ to itself has at least
$w(P)$ occurrences. This follows by induction under
[SPARQL 1.1 path evaluation](https://www.w3.org/TR/sparql11-query/#evalPP).
Inversion exchanges two equal endpoints. Alternative is multiset union.
For a sequence, retain only the hidden intermediate binding $a$.
The join multiplies its two multiplicities and projecting the intermediate
preserves the copies. Zero or one and star supply the identity.
A positive child weight witnesses one application of a plus operand.
The repetition operators use Boolean endpoint membership. Further
witnesses inside them cannot increase the guaranteed weight.

Take the undirected graph of mandatory endpoint variables, including
self-edges. Let it have $c$ connected components and at least one edge.
Choose one active term per component, allowing the same term in different
components, and bind every endpoint in that component to its chosen term.
Each assignment is compatible across all mandatory factors, with
multiplicity at least their product. Every assignment differs on a
projected mandatory variable. The matching or unmatched branch of each
trailing OPTIONAL preserves at least one extension per incoming mapping.
Hence the result length satisfies

$$
 |Q(G)| \;\ge\; N^c\prod_{e}w(P_e).
$$

Count repeated clauses separately. Sharing a variable connects components.
A mandatory constant, plain variable predicate or zero weight makes this
particular proof inapplicable. The implementation also rejects a mandatory
clause after an OPTIONAL. The argument concerns positive trailing groups
and makes no statement about errors in arbitrary left-join conditions.

**Tightness.** For any $N>0$, populate the active domain with a self-edge
on each of $N$ distinct IRIs using one fresh predicate. In a mandatory
conjunction of positive paths with fixed links the query predicates are
absent. Induction gives only diagonal endpoint pairs with the stated
weights, making the bound exact. This construction excludes negated
property sets and OPTIONAL extensions. For example, two nullable
alternatives have weight two, a sequence of two such expressions has
weight four, and their repetition admits just one identity pair per node.

## Independent domain and overlap

The [mapped HDT receipt](../../../bench/results/crj-closed/oversize-hdt.json)
has 92,498,623 subjects and 305,877,616 objects with 33,580,954 shared terms.
Their union gives **364,795,285** active nodes. This arithmetic counts
a term in the shared section once. Other IDs stay local to their own role.
The [55-replacement mapping and disk crosscheck](../../crj-path-volumes.md)
establish the same domain size. The certificate uses the HDT counts only.
Predicate-only terms do not enter the domain. Object-only literals and
blank nodes do.

The [token parser](identity.py) and [ARQ visitor](Identity.java) agree on
all 660 path and 539 conjunctive-path requests. The 17 eligible cases
are all single-path questions. Fifteen have weight one and two have
weight two from alternative identity witnesses. At least **6,931,110,415**
row occurrences follow over those separate answers, including at least
729,590,570 in each weight-two case. This is a sum of lower bounds.
All 17 exceed the ordinary row cap and the relaxed [JSON minimum](README.md).
Each would also exceed 1 GiB under the full-buffer model. The tests supply
no timing estimate or additional answer credit.

The [replay](../../../bench/results/wd-output-limits/identity.json) verifies
that every new bound is compatible with earlier exact evidence. One
eligible question already has an independent exact path count.
Sixteen previously relied on the snapshot proof. This leaves ceilings of
**1,806** deliveries and **1,777** original comparisons from independent
evidence alone. Each meeting run now has 364 independently excluded
memory refusals. The same-snapshot proof adds 144 more. The earlier
four-job scores and the combined ceilings of 1,660 and 1,631 stay fixed.

## Verification

The [ARQ checks](../../../bench/results/wd-output-limits/identity-check.json)
run 279 SELECTs on each of three graphs. Each fixture checks every
component assignment and its required multiplicity. The graphs are empty,
a five-node graph containing a blank node and an object-only literal but
no queried positive label, and the same graph with extra arcs including
cycles and self-edges. The first two also check equality on the designated
tight cases. All 837 checks passed. Separately, the matrix test covers
all 256 pairs of directed two-node relations with 125 path expressions
each. It checks the diagonal lower bounds and tightness on empty relations.

The published replay needs only the [pinned checkout](README.md#replay).
To regenerate the independent checks use Java 17 and the same 32 pinned
jars under `$TOOL/lib`. No graph download is required. Keep the graph
fixtures temporary and publish aggregate counts and digests only.

```sh
P=bench/results/wd-output-limits
OUT=$(mktemp -d)
python3 -B -m unittest docs.vldb.output_limits.test_identity
python3 -B -m docs.vldb.output_limits.identity_report "$CHECKOUT" "$OUT/identity.json"
cmp "$P/identity.json" "$OUT/identity.json"
python3 -B -m docs.vldb.output_limits.identity_check "$CHECKOUT" "$TOOL" "$OUT/identity-check.json"
cmp "$P/identity-check.json" "$OUT/identity-check.json"
```

The [joint audit](injection.md) checks overlap with the 122 branch witnesses and preserves these original totals.
