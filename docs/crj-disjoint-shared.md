# A scoped emptiness certificate before disconnected joins

`TL_CRJ_DISJOINT=shared` enables an experimental optimization in a fresh
worker. The ordinary plan remains the default. The [original star
experiment](crj-disjoint-star.md) remains separately selectable with
`TL_CRJ_DISJOINT=1`. This extension addresses a narrower question than
reachability scheduling. Can a disconnected mandatory BGP be disproved
before any potentially large product is generated?

```mermaid
flowchart TD
  subgraph Before
    D["One default graph, one empty seed"] --> P["Two sweeps of a simple star"]
    P --> S["Exhaustion certifies empty"]
  end
  subgraph Shared
    G["Current graph of this BGP"] --> V["Group endpoint occurrences"]
    B["Input bindings in original order"] --> C["Reuse proven rows by relevant slots"]
    V --> C
    C --> E["Check isolated factors by successor"]
    E --> F["Advance lower bounds on shared variables"]
    F -->|Every input disproved| H["Empty BGP result"]
    F -->|Potential match or exhausted budget| I["Original plan with every row"]
  end
```

## Scope and costs

The [dispatcher](../crates/triplelight-exec/src/bgp/product/mod.rs) runs
only in a budgeted flat BGP, after the wide-table choice, with no pushed
filter, range or fused membership selection. It requires 3–16 patterns
with fixed predicates and unequal endpoints, a disconnected variable
incidence graph and 1–32 input bindings. Predicates alone do not connect
patterns. A missing dictionary constant is already handled upstream.
Connected shapes, including a lone star, keep their existing paths.

The [guard](../crates/triplelight-exec/src/bgp/product/shared.rs)
stores at most 32 endpoint variables with one 16-bit pattern mask each.
A local work counter limits an entire invocation to 32 snapshot seeks
across all bindings. There is no heap table or retained cursor. For
at most 32 inputs it checks at most 496 earlier-row pairs for proof
reuse, comparing only the relevant slots. The current graph is fixed
by the caller for that invocation. New invocations receive a fresh
budget and never see earlier certificates. A plan trace reports
`support_seeks`, `support_reuses` and, on proof, `strategy=disjoint-shared`.

The bound counts calls to the active snapshot. A merged FROM graph
may need one member seek per source at each step. The implementation
avoids a count on that view, which could otherwise require a full
merged-prefix scan. Storage errors and cancellation propagate. No
change is made to response caps, query budgets or timeout handling.

## Why each certificate is valid

Fix a graph and one seed. A slot carrying `UNBOUND` is free. Every
other slot imposes its exact term ID. For any pattern that has no
remaining shared variable, seek the first matching index entry.
When both endpoints are fixed, seek the object under the exact subject
and predicate and require equality. A successor strictly above the
object does not satisfy the pattern.

For each repeated free variable \(x\), let \(S_i\) be its values in
matching triples for occurrence \(i\). Any extension must put \(x\)
in \(\cap_i S_i\). The test may ignore a correlation with another
free variable. Doing so enlarges the candidate supports and can
therefore only lose an emptiness proof. Begin with a lower bound
\(\ell=0\). The least member of \(S_i\) at or above \(\ell\) is
another necessary lower bound. If absent, no common key exists.
Otherwise advance to that key. Cycling through the supports until
one full cycle agrees on a key shows that this projection alone
cannot rule out a result. The implementation remembers only the
current lower bound and the number of consecutive agreements.
It moves to the next variable without claiming the join is live.

Earlier input rows may be reused only after they have been disproved,
and only when every variable present in the patterns has the same
binding, including the unbound marker. The graph and constraints are
then identical. An inconclusive row ends the check immediately and
returns every original row to the ordinary plan. This all-or-nothing
rule preserves order and duplicate multiplicities even on mixed input.
The enclosing OPTIONAL still preserves an unmatched left row. An empty
BGP does not authorize discarding an outer aggregate or OPTIONAL.

## Evidence and limitations

The Rust tests enumerate all 4,096 subsets of three binary relations
over two keys. For each graph they check a three-spoke star and a
triangle, each with one extra independent factor. An independent
nested-loop oracle checks three seed configurations and a mixed batch.
This covers 24,576 individual configurations and 8,192 batches. The
test requires that some empty cycles remain undecided. Additional
controls cover active views, merged graphs with duplicate triples,
an unbound graph variable, partial VALUES, duplicate OPTIONAL seeds,
a greater successor on an equality seek and exhaustion exactly at the
last paid seek. A live over-budget product still fails at the same
working-memory limit.

The guard can spend all 32 seeks and save no work. On a small join
even one additional seek can be a regression. A single live row keeps
the entire input on the ordinary path. The fixed per-invocation bound
cannot limit the total work of many graph selections or repeated BGP
calls. These are correctness controls. No corpus speedup, improvement
over the original star guard or default rollout is inferred.

```sh
cargo test --locked -p triplelight-exec --lib bgp::product
cargo test --locked --test graphs disjoint_star::
```
