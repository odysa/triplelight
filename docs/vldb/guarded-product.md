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
