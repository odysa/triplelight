# Weighted COUNT and endpoint factors

The experiment starts from `0baa5053`. Current main already avoids many
row expansions. In particular `count_star` can multiply degrees, grouped
tree counts can propagate multiplicities bottom up, `count_binary` counts
terminal probes, and `count_leapfrog` can count intersections and split
disconnected products. Any speed comparison must include this control.

## Before

```mermaid
flowchart LR
  Q[SPARQL Group] --> D{Dispatch}
  D --> B[Star degree product or binary terminal count]
  D --> C[Leapfrog count]
  D --> G[Grouped tree or flat grouping]
  D --> E[Enumerate rows and group]
  D --> P[Optional path experiment with two unary lists]
```

## After

```mermaid
flowchart LR
  Q[SPARQL Group] --> A{Policy and eligibility}
  A -->|Off or declined| D[Existing dispatch]
  A -->|Rows| E[Enumerate all group members]
  A -->|Auto| H{Eligible star and directory estimate}
  H -->|Keep current| D
  H -->|Choose factor| I{Static root prefixes}
  A -->|Factor| I
  I -->|Accepted| R[Storage tail intersection]
  I -->|Declined or dynamic| S[Ordered cursor seeks]
  R --> U[Distinct root IDs]
  S --> U
  U --> W[Sum within each component and multiply across components]
  W --> C[Global COUNT or one result per root]
  W --> F[Two independent weighted endpoint domains]
  F --> B[Cartesian COUNT]
  F -.-> P[Path consumer under its own policy]
```

The dashed edge requires the matching path dispatch change. This branch
defines the producer API and a non-path Cartesian consumer. A nonaggregate
SELECT keeps the ordinary row producer and pays its output cost.

## Exactness and limits

For a fixed bound prefix, choose a variable x. Intersect every incident
prefix whose other endpoint is constant or bound. With no such prefix,
enumerate distinct x values in one incident relation. Every extension must
use one of these values. After fixing x, removing it partitions the residual
variable graph into disjoint components. The earlier bound variables remain
constraints in each component. Multiply the component counts for one x
and sum across distinct x. These sets of solutions are disjoint and complete.
The recurrence applies to cyclic joins too. A one-edge leaf contributes its
exact index degree. For an internal x, a cached child product is admissible
only if no descendant has an edge to an earlier ancestor. Every hit compares
the full ID. Eviction incurs recomputation.

One left-join arm must share exactly the mandatory root and have no other
variables shared with any arm. Its positive count multiplies the bag and all
its variables are bound. Zero matches add one unextended solution and none
of the arm's new variables is bound. Each root now has a weight and a mask
of bound slots. This supports COUNT(*), COUNT of a variable and COUNT of
distinct root IDs. An unknown variable counts zero. Blank node patterns
supply hidden witnesses. COUNT(DISTINCT *), correlated or nested OPTIONAL,
filters, variable predicates, self-equality within a triple, triple-term
patterns, and more than one group key keep existing execution. Grouped
results require the evaluator's existing proof that input order is safe to
change. Limit the experimental plan to 64 registered slots, 128 triple
patterns and at most two connected mandatory components.

Computed weights use saturating unsigned 128-bit sums and products.
All operands are nonnegative, so saturation preserves exact values up to
the consumer limit and multiplication by zero can still remove a large
partial product. Global counts fit unsigned 64-bit values and grouped counts
follow the existing signed 64-bit check. A returned endpoint factor always
has strictly increasing IDs and positive exact unsigned 64-bit weights.
The producer exposes a repeatable exact-size iterator and a precomputed
unsigned 128-bit mass per factor. Its mass is exact even when a consumer
with narrower arithmetic must decline it. An unrepresentable endpoint
weight declines the speculative producer.

Reservations cover a plan estimate, optional bounded memo tables, vector
growth including overlap during reallocation, and the estimated size of
aggregate rows. The two endpoint vectors keep their own reservations until
their consumer drops them. This accounting excludes shared storage caches,
allocator overhead and query dictionary state. A failed reservation discards
speculative output before normal execution. Cancellation, timeout and
storage exceptions must end the query. No attempt is made to turn one into
a zero count.

## OPTIONAL probes at a bound root

The mandatory side supplies one root at a time. If the right arm consists
of one private edge, the edge degree itself distinguishes zero from one
or more matches. For a longer unguarded arm a sparse incident predicate
can still reject a root before the operator evaluates a costly subtree.
For an arm with fixed guards, any miss at the supplied root is final.
Seeking a later common value cannot change this binding.

```mermaid
flowchart LR
  subgraph Before
    U[Single private edge] --> S[Choose predicate seed]
    S --> L[Seek supplied root]
    L --> D[Count witnesses]
    G[Fixed guards] --> N[Seek next common root and compare]
  end
  subgraph After
    V[Single private edge] --> C[Count witnesses at supplied root]
    H[Fixed guards] --> M[Test membership until first miss]
    W[Longer unguarded arm] --> T[Keep sparse seed before descendants]
  end
```

The fan-out test rejects any predicate-only count on the forced factor
route and checks that two independent single-edge arms issue exactly two
degree probes and zero extra seeks after direct root admission. A second
case tests two fixed guards at two roots. Both guards succeed at the first
root. The first guard skips over the second root, so the entire check uses
three seeks. A bound degree lookup may still cost more than a seek for
empty inputs on some readers. These are work counts on the test reader.

## Automatic choice

`TL_FACTOR_COUNT=auto` considers a narrower class than forced execution.
Every pattern must contain the same root. Any other variable can occur in
only one pattern. The candidate may have independent OPTIONAL arms or a
single group key. To preserve current shortcuts, the automatic policy
leaves all global plain BGP counts, grouped single patterns, and grouped
plain BGPs of at least three patterns with identical non-distinct counts
on the existing route.

For each prefix use the midpoint of the row bounds in the index directory.
A fixed neighbor supplies POS or SPO bounds for the two-term prefix.
A private witness supplies PSO or POS bounds for the predicate. Let
`r` be the minimum estimate over mandatory patterns. Starting with `r`,
multiply by `max(1, floor(rows / r))` for each private witness. A zero
estimate stays zero and multiplication saturates at the unsigned 64-bit
limit. The model assumes that private witnesses are distributed over the
same roots. Degrees that vary with root membership can bias this estimate
severely. Retain sparse, skewed and disjoint cases in evaluation.

The shared planner's `Star` decision compares estimated member row work
with the projected scan, comparison, setup and per-root work. It requires
all directory profiles and a greater than twofold estimated advantage.
The scratch prediction includes one output row for a global aggregate or
the estimated output rows and growing group buffer for a grouped result.
The planner sees available bytes after the query plan reservation.
Reservations at execution still apply independently. Directory estimates
never establish cardinality, membership or an exact answer.

## Independent root estimate

With `TL_FACTOR_COUNT=auto`, absent, unknown and `directory` values of
`TL_FACTOR_ROOTS` keep the original model. `TL_FACTOR_ROOTS=stats` may
refine its denominator when every mandatory pattern has a private
witness. This requires the existing predicate synopsis in `Options::stats`
for the original snapshot. The executor never builds statistics in a query.
It skips the synopsis for a fixed mandatory neighbor, a FROM override, an
active named graph, an entailed view, missing predicate statistics or a
predicate total outside its directory bounds. The last check catches
some stale statistics. The caller still has to supply matching statistics.

```mermaid
flowchart LR
  subgraph Before
    A[Mandatory prefix midpoints] --> B[Minimum rows]
    B --> C[Estimate witness degrees]
  end
  subgraph After
    D[Minimum mandatory midpoint] --> G{Eligible and consistent}
    F[Opt-in directional root counts] --> G
    G -->|Yes| H[Minimum of rows and root counts]
    G -->|No| I[Same degree formula and selection rule]
    H --> I
  end
```

Forward arms count distinct subjects and reverse arms count distinct
objects. Subject counts and complete object histograms are exact. For
larger object domains the planner uses the existing cardinality sketch.
Take the minimum of those domain sizes and the prior directory estimate
of `r`. Keep directory midpoint numerators, physical cost weights and
resource checks unchanged. The trace reports `root_estimator`,
`estimated_roots`, and, when the synopsis is used, the individual
`root_domains` and `root_exact` flags in mandatory pattern order.
Exact marginal counts cannot establish joint root overlap.

### A limit of per-predicate estimates

Let two predicates have the same set of $m$ participating roots with
$m \ge 2$. Give each predicate one root of degree $d \ge 1$ and every
other root degree one. Join at the root and give each arm a private
witness. The leaves can come from disjoint fixed pools, with a different
leaf per edge. Putting both high degrees on the same root gives
$A = d^2 + m - 1$ solutions. Moving the second high degree to a different
root gives $B = 2d + m - 2$. The two arms have identical marginal degree
multisets and the same domains across these instances. Every root has a
match, so making the second arm OPTIONAL leaves both counts unchanged.

Suppose an estimator sees those domains and multisets but no association
between a root ID and its degree, and its other inputs are identical.
It gives the same point estimate $e$ to both instances. For positive $e$,
define q-error by $q(t,e) = \max(t/e,e/t)$. Then
$q(A,e) q(B,e) \ge (A/e)(e/B) = A/B$. Its worst q-error is at least
$\sqrt{A/B}$, attained by $e = \sqrt{AB}$. This bound grows without
limit as $d$ grows at fixed $m$. A zero estimate has infinite q-error on
both. The argument only concerns this information set. Joint statistics,
root-specific degrees, or physical profiles whose encoded sizes differ
can distinguish the inputs.

The deterministic `weighted_contract/skew.rs` test supplies equal directory
profiles for the eight-root pair, with $d=128$. The bound there is 7.91
after rounding. The test checks a grouped join and a scalar OPTIONAL in
both directions. Each count below is the total number of group members.
For the 96-root control one root in every eight has degree 64 in both
arms, with the heavy roots aligned.

| Case | Actual | Directory estimate | Stats estimate | Directory q-error | Stats q-error |
| --- | ---: | ---: | ---: | ---: | ---: |
| Eight roots, all degrees one | 8 | 8 | 8 | 1.00 | 1.00 |
| Eight roots, heavy degrees aligned | 16,391 | 135 | 2,048 | 121.41 | 8.00 |
| Eight roots, heavy degrees separated | 262 | 135 | 2,048 | 1.94 | 7.82 |
| 96 subject roots, aligned | 49,236 | 852 | 6,144 | 57.79 | 8.01 |
| 96 object roots, aligned | 49,236 | 852 | 6,208 | 57.79 | 7.93 |

The first three rows hold in either direction. The last two use 96
distinct subjects and an object sketch estimate of 97, respectively.
The directory rule retained the current operator on all five cases. The
stats rule retained it at degree one and selected weighted COUNT on the
remaining cases. The separated case has worse q-error with statistics.
Both operators returned the generating bags. These synthetic choices say
nothing about latency or aggregate accuracy on an RDF workload.

## Reproduction

Run each policy in a new process. The process reads `TL_FACTOR_COUNT` once.
Absent, unknown and `off` use the original dispatch. `rows` forces actual
group member rows for supported shapes and `factor` requests weighted
execution. `auto` invokes the selection rule above. Existing
`Options::count_pushdown = false` disables these experimental routes.
The follow-up adapter uses the common `bgp::planned_intersection` helper
from the planner stack through `14488ebf`. `TL_REPR_INTERSECT=cursor` forces
ordinary seeks, `packed` asks the reader and `auto` invokes the directory
cost model. A reader can decline before emitting any key. There is no
fallback to cursors after partial emission or a storage error. At most eight
static prefixes are submitted in one call. A singleton requires a reader
that supports single-list visits. Use `TL_PACKED_TAIL=full` with the disk
reader. Further reader switches and index format determine its capability.
`tail_intersections` and `tail_keys` count completed calls and returned IDs.
`cursor_fallbacks` combines policy skips and reader refusals. None of these
counters proves a particular byte format was read. Inspect storage counters
as well. The local contract tests use a deterministic reader substitute.

Use `TRIPLELIGHT_TRACE_PLAN=1` only in separate diagnostic runs.
For auto, `weighted-current` marks a decision to retain existing dispatch,
and `weighted-fallback` records a declined attempt or ineligible shape.
A successful `weighted-count` uses the new operator. `factor_reason` and
`estimated_rows` describe a completed model decision. `TL_REPR_LOG=<path>`
additionally records the input features, scores and outcome in JSON Lines.
The forced modes skip star costing and still report their execution traces.
`materialized_rows` measures group members passed to aggregation, excluding
final aggregate rows, cursor batches and weighted entries. `out` gives the
number of emitted groups or endpoint entries. `implicit_rows` is the
saturating sum of represented weights. Only a successful dispatch covers
the entire input. Component probes and cache hits
describe work on the new route and do not measure storage decode costs.

```sh
cargo +1.100.0 test --locked -p triplelight-exec --lib weighted_contract
cargo +1.100.0 test --locked -p triplelight-exec --lib --features rdf-12 weighted_contract
ci/deslop.sh
```

To collect the skew decisions directly, run the test child in a fresh
process for each policy. The generated files include the extra checks
for stale statistics and missing profiles. Use the records with
`shape=star` when comparing the two root estimates.

```sh
logs=$(mktemp -d)
for roots in directory stats
do
  child=auto
  if [ "$roots" = stats ]; then child=stats; fi
  TL_TEST_FACTOR_CHILD="$child" TL_FACTOR_COUNT=auto TL_FACTOR_ROOTS="$roots" \
    TL_REPR_INTERSECT=packed TL_REPR_LOG="$logs/$roots.jsonl" \
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
    agg::tests::weighted_contract::count_arms -- --exact
done
```

The local gate compares decoded and ID-mode answers with explicit grouping,
then checks cyclic and OPTIONAL counts independently on all 512 directed
graphs over three fixed nodes. It does not measure latency. Large cycles
may still require extensive enumeration, low fan-out may favor an existing
shortcut, and the cache may thrash. Preserve those cases in any evaluation.

## Deterministic materialization check

The `fanout` case in `weighted_contract` uses one mandatory SPO tag,
one outgoing and one incoming witness relation. Both have degree 128.
One query uses two independent OPTIONALs and global COUNT(*). The other
requires both branches and groups by the tagged root with COUNT(*) and
COUNT of an incoming witness. Each count must be 16,384.

| Query shape | Forced rows | Forced factor | Auto with exact test profiles |
| --- | ---: | ---: | ---: |
| Two OPTIONALs | 16,384 | 0 | 0 |
| Grouped mandatory star | 16,384 | 0 | 0 |

Entries count materialized **group members**. Each plan returns one
aggregate row. These are assertions on a deterministic in-memory reader.
The test supplies exact bounds as directory profiles. At degree one,
the cost rule retains the current operator on both queries. Missing
profiles and a deliberately wide group estimate also retain the current
operator. This check makes no latency, storage-format or corpus-coverage
claim.

## Native endpoint fixture

The endpoint reservation test exports its in-memory snapshot and iterator
output in one JSON record. Run in the repository root.

```sh
set -o pipefail
cargo +1.100.0 test --locked -p triplelight-exec --lib \
  weighted_contract::endpoint_weights_reservations_and_refusal -- --nocapture \
  | sed -n 's/^weighted_fixture //p' > endpoint-witness.json
python3 -m json.tool endpoint-witness.json
```

The dictionary maps decimal IDs to RDF terms in SPARQL syntax.
`triples` lists numeric subject, predicate and object IDs. The source
and target records contain each root name, its incident triple patterns,
the emitted ID and weight pairs, and their sum. Variables in patterns
start with `?`. All fixed terms in the patterns have dictionary IDs.
The `edge` field gives the path predicate. The fixture has overlapping
endpoints, a cycle away from that overlap, and two routes to the same
target. It provides the input to an independent Boolean reachability and
bag check. It does not measure a physical path operator.

A separate arithmetic test checks two weights of 2^63. They sum to 2^64
and both survive, including under axis reversal. Replacing nine degree-128
arms by twenty makes a single weight unrepresentable. The test requires
the endpoint producer to decline either orientation and release all its
reservations.
