# Terminal counts of independent triple patterns

A global COUNT of independent triple patterns has one result
binding, even when its source bag cannot fit in a machine integer.
The existing evaluator already multiplies prefix counts for such
inputs. Its product and its aggregate result both use unsigned
64-bit integers. This trial widens a single terminal result while
preserving the result type, term identity and storage errors.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[COUNT over a basic graph pattern] --> B[Check independent positions]
        B --> C[Multiply exact prefix counts in u64]
        C --> D[Bind aggregate alias]
        D --> E[Project xsd integer]
    end
    subgraph After
        H[Root SELECT expression] --> I{Only project a single COUNT alias}
        I -->|no| A
        I -->|yes| J{No repeated variables or blank patterns}
        J -->|no| A
        J -->|yes| K[Multiply exact prefix counts in u128]
        K --> L[Check zero and final overflow]
        L --> M[Serialize one xsd integer]
    end
```

Each triple pattern uses variables distinct from every other
position in the BGP, including the predicate. Restricting a
solution mapping to one pattern therefore picks one matching
triple or confirms a true ground atom. Conversely every choice
of a triple per pattern yields compatible bindings, and the
number of tuples is the product of the cardinalities. This
works with repeated constant predicates, blank data terms,
zero rows and lexically distinct numerals.

Every factor is nonnegative. Once a positive prefix exceeds
the representable range, a continuation of positive integer
factors cannot bring it back. A subsequent zero forces the
final answer to zero. An explicit overflow state distinguishes
the largest valid integer from a product beyond the range.
A surviving overflow reports the existing aggregate error.
No answer is emitted on a storage failure or cancellation.

## Boundary of the integer result

[SPARQL 1.1 §18.5.1.2](https://www.w3.org/TR/sparql11-query/#defn_aggCount)
gives COUNT the datatype `xsd:integer`.
[XML Schema 1.1 §3.4.13](https://www.w3.org/TR/xmlschema11-2/#integer)
defines an unbounded mathematical value space. This trial handles
the interval from zero through 2¹²⁸ − 1. It formats the exact decimal
digits of the product into a typed literal. Both the ID and decoded
paths preserve that lexical form in
[SPARQL JSON](https://www.w3.org/TR/sparql11-results-json/#bindings-results).

Set `TL_FACTOR_PRODUCT=wide` for a root projection of a single
alias of global non-distinct `COUNT(*)` over a BGP with at least
two triple patterns. Existing count pushdown must be enabled.
The guard proves that the variable bound by the group feeds
the alias and that the projection emits only this alias.
It excludes grouping keys, expressions on the count, ORDER BY,
slices, HAVING, additional aggregates, subqueries in the BGP,
OPTIONAL, blank-node patterns and triple terms. Neither numeric
comparison nor decimal conversion consumes the wide output inside
the query. Those operations retain the existing expression
evaluator and its numeric limits.

The proof uses one stack bitmap over at most 128 registered
variables, including aggregate and alias slots. It examines
terms before probing the dictionary. An unknown fixed term
makes its factor zero. Every other atom uses the active graph's
exact count on the permutation with the longest fixed prefix.
The operator checks cancellation during the proof and before each
factor, and checks again before emission. A zero can annul a
large number, but cannot annul a storage error that has occurred.

The single projected ID holds an eight-byte reservation through
handoff. No source member solution needs a row vector. These
figures describe query reservations. They exclude the query
text and algebra, expression scratch and interned terms, the
serialized result, dictionary memory and allocator overhead.
Keep sampled worker RSS and private footprint separate.

## Reproduction on generated graphs

The [test driver](../../crates/triplelight-exec/src/agg/tests/product_count.rs)
uses a new process for each environment choice. It compares
ordinary enumeration with the enabled path on small graphs,
checks exact typed results through direct IDs and decoded
solutions, and verifies fallback for arithmetic, comparisons,
decimal casts, filters and other consumers. It also covers
cancellation, storage failure and recovery under the same
memory budget. A separate arithmetic test checks the exact
maximum and the next power of two.

```sh
cargo test --locked -p triplelight-exec --lib product
cargo test --locked -p triplelight-exec --lib --features rdf-12 product
```
