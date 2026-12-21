# Terminal products with unary restrictions

A basic graph pattern can contain a large Cartesian product
even when some variables occur several times. A connected
component made of one binary edge and any number of unary
tests is still small enough for one exact posting count.
The final scalar can need many more bits.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Independent single patterns] --> B[Checked u128 product]
        C[Disconnected mandatory stars] --> D[Shared root cursor]
        D --> E[Whole product limited to u64]
    end
    subgraph After
        H[Terminal COUNT alias] --> I{Single patterns}
        I -->|yes| B
        I -->|no| J{One private leaf at most in each star}
        J -->|no| K[Existing planner]
        J -->|yes| L{Output and descriptors fit}
        L -->|no| K
        L -->|yes| M[Same cursor and prefix probes]
        M --> N[One exact u64 per component]
        N --> B
        B --> O[One typed result or explicit overflow]
    end
```

## Eligibility and proof

The [terminal proof](terminal-product.md) excludes consumers
of the wide value inside the query. The extra case requires a
mandatory BGP with two or more components, three to sixteen
triple patterns and at least one repeated variable. All
predicates are constants. Every pattern has a root variable
and either a constant at the other endpoint or one different,
private variable. Each component uses the same root throughout.
At most one atom in each component has a private variable.
Ground atoms, diagonal patterns, blank-node patterns, triple
terms, shared leaves and OPTIONAL groups cannot enter this
extension.

There is one empty input mapping. Work on the resolved active
graph, using ordinary RDF set semantics. The existing dataset
layer handles named inputs, empty default graphs, duplicate
removal in supported unions and restrictions on merging shared
blank nodes. The product introduces no graph variable or
multiplicity for the number of source graphs.

Fix a component. If it has a private variable, restrict each
solution mapping to the binary triple. This map is injective.
The triple fixes both variables and all remaining tests have
no additional variable. Every triple whose root passes every
test supplies exactly one solution. If the component consists
only of unary tests, choose any one of the tests. Each matching
root corresponds to one triple in its posting. Repeating a
unary test on an RDF graph never introduces a second solution.
Each case bounds the component count by an exact `u64` posting
length. This also proves that the existing component accumulator
never clamps a live value. Every partial per-key product has
at most one factor above unity. Every partial sum covers a subset
of those triples.

Roots are disjoint across components. Under
[SPARQL bag join semantics](https://www.w3.org/TR/sparql11-query/#defn_algJoin),
every tuple of component bindings combines uniquely. A common
IRI or literal in different bindings cannot couple different
variables. No numeric value comparison replaces RDF term
equality in a guard. A disconnected product therefore equals
the product of the component counts.

The shared cursor visits each matched key once, using the
smallest mandatory posting as its source. Each component
returns one exact scalar. For a component of width k with h distinct source keys,
there are at most k prefix counts for choosing the source,
h + 1 seeks, and k − 1 further counts per key. A binary
source needs one additional degree lookup per key. A singleton
requires only its prefix total. Thus all visited components
together use at most A + K × S prefix counts, where A is
the number of patterns, K the widest component and S the
number of seeks including terminal probes. Both folds issue
the same logical requests up to the first zero, independent
of the final width. A seek is one logical probe regardless
of bytes read or skipped.

A verified zero ends the visit. An overflow in a positive prefix stays pending until all
factors were considered or a zero was reached. A nonzero
product beyond 2¹²⁸ − 1 fails explicitly. Storage errors and
cancellation discard the pending answer.

## Scope and cost

Set `TL_FACTOR_PRODUCT=guarded` to keep the single-pattern
products and additionally admit the shape above. The default
and `wide` eligibility are unchanged. A product overflow in an
enabled route now records its status separately from other
storage errors when tracing is enabled. No change is made to
the choice or order of OPTIONAL plans. The mandatory cursor
and OPTIONAL route both use the same component visitor.
The query executor chooses the active graph and resolves
variable slots. It passes the snapshot, compiler and interrupt
check to the component visitor. Shape recognition, posting
traversal and reservation no longer require access to the
query context. The existing caller still accumulates the original capped
product and stops on its first zero component.

Charge one projected ID and a descriptor vector sized for the
widest component together before probing the graph. Reuse the
vector from one component to the next. A declined charge
returns to the ordinary evaluator without reading a posting.
The reservation lives through handoff and unwinds on errors.
A fixed stack holds at most sixteen `u64` counts. The planner,
fixed stack, underlying probe implementation, trace, interned
terms, cache and serialized result are outside this query
reservation. No source bag or Cartesian row is needed by the
terminal fold. A lower result width limit in the old product
does not imply a reduction in probe count from widening it.

The [differential test](../../crates/triplelight-exec/src/agg/tests/product_count/guarded.rs)
compares six bodies with ordinary row enumeration on every
subset of eight triples. Cases include repeated unary guards,
blank data, reversed edges, duplicate input triples, lexical
forms of the same integer, multiple restricted components,
missing predicates, late zeros, oversized positive products,
subexpressions, budget refusal, cancellation and storage
failure. Separate dataset controls use default, empty, repeated
and overlapping named inputs.

```sh
cargo test --locked -p triplelight-exec --lib guarded_products
cargo test --locked -p triplelight-exec --lib --features rdf-12 guarded_products
```

## Assignment scope

The [syntax census](../../bench/results/wd-guarded-products/scope.json)
applies the stated shape to all 681 WDBench `multiple_bgps`
queries. Use incidence connectivity across variable positions.
Require constants at predicates, a common variable per component
and at most one two-variable edge per component. Reject any
shape with a diagonal, no required component, one connected
component or only singleton components. Check disjointness
against the earlier 227 [single-pattern products](terminal-product.md).
This leaves 106 additional bodies. The component counts are
two for 94, three for ten and four for two.

The [previous prefix arithmetic](../../bench/results/crj-corpus/memory/summary.json)
has 86 joint memory refusals and 20 controls in this cohort.
Only one has an exact archived probe product. Thirty-eight
products have a certified lower bound above 100,000 and one
needs at least 82 bits. A matching or larger answer only
establishes consistency with a lower bound. An independent
exact reference is required for independent agreement. Keep
unavailable references and all failures in the report. A
COUNT mirror never certifies delivery of the original SELECT.

## Assignment order and comparison

Freeze the [schedule](../../bench/results/wd-guarded-products/schedule.json)
before graph access. Use the pinned worker
`48d472fb6bd6cac313d6be5dbe66e419b9dc0dbe` for both arms.
Clear inherited experimental settings. Set
`TL_OPTIONAL_MASS=direct` on both to make the existing
component cursor available. Only the second arm enables
`TL_FACTOR_PRODUCT=guarded`. Keep all 106 assignments in
the original order, split into even and odd ranks from zero.
Run the direct block then the guarded block on even ranks
and reverse the order on odd ranks. Each process receives
one query, no reference answer and no graph statistic.

Run after the earlier 454 [product trials](terminal-product.md),
three [SELECTs and 48 follow-ups](../../bench/vldb/wdbench/factor_rematch.md).
Validate the three predecessor schedules and close receipts.
An unstarted predecessor blocks the new cohort. Retain all
212 assignments and record the reason. Apply the same guards
of 15 GiB free plus 64 MiB scratch and 90 seconds to the
cutoff as in the terminal trial. Use the same store, timeout,
worker isolation, plan trace, memory accounting and sampling.
A fresh process shares the operating-system file cache.
No elapsed-time claim is planned.

For each completed pair check the exact integer result, both
strategy traces, the descriptor charge, visited component
count and all prefix counts and seeks. The same traversal
is expected in both arms. Check the probe upper bound
even on unmatched plans where counters were captured. Report
process memory separately from query ledger peaks. Differences
in uncharged allocation, result handoff and supervision can
remain. A storage error proves no cause by itself. A completed
overflow trace identifies the upper bound of the new operator.

The [generated panel](guarded_fixture.py) contains 1,031
triples. It tests 15 shapes in each arm, including a negative
control with two independent leaves on one root. It checks
zero both before and after an oversized positive prefix,
duplicate unary guards, literal roots and private leaves,
lexically distinct numerals and a blank data node.

## Replay of component counts

Follow the worker build recipe in the terminal trial with
the revision pinned above. Use new private directories. The
two earlier private archives are `PRIMARY` and `REMATCH`.
Before live access verify the generated graph. Keep input
queries and all per-assignment responses private.

```sh
P=bench/results/wd-guarded-products
python3 -B -m unittest docs.vldb.test_guarded_products
python3 -B -m docs.vldb.guarded_scope "$CHECKOUT" "$OUT/scope.json"
cmp "$P/scope.json" "$OUT/scope.json"
python3 -B -m docs.vldb.guarded_capture register "$CHECKOUT" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B -m docs.vldb.guarded_fixture \
    "$LOADER" "$WORKER" "$OUT/fixture" "$OUT/fixture.json"
nice -n 10 python3 -B -m docs.vldb.guarded_capture capture \
    "$CHECKOUT" "$OUT/schedule.json" --primary "$PRIMARY" --rematch "$REMATCH" \
    --worker "$WORKER" --store "$STORE" --private "$OUT/private" --stop "$STOP"
python3 -B -m docs.vldb.guarded_score \
    "$CHECKOUT" "$OUT/private" "$PRIMARY" "$REMATCH" "$OUT/report.json"
```
