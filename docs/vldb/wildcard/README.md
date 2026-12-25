# Why a missing OPTIONAL parent can force a large answer

Consider a required star with a center `?x` and these two later groups.

```sparql
OPTIONAL { ?x :p ?y }
OPTIONAL { ?y :q ?z }
```

If `?x` has no `:p` edge, the first group preserves the mapping and
leaves `?y` unbound. The second group can then bind `?y` to **every**
subject of a `:q` triple. With three such triples, that one input
produces three solutions. If there are none, it produces one.
Nesting the second group inside the first changes this behavior.
This follows from the [SPARQL left join](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
and [basic graph pattern](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
rules on one RDF graph with duplicate-free triples.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Independent subject count] --> B[Private OPTIONAL leaves]
    A --> C[Dependent branches unsupported]
  end
  subgraph After
    C --> D[Promote subsets of first edges]
    D --> E[One subject scan of all projections]
    E --> F[Mass by present edges]
    E --> G[Continuation predicate totals]
    F --> H[Interval for each original SELECT]
    G --> H
    H --> I[Check controls and prior proofs]
  end
```

## Scope frozen before the mapped graph scan

[Registration](../../../bench/results/wd-wildcard/registration.json)
pins the query checkout, generated SELECT sequence, syntax checks,
graph, sources, dependencies and limits. Start with all 2,658 original
assignments. Apply the [recognizer](model.py) to the 498 OPTIONAL
queries. The 73 accepted originals contain one nonempty mandatory
star with a variable subject. A required object is fixed or a private
fresh variable. A later group contains one triple with a fixed predicate.
An arm using only guaranteed bindings or constants preserves each
mapping exactly once. Each other arm introduces one fresh variable
from the root or the last variable of one chain. The first edge points
out from the root. Later edges can point either way. Private spokes
and interleaved chains are allowed. Forks, cross-branch joins, reused
children and nested groups are outside this calculation.

| Dependent branches | Edges per branch | Original queries |
|---:|---:|---:|
| 1 | 2 | 67 |
| 1 | 3 | 4 |
| 2 | 2 | 1 |
| 3 | 2 | 1 |

The [historical split](../../../bench/results/wd-wildcard/history.json)
uses the [subject-only ledger](../output_limits/subject.md). Among
752 joint memory refusals, 154 had an unresolved delivery classification.
**52** of these admit the projection. Keep all 21 other admitted
originals as comparisons. Four have exact independent sizes, 16 were
already over the row limit, and one was unresolved outside this
refusal group. Preserve all 2,658 assignments and 1,211 successful
historical typed comparisons. This is a selected diagnostic. A bound
cannot establish typed bindings or actual resource use.

## Recovering missing-parent mass

For each bound root value `x`, let `B(x)` count mandatory matches
times the product of private OPTIONAL multiplicities. A private
degree of zero contributes one to that product. Let `n_i(x)` be
the number of first edges for dependent branch `i`. Define
`W(x) = B(x) ∏ᵢ max(1,n_i(x))`. Even when two branches share a
predicate, fresh variable names keep their choices independent.
For a set of branches `K`, let `c[K]` sum `W(x)` over roots where
exactly the first edges in `K` are present.

The projection for subset `S` drops every later continuation and
makes just the first edges in `S` mandatory. Each promoted edge
contributes its former multiplicity when present and zero when
absent. Its exact size is therefore

```text
F[S] = ∑ over K containing S of c[K].
```

Recover all `c[K]` in `m 2^(m−1)` subtractions by processing one
of the `m` bits at a time. For each mask lacking that bit, subtract
the cell with the bit added. Each intermediate has fixed presence
or absence on processed bits and requires only the indicated
unprocessed bits. Negative mass invalidates the transcript. Check
all reconstructed sums independently. The diagnostic caps `m` at
three. All sizes and products use exact integers.

### Two-edge branches

Let `T_i` be the exact total of distinct RDF triples for the second
predicate on the same graph, and put `U_i = max(1,T_i)`. When the
first edge is absent, the second contributes exactly `U_i`. With
the first edge present, each occurrence has between one and
`U_i` continuations. Thus the size `N` of the original bag satisfies

```text
L = ∑ over K of c[K] ∏ over i outside K of U_i
L ≤ N ≤ H = F[∅] ∏ over all i of U_i.
```

**Both endpoints are attainable** for every nonnegative integer
mass vector and continuation totals when predicates can be chosen
fresh and pairwise distinct. For each `K` create `c[K]` distinct
roots with one mandatory match and one first edge to a common key
for every `i` in `K`. Use no private spokes. For the lower endpoint
put all continuation triples on an unused key. For the upper
endpoint place them on the common key. In each case give the other
ends distinct fresh values. Orient the continuation so that its
parent occupies the key position. Both graphs give exactly the same
projection counts and totals. Additional statistics or repeated
predicate constraints can rule out one construction.

**Every projection can be necessary** in an oracle model that
supplies the `U_i` and answers adaptively chosen exact `F[S]` calls,
with no other metadata. In this model the coefficient of `F[S]` in
`L` is the product of `U_i` outside `S` and `1−U_i` inside `S`.
When all `U_i ≥ 2`, none vanish. Answer queries from the instance
where every mass is two. For any unasked subset `S`, add
`(−1)^(|S|−|K|)` to each `c[K]` with `K ⊆ S`. All masses stay
positive. Only `F[S]` changes, by one. Both transcripts are realizable
by the construction above and give different `L`. An exact deterministic
procedure consequently needs all `2^m` answers in the worst case.
A unit `U_i` removes that coordinate. This statement prices scalar
answers. One physical graph pass can supply all of them.

### A third edge

Bound a remaining continuation above by the product of its predicate
totals, each raised to at least one. For a missing first edge use
the first positive continuation total as a lower bound, or one if
none exists. If the second predicate is empty globally, the third
also starts unbound after a present first edge. In every other case
a present first edge contributes at least one continuation. These
are safe intervals. The preceding tightness and oracle arguments
are limited to the two-edge case. A [later calculation](envelope.md)
uses these same projections to give tight bounds for mixtures of
two- and three-edge branches under the same fresh-predicate assumptions.

## Protocol

[Packet construction](packet.py) emits 154 first-edge projections
and 24 distinct global continuation queries. Ten continuation counts
have an earlier exact subject count. Append the same six supported
typed controls from the [mapped HDT protocol](../cardinality/hdt.md).
All 184 syntax checks, the order and all 16 control sizes must match.
Two hash seeds gave the same [tiny fixture](../../../bench/results/wd-wildcard/fixture.json)
and registration. On a generated ten-triple HDT, all 38 projected
sizes agreed with an explicit bag enumerator. Each of the 12 original
sizes fell in its interval. The tests also enumerate 256 binary
relations across eight templates, exercise missing continuations
and inverse directions, construct both sharp endpoints and mutate
the transcript.

[Acquisition](capture.py) uses the unchanged
[subject sweep](../../../bench/vldb/crj/reference/sizes/SubjectSweep.java)
on the pinned [HDT graph](https://doi.org/10.5281/zenodo.13741626).
Verify HDT digests and the existing reverse index, then apply the
full checked 55-object mapping. The read-only source must retain its
file identity, length and modification time. The serial JVM receives
only the generated SELECTs, controls and graph parameters. Its heap
limit is 768 MiB. File verification has 300 seconds and the single
scan 660 seconds with a separate 90-second margin. The free-space
floor is 15 GiB plus 64 MiB. Keep all failures. A missing or
contradictory observation blocks promotion. The audit shares HDT
and parser code with earlier references and remains independent of
native TripleLight execution. No timings are compared.

[Reconciliation](review.py) checks prior exact lengths against both
endpoints. All earlier lower bounds, including native witnesses,
must be at most the upper endpoint. A collapsed interval supplies
an exact length. Otherwise only the lower endpoint can add a row
exclusion and only above 100,000. For each original take the
largest applicable lower bound before charging output. A row count
within that limit does not imply feasible bytes, memory or elapsed
time. Keep historical classifications and conditional native
evidence separate.

## Replay

Use a fresh private output directory, the pinned private query checkout,
the checked Java tool directory containing `lib/`, the original HDT
and the existing reverse-index directory. Set `STOP` to an absolute
UTC cutoff in `YYYY-MM-DDTHH:MM:SS` format. Never place query
text, graph data or raw transcripts in Git.

```sh
P=bench/results/wd-wildcard
python3 -B -m unittest docs.vldb.wildcard.test_model docs.vldb.wildcard.test_review
python3 -B -m docs.vldb.wildcard.fixture "$TOOL" "$OUT/tiny" "$OUT/fixture.json"
cmp "$OUT/fixture.json" "$P/fixture.json"
python3 -B -m docs.vldb.wildcard.capture register "$CHECKOUT" "$TOOL" "$OUT/prep" --plan "$OUT/plan.json"
cmp "$OUT/plan.json" "$P/registration.json"
python3 -B -m docs.vldb.wildcard.capture acquire "$CHECKOUT" "$TOOL" "$OUT/private" \
  --store "$HDT" --index "$INDEX" --stop "$STOP"
python3 -B -m docs.vldb.wildcard.review "$CHECKOUT" "$OUT/private" "$OUT/report.json"
```
