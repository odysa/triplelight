# Count a product of separate OPTIONAL chains

A single missing link can leave the next OPTIONAL unbound. With
several independent branches, these continuations multiply. A
[previous HDT subject scan](../wildcard/marginals.md) bounds one
three-branch answer between 82 and 84 bits. Even an ordinary
unsigned 64-bit count would lose the answer. Keep that instance
in the denominator and use checked 128-bit arithmetic throughout.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    B[Match mandatory triples] --> L[Build left joins in order]
    L --> X[Count complete mappings]
  end
  subgraph After
    M[Stream distinct mandatory roots] --> F[Count mandatory and private choices]
    Q[Count global continuations] --> T[Count each branch at this root]
    F --> T
    T --> C[Multiply the independent choices and add root totals]
  end
```

## Scope and semantics

Take a simple default graph and one terminal global `COUNT(*)`.
Every mandatory triple is rooted at a common subject variable `x`
and has a fixed predicate. Its object is fixed or a fresh variable.
Allow separate singleton OPTIONALs with independent private objects.
An OPTIONAL whose endpoints are both already guaranteed bound
cannot add duplicates on an RDF graph, since at most one triple
can match the fixed terms. It preserves exactly one left mapping.

Each remaining branch consists of two separate left joins, in
this order, with private fresh variables `y` and `z`.

```sparql
OPTIONAL { ?x <urn:p> ?y }
OPTIONAL { ?y <urn:q> ?z }
```

The continuation may instead be `?z <urn:q> ?y`. Other disjoint
arms may intervene. Exclude nested groups, shared unbound variables,
forks, variable predicates, filters and multiplicity-sensitive
consumers outside the terminal count. RDF terms in distinct
variables may coincide. Different branches may use the same predicate.

At a surviving mandatory root let `B` be the product of mandatory
degrees and each independent private degree clipped below at one.
Within branch `i`, let `Y_i` be the first neighborhood, `T_i` the
total triples of the second predicate and `d_i(y)` the number of
matches on the second edge at `y`, respecting its orientation.

* If `Y_i` is empty, `y` remains unbound. The entire second edge is
  available, contributing `max(1,T_i)` choices.
* Otherwise, each `y` contributes `max(1,d_i(y))` choices. Sum over
  `Y_i` to obtain the branch weight.

These are the two cases of [SPARQL LeftJoin](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin).
After fixing the mandatory root, the private variable sets are
disjoint. Every combination is compatible and gives exactly its
product multiplicity. Each unrelated OPTIONAL preserves the
variables of the other branches, including any unbound ones.
Thus multiplying the branch weights and `B` and summing across
distinct roots gives the final integer. Count each RDF triple once.
An overflow in a mandatory product remains provisional until the
remaining mandatory guards establish whether this root is live.
After that point all remaining weights are positive, so a checked
overflow proves the final value cannot fit.

## Separate local screen

Run the [registered assignments](assignments.py) on the entire
73-case admitted family out of 498 OPTIONAL queries. These are
derived count queries. Their completion cannot be credited as
delivery of an original projected bag. This is a targeted follow-up
after viewing the bounds above. Freeze the order and execution
settings before observing the corresponding native outcomes.

| Group | Questions | First setting | Second setting |
| --- | ---: | --- | --- |
| Two or three independent branches | 2 | ordinary | chains |
| Longer continuation excluded from both specializations | 4 | ordinary | chains |
| One two-edge branch | 67 | chain | chains |

Within each group visit even query ranks in the first setting and
then the second. Visit odd query ranks in the reverse settings order.
Keep all 146 assignments. Each execution gets a new ID worker with
a shared operating system file cache, one Rayon thread, 1,024 MiB
query budget, 64 MiB cache, three seconds for a query and two seconds
grace. Keep the row and serialization ceilings of 100,000 and 32 MiB.
Retain missing assignments after the 90 second cutoff margin or
15 GiB plus 64 MiB free space threshold. Keep process RSS, query
reservation peaks and decoder work distinct. Report refusals,
unclean exits, activation failures and wrong values. This shared
host screen supports no wall time claims.

The ordinary setting clears experimental controls. The one-branch
control sets `TL_OPTIONAL_MASS=chain`. The candidate sets only
`TL_FACTOR_PRODUCT=chains` beside common instrumentation. Keep
native scalar agreement, independent interval compatibility and
exact independent answers in separate columns.

## Reproduce the assignment

Use the pinned [query checkout](../wildcard/README.md) and a fresh
output directory. The protocol depends on the [one-branch
controls](../wildcard/chain.md) and preserves their membership.
The two 67-item panels must appear in exactly the same source
order. Keep the old three-direction screen and this follow-up in
separate archives.

```sh
python3 -B -m unittest docs.vldb.branch_product.test_assignments
python3 -B -m docs.vldb.branch_product.assignments register "$CHECKOUT" "$OUT/plan.json"
cmp "$OUT/plan.json" bench/results/wd-chain-product/registration.json
python3 -B -m docs.vldb.branch_product.assignments lock "$CHECKOUT" "$OUT/plan.json" \
  --revision "$REVISION" --schedule "$OUT/schedule.json"
python3 -B -m docs.vldb.branch_product.assignments acquire "$CHECKOUT" "$OUT/plan.json" \
  --revision "$REVISION" --schedule "$OUT/schedule.json" --store "$STORE" \
  --worker "$WORKER" --private "$OUT/private" --stop "$STOP"
```

Supply a UTC stop in `YYYY-MM-DDTHH:MM:SS` format and the source
revision of a checksum-verified worker. Use a dedicated directory
for every acquisition. Keep worker responses, traces and lexical
bindings private. Only anonymous totals and commitments go into
the public evidence.
