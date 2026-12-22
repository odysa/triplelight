# Counting a nullable two-edge chain

A successful `OPTIONAL { ?x :p ?y }` can restrict the next
`OPTIONAL { ?y :q ?z }` to one subject. An unsuccessful one leaves
`?y` unbound. The next group can then match every triple of predicate
`:q` on the active graph. This difference matters even when no owner
of a second edge occurs among the live roots.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Global COUNT] --> B[Independent star proof]
    B --> C[Private leaf products]
    B -->|dependent pair| D[Ordinary group evaluation]
  end
  subgraph After
    A --> Z[Select one proof before compiling the graph]
    Z -->|star setting| B
    Z -->|chain setting| E[Check the scope of every variable]
    E -->|decline| D
    E --> F[Charge and compile root descriptors]
    F --> G[Ordered positive roots]
    F --> H[Second predicate total]
    G --> I[Baseline for live and missing children]
    H --> I
    I --> J[Policy schedules one or both directions]
    J --> R[Resumable reverse cursor]
    J --> P[Forward traversal per root]
    R --> K[Commit one complete correction]
    P --> K
    K --> V[Checked scalar]
  end
```

The only new entry is inside the global `COUNT(*)` shortcut. The
default, row-producing SELECTs, left join implementation and prior
OPTIONAL controls keep their existing dispatch. Set `TL_OPTIONAL_MASS`
in a fresh process to select `chain`, `chain-reverse` or `chain-race`.
The separate `TL_OPTIONAL_ROOTS=packed` option requests a compressed
source when every mandatory leaf is fixed and the reader accepts its
width. Tracing with `TRIPLELIGHT_TRACE_PLAN=1` records
`strategy=optional-chain`, the requested policy, outcome, descriptor
size and completed call counts. A missing trace does not demonstrate
activation.

## Recognized algebra

The input consists of a nonempty mandatory star rooted at the same
subject variable `x`, followed by singleton, unconditional left joins.
All predicates are fixed. Every variable object of a mandatory spoke
is distinct and private. An OPTIONAL may check already guaranteed
bindings and constants, or introduce a fresh private root leaf.
Exactly one fresh root leaf `y` is consumed by a later singleton
introducing a second fresh variable `z`. That last step may be
`?y :q ?z` or `?z :q ?y`. Other independent leaves may be interleaved.

The structural check scans the original left joins in evaluation
order. It rejects a nested right group, a cycle, a second dependent
edge or a shared private variable. It checks every occurrence, even
when predicates, endpoint values or mandatory fixed restrictions
repeat. It retains at most 16 root descriptors plus the two chain
edges. This bound was selected with the observed syntax widths in
mind. Unsupported shapes use the existing evaluator.

Fix a root `x` in one active graph with distinct RDF triples. Let
`B(x)` be its mandatory multiplicity times the private OPTIONAL
degrees, each padded to one when absent. A fully determined singleton
left join preserves one mapping on both a hit and a miss. A repeated
predicate with fresh witness names still contributes a separate
factor for each position. Let `T` be the number of second triples,
`d(x)` the number of first edges, and `e(y)` the incident second
degree in the chosen orientation.

* If `d(x)=0`, preserve `B(x) max(1,T)` mappings.
* Otherwise begin with `B(x) d(x)` and add `B(x)(e(y)−1)` for
  each child with `e(y)>1`.

This follows from the [SPARQL left join](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
and [basic graph pattern](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
definitions. All membership tests use exact RDF terms. For example
`"01"^^xsd:integer` and `"1"^^xsd:integer` may have equal numeric
values while denoting different RDF terms. The algorithm never
promotes data comparisons to numeric equality.

## Choosing a direction

Forward evaluation uses the already computed degree and spends two
logical probes on every live first edge. One ordered seek obtains its
child and one count reads that child's second degree. Reverse evaluation
walks the distinct second endpoints in order. Only endpoints with degree
above one need a predecessor search. It recomputes the weight of every
candidate parent, including mandatory tests on rejected parents. Both
orders sum exactly the same nonnegative contributions.

The race shares the mandatory baseline. It first gives reverse two
additional probes per first edge at the current root. Each reverse step
performs one ordered seek or count, checking completion before stopping
on the allowance. A complete reverse result replaces every provisional
forward contribution and stops all correction work. If reverse is still
incomplete, pay for the forward work at this root and continue.
Unsuccessful first edges contribute only to the baseline.

Let `h` be the common scalar cost and `F,R` the two complete correction
costs. If there are no live first edges or `T≤1`, both corrections cost
zero. Otherwise a reverse finish means the previous allowance, which
equals the accrued forward cost, was at most `R−1`. The price is at
most `h+2R−1` for `R≤F` and exactly `h+2F` for `R>F`. Shared heavy
endpoints can force many rejected predecessor probes. Two children
among a large population of unrelated second endpoints can make
forward much cheaper. Prices concern scalar snapshot calls, including
terminal and failed probes. They do not predict payload bytes, decoder
work, operating system caching or elapsed time.

## Failure and memory contracts

Only the root descriptors require a query-sized vector. Charge its
full width before dictionary lookups and retain the charge until
completion or unwinding. The two chain records, syntax arrays and
reverse state have fixed size. Reader buffers, their separate storage
budgets and the process allocator remain outside the descriptor charge.
A packed reader may decline before emitting anything. Once it emits a
key, a decline, duplicate, length mismatch, nested error or cancellation
discards the provisional result. Never retry a failed prefix. Ordered
successors use checked addition, including an endpoint at the highest
positive ID. Weights clamp at one above the largest `u64` count.
Multiplication by zero still annihilates an oversized intermediate.
A final overflow follows the existing aggregate failure path.

The focused tests enumerate all 4,096 graphs on two extreme IDs and
three predicates in both second-edge orientations. They also inject
errors and cancellation at each paid scalar prefix, interrupt packed
callbacks and test reservation refusal followed by a successful retry.
Typed bags exercise blank nodes, alternate numeric lexical forms,
inverse continuations and unsupported scopes.

```sh
cargo test --locked -p triplelight-exec --lib agg::count::mass::optional_chain
cargo test --locked -p triplelight-exec --lib --features rdf-12 agg::count::mass::optional_chain
```
