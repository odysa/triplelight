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

## Independent-product panel

Apply a [fixed syntax check](terminal_products.py) to all
681 original WDBench `multiple_bgps` cases in the pinned
[query manifest](../../bench/vldb/wdbench/factor_scope.py).
For every qualifying case, keep the original body and replace
the projection with `(COUNT(*) AS ?n)`. These derived queries
measure scalar aggregation. A complete answer to a derived
query cannot establish delivery of the original SELECT bag.

The [scope](../../bench/results/wd-terminal-products/scope.json)
contains 227 independent products with 207 two-atom,
18 three-atom and two four-atom bodies. The archived controls
include 190 earlier joint memory refusals and 37 other cases.
The query manifest pins the input text. The separate store
manifest pins the four-order `derived-55-v1` native graph.
Validate the [archived prefix proof](../../bench/vldb/crj/corpus_memory_pack.py)
and its [published assessment](../../bench/results/crj-corpus/memory/summary.json)
before reconstructing each nonnegative integer product. These
checks establish agreement with archived native data and
arithmetic. Independent graph evidence is a separate comparison.

Nine products are zero, five have one through 100,000 rows
and 213 exceed the historical delivery cap. The two widest
values need 64 and 81 bits. Keep the complete panel, including
cases in the prior supported range, unsupported optimizer shapes,
wrong answers, overflows, refusals and pressure stops.

The [registration](../../bench/results/wd-terminal-products/schedule.json)
freezes both modes, the worker revision, every assignment in
order and the resource guards. Preserve source order within
the even and odd ranks of the eligible cases, starting at zero.
Run `off` then `wide` on the even ranks and reverse the arms
for the odd ranks. Clear inherited experimental settings,
enable the same plan trace and resource accounting for both,
and pass only query text to the worker. One child runs at a
time with a single Rayon thread. Each request gets a new
process and the operating system file cache remains shared.

Use 128 MiB of query reservations, a 64 MiB cache setting,
64 MiB of private scratch, 500,000 output rows and 64 MiB
of serialized JSON. Allow 60 seconds for startup, 3 seconds
per query and 2 seconds of external grace. Stop starting
requests within 90 seconds of the cutoff or below 15 GiB
of free space plus the scratch allowance. Record all 454
outcomes in original order. Retain every timeout and each
missing or malformed reply.

Compare full one-binding JSON documents, including the
projected name and exact canonical decimal integer spelling.
Reject duplicate keys and values outside the range. Validate
the strategy trace separately, including arity, number of
counts, output bits and absence of expanded member rows. A
matching scalar on a fallback path is still a fallback.
Retain each failed shutdown separately. Recompute native
and independent comparisons separately, recording any
conflict. Threshold witnesses alone cannot validate a scalar.

Record runtime reservations and spill counters from closed
ledgers. Sample resident size and physical footprint before,
during and after each request with the earlier
[process sampler](../../bench/vldb/wdbench/factor_meter.py).
The ten-millisecond polling period can miss peaks of short
requests. Process totals include startup and shared mapped
pages. No elapsed-time comparison is planned.

## Replay

Build the embedded worker from revision `e4c95bd43b6c0de2da6ca5a83c5f4943bfd0f2f8`
using Rust 1.100.0 and the
[private worker directory layout](../../bench/vldb/wdbench/factor_verified.md).
Enable `runtime-probe` and preserve its revision and executable
checksums. Use the loader revision in
[the fixed panel](../../bench/vldb/wdbench/factor_panel.py)
for the generated graph only.

```sh
cargo +1.100.0 build --locked --release \
    --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features runtime-probe --bin wdbench-ids
```

Return to this artifact revision and use a new private `OUT`
directory. The generated graph has 256 matches for one predicate
and 255 for the other. Check both policies on thirteen queries.
They include products requiring 64, 65, 81, 121, 128, 129
and 137 bits plus a zero before or after positive overflow.
An unknown predicate and a known but absent ground triple
both test zero handling. Report failures outside the declared
range separately from mismatches. A storage error alone
cannot prove that overflow was its cause.

```sh
P=bench/results/wd-terminal-products
python3 -B -m unittest docs.vldb.test_terminal_products
python3 -B -m docs.vldb.terminal_products "$CHECKOUT" "$OUT/scope.json"
cmp "$P/scope.json" "$OUT/scope.json"
python3 -B -m docs.vldb.product_capture register "$CHECKOUT" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B -m docs.vldb.product_fixture \
    "$LOADER" "$WORKER" "$OUT/fixture" "$OUT/fixture.json"
```

Use a dedicated read-only store window. Set `STOP` in UTC
with format `YYYY-MM-DDTHH:MM:SS`. Keep the request text,
graph terms and individual answers private.

```sh
nice -n 10 python3 -B -m docs.vldb.product_capture capture \
    "$CHECKOUT" "$OUT/schedule.json" --store "$STORE" \
    --worker "$WORKER" --private "$OUT/private" --stop "$STOP"
python3 -B -m docs.vldb.product_score \
    "$CHECKOUT" "$OUT/private" "$OUT/report.json"
```
