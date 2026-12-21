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
  A -->|Factor| I{Static root prefixes}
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

## Reproduction

Run each policy in a new process. The process reads `TL_FACTOR_COUNT` once.
Absent, unknown and `off` use the original dispatch. `rows` forces actual
group member rows for supported shapes and `factor` requests weighted
execution. Existing `Options::count_pushdown = false` disables both.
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

The local gate compares decoded and ID-mode answers with explicit grouping,
then checks cyclic and OPTIONAL counts independently on all 512 directed
graphs over three fixed nodes. It does not measure latency. Large cycles
may still require extensive enumeration, low fan-out may favor an existing
shortcut, and the cache may thrash. Preserve those cases in any evaluation.
