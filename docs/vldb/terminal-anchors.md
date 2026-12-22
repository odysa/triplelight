# Terminal products of independent path components

Enable this diagnostic with `TL_FACTOR_ANCHORS=product`, a query memory
budget and normal simple-entailment tables. The default dispatch does
not change. The rule runs once at a top-level plain projection or a
terminal global `COUNT(*)`. The count requires pushdown and the ordinary
grouping policy. Explicit graph sources, dataset queries, custom
functions, modifiers, correlated input, filters and shared variables
stay on the existing executor.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    B[Join triples] --> C[Check path constraints]
    C --> D[Group or project binding rows]
  end
  subgraph After
    E[Whole projection] --> F[Certify private witnesses and leaves]
    F --> G[Count each component separately]
    S[Terminal demand and RDF integer encoder] --> G
    G --> H[One typed integer]
    G --> I[Allocate final ID table]
    I --> J[Replay into disjoint columns]
    G -->|decline| B
    I -->|decline| B
    J -->|discard on decline| B
  end
```

The [scalar consumer](../../crates/triplelight-exec/src/agg/count/scalar.rs)
recognizes the final global count and produces the typed RDF integer.
The existing independent product and the anchored path product share
that boundary. Only the aggregate layer interprets COUNT syntax.
It gives [the sequence operator](../../crates/triplelight-exec/src/path/sequence/anchors/mod.rs)
the optional integer encoder. The sequence operator owns the shape proof,
witness replay and all speculative output storage. It can fill the selected
columns without a dependency on aggregate syntax. The planner accepts
bounded term, predicate and walk resolvers. The physical traversal
only receives the existing path scope with the snapshot, reservation
budget and interrupt. Both the component check and this product use the same
whole-query scope test. The snapshot entry point rejects FROM clauses
without a dataset before dispatch. A dataset-aware entry point keeps
its existing evaluator.

The rule accepts two through four components and at most 16
triple patterns including sequence prefixes. Each fixed-endpoint
single-link closure must share one private hidden blank with exactly
one fixed-predicate prefix edge to a visible root. Each additional
edge connects a root to a private leaf or an RDF term. An explicit
projection must include each root and each leaf exactly once. Predicate
names and values may coincide across components.

A [closure](https://www.w3.org/TR/sparql11-query/#evalPP) contributes
one occurrence per reachable pair. Distinct hidden intermediates are
separate prefix witnesses even when they lead to the same root. For
a star the fixed endpoint itself is a candidate. For positive closure
it needs a cycle. A zero-step identity at an endpoint missing from the
dictionary has no incident prefix edge. At each witness, exact term
guards multiply zero or one and private leaves multiply their degrees.
A bare component uses a prefix count in the sizing pass. An empty
factor annuls even a prior product larger than 128 bits. A surviving
overflow in the scalar raises an explicit error before any rows escape.

For component size n and suffix size s the component repeats every
n × s output rows. A witness of weight w occupies w × s consecutive
rows per repetition. Dividing that run by each successive leaf degree
gives one run per posting, repeated across the earlier leaf choices.
A nonempty SELECT makes exactly one assignment to each final cell,
beside initialization. Leaf reads are bounded by the number of
leaves times the final row count. Discovery, prefix incidences, guard
and degree lookups, decoding and serialization have separate costs.
There is no bound on rejected prefix witnesses in terms of answer
size alone.

## Limits and instrumentation

The proof uses fixed arrays. Reserve the frontier before walking.
The node cap is the smaller of 65,536 and the whole 128-byte units
available after an eight-unit margin. At least one unit plus the
margin must fit. The conservative charge covers the queue and seen
set including growth. A walk stops after eight times the cap in
examined edges or on a new node beyond the cap. The output charge
covers actual ID capacity, coexisting with the replay frontier.
Transient storage reads, dictionary memory, the fixed stack, allocator
overheads and result serialization are outside this logical charge.

A memory or traversal refusal drops all output and resumes the ordinary
whole query. Storage errors and interrupts propagate directly. An
inconsistent replay fails before release. `TRIPLELIGHT_TRACE_PLAN=1`
emits a `strategy=anchor-product` record for each proved shape. It
includes passes, completed closure keys, prefix probes, examined
witnesses, count probes, leaf IDs, assigned cells, answer bits and
outcome. A walk that declines before returning its keys incurs work
without contributing completed keys. A decline after partial column
assignment preserves the number of writes. End-to-end measurements
must include all unsuccessful speculative work.

Run both feature configurations on the integration fixture.

```sh
cargo test --locked -p triplelight-exec --lib terminal_anchors
cargo test --locked -p triplelight-exec --lib --features rdf-12 terminal_anchors
```
