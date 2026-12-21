# When a probe can change the answer

The executor may specialize a right operand with input bindings.
The reference operation first evaluates the operand in its own group,
then combines compatible mappings with their bag multiplicities.
The distinction matters for [SPARQL 1.1 algebra evaluation](https://www.w3.org/TR/sparql11-query/#evalLeftJoin).
In particular, an unmatched left mapping survives an OPTIONAL only if
there was no acceptable match at that level.

```mermaid
flowchart TB
  subgraph Before
    A[Input and right operand] --> B[Check expression names]
    B --> C[Probe with the input or evaluate independently]
  end
  subgraph After
    D[JOIN and OPTIONAL] --> E[Shared binding decision]
    E --> F[Mandatory variables of each operand]
    E --> G[Can an incoming row bind a relevant slot?]
    E --> H[Expression invocation scope]
    E --> I[Certified probe]
    E --> J[One independent right bag]
    J --> K[Compatible pairs under the existing budget]
  end
```

## A four-triple counterexample

```sparql
PREFIX : <urn:>
SELECT ?x ?y WHERE {
  ?x :r :c
  OPTIONAL { :b :p ?y OPTIONAL { ?x :q :d } }
}
```

Use triples `:a :r :c`, `:b :p :d`, `:b :p :e` and `:e :q :d`.
The inner OPTIONAL succeeds for both values of `?y`, fixing `?x` to
`:e` in each mapping. Neither is compatible with the outer `:a`.
The result is one row with `?x = :a` and `?y` unbound. Substituting
`:a` early would turn both inner matches into misses and produce two
spurious outer matches. Replacing the outer OPTIONAL by an ordinary
join should give an empty bag. The regression suite also has a flat
control whose two rows must survive.

## Sufficient condition used by the executor

Write `M(P)` for a subset of the variables bound on every mapping of
operand `P`. For a union take the intersection of the children's sets.
For a join take the union. For OPTIONAL and MINUS retain only the left
set. VALUES contributes a variable only when every row supplies it.
A projection intersects with its output variables. Totality of an
arbitrary expression or aggregate is never assumed.

Let `B` be the union of domains in the incoming bag. The implementation
asks for individual membership in `B` only when a nested negative or
optional match needs it. Consider an inner `L OPTIONAL R` or
`L MINUS R`. For each name mentioned in `R` and present in `B`,
require that the name is already in `M(L)`. Check both children
recursively. For a compatible outer mapping and solution of `L`,
every shared binding used to test `R` now has exactly its original
value. An incompatible left solution could not have contributed to the
final join. No new shared name can appear for MINUS, whose domain
intersection must be nonempty before it may reject a row. For an
OPTIONAL condition, require every variable to be mandatory on a
contributing side and the expression to be safe to repeat. Thus the
same right mappings qualify and the same left solutions are preserved
when no mapping qualifies. This argument applies per occurrence, so
outer duplicates multiply results without collapsing them.

For local FILTER and BIND expressions the reference variables must
be mandatory in the local operand. A BIND result that conflicts with
an existing binding rejects the pair. An expression error preserves
an otherwise compatible outer binding. A scope test must also account
for **how often** an expression runs. In

```sparql
SELECT (COUNT(DISTINCT ?u) AS ?n) WHERE {
  VALUES ?i { 1 2 }
  { BIND(UUID() AS ?u) }
}
```

the inner group generates one value, shared by both joined rows. If
the BIND moves to the outer group it runs twice. A projection starts
with its own mapping but an OPTIONAL probe can invoke the whole
projection repeatedly. The guard therefore checks its inner expression
tree, including order keys. It conservatively isolates dynamic calls,
EXISTS and unrecognized extension functions. DISTINCT, REDUCED, slicing,
ordering and grouping also require their own input bag when reached
outside a projection boundary.

## Reproduction and limits

Run `cargo test --locked --test query exec::scope`. The
[regressions](../../tests/query/exec/scope.rs) include every subset of a
two-by-two relation, duplicate outer rows, UNION, UNDEF, MINUS, nested
projections, and changes of expression scope. The source pin for the
[three-interface replay](https://github.com/odysa/triplelight/pull/620)
is `474dde0c41a6da0a47fcd615e8b4559ccaf54444`. Each interface agreed
on 47 group cases, 1,092 deterministic compatibility cases and 48
fresh-term tests. An intermediate build still failed 28 of the 48
fresh-term cases. The counts test invocation scope. They cannot establish identifier
entropy.

This rule is deliberately sufficient. The existing independent path can
need a larger right bag and more pair comparisons than a selective
probe. Resource refusal remains possible. These tiny controls do not
establish a speedup, an exhaustive proof of the SPARQL implementation or
a change to the completed WDBench answers. Storage, paths and
experimental feature defaults are unchanged.
