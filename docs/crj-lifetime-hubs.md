# Ordered weighted path demand on a tree

A sparse [tree support](crj-lifetime-tree.md) can be realized as
a weighted endpoint relation on a very simple traversal graph.
With `L=2^h` leaves, source-major replay needs `L+4` simultaneous
distinct positive arrivals. A centroid schedule attains the exact
minimum `2h+4`. The two schedules perform exactly the same
per-cell paired BFS events and return the same weighted answer.

This example separates *orders* on a fixed graph. It does not give
an online impossibility result on RDF paths. The hidden binary
increments of the abstract [lower bound](crj-lifetime-tree.md#deterministic-lower-bound)
are different inputs.

```mermaid
flowchart LR
    A[Endpoint tag witnesses] --> B[Distinct ordered weighted cells]
    B --> C[Source-major]
    B --> D[Centroid branches]
    B --> E[Offline schedule with known charges]
    C --> F[Retained paired BFS]
    D --> F
    E --> F
    F --> G[Per-cell events and weighted truth]
    F --> H[Peak live positive arrivals]
```

## One common hub

Take the degree-three tree of the linked note, `h≥2`. Its two
axes have `n=3L/2−1` positions apiece. For each real cell `(i,j)`
create `1+(i+j) mod 9` private witness terms joining source `s_i`
to target `t_j`. Use predicates `a,b` for those tag edges. The
corresponding count has the form

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> ?w .
  ?w <urn:b> ?t .
  ?s <urn:p>+ ?t .
}
```

The [generator](../bench/vldb/crj/rectangle_proof/lifetime_sparse_factors.py)
constructs separate integer edge lists for all three predicates.
The verifier computes the tag join through the private witness and
aggregates equal endpoints. It is an execution model of the query,
without invoking a SPARQL parser or assuming a deployed plan.

The `p` edges are `s_i→x_i→H→y_j→t_j`, with one shared
hub and private intermediates on separate shores. Preserve the
source and target ranks from the support. The `x_i` and `y_j`
lists at the hub use those same ranks in ascending order. Each role
starts fresh and keeps a directed BFS tape throughout its ordered
partners. Each unresolved cell buys one event per side per round,
including list-end events. Check prior arrivals, direct hits,
exhaustion and unrestricted literal meetings. Pay for both roles'
growth before dropping either at its final real use. Each distinct
positive arrival carried on a tape is one unit. Roots receive no
free arrival mark.

**Per-cell events.** At a leaf publication both sides are new.
Each pays for its private neighbor, an end and the hub. At any merge
both children already reached the hub, requiring no payment. At an
internal publication, the new endpoint pays the same first three
events. The continuing child pays its second list end and the first
two hub neighbors on the other shore. They are different from the
new endpoint's private intermediate because the `L/2≥2` helper
positions come first. No direct or earlier meeting is possible.
The new token has two arrivals. The continuing child has four and
drops immediately. This proves the pattern inductively. Each of
`2L−2` publications grows each side by two, and all `L−1`
merges are free. The total event price is therefore
`12L−12=4q` for `q=3L−3` demands. These are prescribed policy
charges, independent of schedule. No statement is made about the
minimum certificate event price.

### Exact peaks

Immediately before the final leaf publication, every sibling
subtree off its path holds at least two units. A published subtree
root cannot merge before the missing leaf. If it is unpublished,
its deepest unpublished internal node still has two child tokens or
the continuing child. The leaf payment needs four additional units,
including its private helper. Thus the offline peak is at least
`2h+4`. Conversely a recursive postorder attains it. A leaf needs
four units and leaves two. A subtree of height `d>0` costs at most
the child bound plus two, since the completed first child holds two
during the second. A merge costs four and the publication costs six,
both within `2d+4`. The root omits its publication.

The centroid algorithm also produces such a postorder. For a subtree
let `P_v` be all edges through its publication, and `Q_v` those
edges plus the next merge edge to a private copy of the sibling token.
A leaf gives one or two ordered edges. For an internal node let
`e` be the number of edges in each child publication subtree.
The unique centroid of `P_v` is the continuing child, with branches
of `e,e+1,1` vertices. For `Q_v` the sizes are `e,e+1,2`, still
giving the same unique centroid. Its local order processes the
continuing child's `P`, the other child's `Q`, then the publication
and optional merge. These last one or two edges have a forced order.
The root has two equally large publication trees connected by their
merge edge, so either child token can be the first centroid. Induction
proves the claim.

In row order, all `L/2` row helpers first publish their column
leaf partners. This leaves `L` units. The first ordinary row is an
even leaf and its publication adds four. Within each remaining leaf
row its own publication leaves an extra two, its merge drops two,
and any transfer replaces a continuing child by its parent at the
same net price. Subsequent internal rows only replace tokens or drop
them. No later payment exceeds `L+4`. The symmetric argument applies
to column order. This is an exponential-in-height separation from
postorder even with identical amounts of traversal.

## Offline check for realized charges

We also compute the exact price when no formula is assumed.
The [block comparator](../bench/vldb/crj/rectangle_proof/lifetime_sparse_chains.py)
requires at most one continuing endpoint after any cell. Thus the
precedence graph of payments is a forest directed toward its sinks.
It can merge two preceding schedules and append a payment. This
is a special case of the classical maximum cumulative cost problem
on series-parallel precedence constraints
([Abdel-Wahab and Kameda, 1978](https://doi.org/10.1287/opre.26.1.141),
[Gottschau et al.](https://arxiv.org/pdf/1905.13740#page=1)).
The comparator is an application of established sequencing methods.
We give its exchange argument to make the pre-refund accounting
checkable.

Represent a block by its nonnegative peak increase `p` and signed net
increase `d≤p`. A single payment has `p` equal to the sum of both
increments and `d` equal to that sum less both terminal refunds.
Composition has

```text
p(AB) = max(p(A), d(A)+p(B))
d(AB) = d(A)+d(B).
```

Prioritize blocks of nonpositive net by increasing `p`, followed
by the positive ones by decreasing `p−d`. Direct substitution in
the formula shows that ordering two independent blocks by this
rule cannot increase their joint peak. A block remains a valid
price summary even if its net is negative.

Process subtrees bottom-up, retaining sorted chains of indivisible
blocks. Merge the predecessors stably by priority, append the current
payment, and collapse adjacent priority inversions into a single
block until sorted. Merge the sink chains by priority.

To justify the operations, maintain existence of an optimal schedule
respecting the relative order and indivisibility of all previously
processed chains. For a subtree under consideration, work interposed
between two consecutive blocks of its projected order is independent
of the subtree. Ancestors must follow its root, and other subtrees
are disjoint. If those blocks `A,B` occur in inverted priority,
write the interposed independent work as `X`. Either `X` has
priority at least that of `A` and can move before it, or `B`
can move before `X`. Each move leaves every other chain internally
ordered and uses only the preceding two-block inequality. With
`A,B` now adjacent, swap them if they came from independent chains
and need sorting, or concatenate if their order is prescribed. This
also permits the chosen stable tie policy. Iteration proves the
existence invariant and optimality at the last merge.

The implementation emits the whole order and verifies it by an
independent pre-release scan. With simple list merges, processing a
balanced merge hierarchy takes `O(q log q)` time. On general
nonforking supports the straightforward upper bound is `O(q²)`.
Pending chains are disjoint and each concatenation keeps two links,
giving `O(q)` space. The verifier also compares against all legal
prefix sets for the 1,090 applicable small profiles in the
[sparse sweep](crj-lifetime-sparse.md).

## Stressing the scheduling choice

A second variant uses hubs of each parity. Source `i` and target
`j` connect to their own parity's hub, so exactly equal parities
are reachable. A failed cell can be substantially more expensive
than a positive meeting. The exact comparator still applies since
its input is the realized growth of each cell, with no assumption
about the verdict. Every order must reproduce the same per-cell
events and truth value as the original row-major execution. The
independent raw closure, explicit weighted joins and parity rule
must give the same final count.

| Hubs | Height | Real cells | Events | Row peak | Virtual rule | Centroid | Offline |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2 | 9 | 36 | 8 | 10 | 8 | 8 |
| 1 | 3 | 21 | 84 | 12 | 18 | 10 | 10 |
| 1 | 5 | 93 | 372 | 36 | 66 | 14 | 14 |
| 1 | 7 | 381 | 1,524 | 132 | 258 | 18 | 18 |
| 2 | 2 | 9 | 110 | 28 | 34 | 22 | 22 |
| 2 | 3 | 21 | 462 | 78 | 116 | 52 | 40 |
| 2 | 5 | 93 | 7,266 | 882 | 1,616 | 248 | 148 |
| 2 | 7 | 381 | 115,150 | 12,738 | 24,896 | 1,167 | 580 |

The virtual rule sometimes loses badly here. The centroid rule
loses its exactness with two hubs and at height seven costs just
over twice the optimum. The offline order uses information about
the future that neither policy gets.

Reproduce these records with

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_sparse_factors > "$work/factors.json"
cmp "$work/factors.json" bench/results/crj-rectangle-proof/lifetime-sparse-factors.json
```

Only distinct positive arrivals are priced. Queue fronts, generation
counters, role metadata, the demand relation, schedule construction,
the witness join, reference logs and allocator capacity are outside
that tariff. Under a full byte budget, even one plan word per
request can dominate a logarithmic number of live arrivals. These
figures establish a policy-dependent lifetime effect and a test
fixture, with no claim about wall time or process memory.
