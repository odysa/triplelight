# External terms inside correlated path tests

The [empty-witness rule](path-external-anchors.md) needs the endpoint
kinds **after** the language's correlation rule has applied. A plain
join constrains the result while preserving the endpoint syntax. A correlated
`EXISTS` requires a version choice.

The default build targets [SPARQL 1.1](https://www.w3.org/TR/sparql11-query/#defn_substitute).
An outer mapping substitutes its bound variables in the pattern before
testing for a result. For a path endpoint already bound on entry this
gives a term. For an unbound endpoint it leaves a variable.

The `rdf-12` feature, also available via `sparql-12`, targets the
[19 November 2026 draft](https://www.w3.org/TR/2026/WD-sparql12-query-20261119/).
The draft initializes a group with `ContextSolution` and joins the
pattern with that solution. A path variable stays a variable even
when a context value is supplied. The build feature selects the
behavior. `VERSION` remains an annotation in the parser.

```sparql
PREFIX : <urn:>
SELECT ?x WHERE {
  VALUES ?x { :missing }
  FILTER EXISTS { ?x :p* ?y }
}
```

On the two-edge graph in the [earlier reproducer](path-external-anchors.md)
the default build should return the missing IRI. The path is tested
from a term, so the identity suffices. The draft build should return
nothing because the variable-only identity excludes external IRIs. A
plain join replacing the entire filter with `?x :p* ?y` should return
nothing on both builds. If `:missing` becomes a subject or object under
an unrelated property, the identity succeeds in all three cases.

## Evaluation boundary

```mermaid
flowchart LR
  subgraph Before
    O[Outer solution] --> I[Ordinary input row to EXISTS]
    I --> P[Column endpoints on all builds]
  end
  subgraph After
    E[Scalar cache miss] --> X[Probe one binding key]
    B[Batch representative] --> X
    X --> Q{Language target}
    Q -->|1.1| S[Capture bound path occurrences]
    S --> R[Evaluate in the new substitution scope]
    R --> H[Restore scope]
    Q -->|Draft| J[Join with context solution]
    H --> A[Memoize boolean if eligible]
    J --> A
  end
```

Path resolution, its temporary substitution scope and the identity test
now live together under [endpoint](../crates/triplelight-exec/src/path/endpoint/mod.rs).
Path operators use the resolved endpoint kind, independent of which
predicate or traversal will consume it.

Collect the subject and object occurrences of each property path in
the current scope. Only variable positions already bound on entry get
an exact term ID. Keep internal blank labels as columns. Substituting
each occurrence changes its role for the path operators but leaves the
ordinary input mapping available to siblings. Supplying a value later in
the group does not turn its other occurrences into explicit terms.
A nested existence test gets a new scope using its current mapping.
On return the previous substitution is restored, including during
unwinding.

The substitution map uses addresses only to identify occurrences within
the temporarily borrowed immutable syntax. The original pattern stays
live throughout the evaluation. A projected subquery is a scope boundary.
Its inner positions get no outer substitution, even when its names
shadow an outer binding. A new existence test there can still use the
local mapping. This follows TripleLight's subquery isolation rule. The
scope boundary is an explicit policy on tests involving local binding
targets, where mechanically replacing a variable in a declaration would
produce an ill-formed pattern.

No address survives in a result or boolean cache entry. An existing
memoized result already accounts for graph and relevant outer term IDs.
The scalar evaluator and all three representative widths of the batch
filter share a single-key probe. The distributive multi-key route admits
only basic graph patterns and their joins and pure filters, so it never
receives a direct path. Expressions inside those filters enter their own
existence tests.
A probe scans the current pattern, stopping at projections and leaving
nested expressions to their own test. With $k$ substituted path endpoints
the sorted table uses $O(k)$ reserved storage, $O(k\log(k+1))$ sorting
time and $O(\log(k+1))$ per endpoint lookup. No table is built for a
standalone basic graph pattern. Draft builds omit the table entirely.

## Tests and limits

The tests compare both orientations, repeated variables, local `VALUES`,
`BIND`, a fresh blank node, literals, graph membership only as a
predicate, nested tests and shadowed names. The initial four tests failed in the default
build on `7fffa6e48`. The first implementation repeated those four failures
even though 247 existing query tests still passed. It covered only the
scalar cache miss and skipped the batch representative route. The fifth
test runs both routes on 80 rows for each of three representative widths.

```bash
cargo +1.100.0 test --locked --test query --features server,async paths::correlated::
cargo +1.100.0 test --locked --test query --features server,async,rdf-12 paths::correlated::
```

The implementation addresses **path endpoints in existence tests**.
It leaves binding and projection semantics for other operators unchanged.
It does not establish full conformance of arbitrary correlated patterns,
nested subqueries or every draft test.
