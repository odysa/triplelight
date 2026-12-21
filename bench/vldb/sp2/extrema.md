# Exact extrema for ordered anti-joins

The physical control `TL_OPTIONAL_EXTREMA=1` is experimental and disabled
by default. It operates below projection and aggregation. It never reads a
query name, benchmark predicate, graph identifier or cardinality estimate.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Left BGP] --> B[Right BGP per left occurrence]
        B --> C[Check optional condition]
        C --> D[Emit matches or original mapping]
        D --> E[Keep unbound marker]
    end
    subgraph After
        F[Prove equal per-key domains] --> G[Read left BGP once]
        G --> H[Validate integers and index occurrence positions]
        H --> I[Mark every tied extremum]
        I --> J[Stable retain on left bag]
        H -->|refusal or unsupported value| K[Ordinary optional on same left bag]
        K --> L[Keep unbound marker]
    end
```

The in-memory graph view supplies one typed dictionary and six sorted
orders to independent flat SELECT, grounded path and ordered anti-join
tests. The reduction takes lookup and interruption callbacks. It has no
dependency on the query context. Within the evaluator the
ordinary left join now exposes its continuation to its child operator.
A static decline takes the original evaluation route. A late decline
releases all temporary state before invoking that continuation.

## Proof obligation

Consider a filter `!BOUND(m)` directly around a left join of two
positive basic graph patterns. The marker occurs on the right only.
The condition is a strict comparison of a right-hand value to a
left-hand value, with one of two key specifications.

* Exactly one variable is common to the two patterns. It is the key.
* The two patterns have disjoint variables. A conjunction adds
  `sameTerm` on two key variables, or equality when the left key occurs
  as a subject. RDF subjects in this engine are IRIs or blank nodes. A
  successful value equality here implies term identity. Two nodes with
  the same label can be different keys. Object-only literal keys can
  have equal values and different identities, so the value equality
  shortcut declines them.

Both key and compared value must occur on each respective side and be
distinct variables. Each occurrence in the mandatory BGP binds them.
The operator requires one initially empty mapping, fixed predicates,
no query blank nodes and no quoted triple patterns. It declines other
join conditions, scopes and filter expressions. In particular, a
missing marker, a marker in the left scope, an extra shared variable
or an outer binding takes the ordinary route.

Write `R'` for a bijective renaming of right variables onto a subset of
left variables. The key maps to the left key and the compared value maps
to its left counterpart. The proof checks two syntactic facts.

1. Every atom of `R'` occurs on the left, preserving predicates,
   constants, order of arguments and repeated variables.
2. The remaining left atoms use only the key and variables absent from
   `R'`. Several extension atoms may share fresh variables with each
   other.

For every key present on the left, restriction to the matched atoms
gives a right witness. Conversely, fix any successful left extension
at that key. Every right witness at the same key can replace the
matched part without changing the extension. Thus both sides have
the same **set of compared values per live key**. Their multiplicities
may differ arbitrarily. Additional right keys are either incompatible
or fail the explicit key comparison. A false key comparison conjoined
with a comparison error is false under the
[SPARQL logical operator rules](https://www.w3.org/TR/sparql11-query/#evaluation).

Every successful match binds the marker, hence fails the outer
filter. When no match exists the original left occurrence passes
unchanged, by the
[SPARQL 1.1 LeftJoin and Filter definitions](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra).
The code admits only values the existing numeric decoder classifies
as signed 64-bit integers. Strict comparison is then a total order on
numeric values. A smaller right value exists exactly when the current
left value exceeds its key's minimum. The greater-than case uses a
maximum. Every tied left occurrence survives, including numerically
equal but lexically distinct literals and different hidden witnesses.
The rule carries no assumption about dictionary order. Floating-point
promotion can change pairwise comparisons, so mixed numeric values,
NaN, other datatypes and decoding failures outside this integer domain
decline the rule. Storage errors and interruption still abort the query.

## Bounds and checks

Proof search tries at most 512 atom placements, with at most six right
atoms and twelve left atoms. Failure to find a proof takes the original
route. On acceptance let `n` be the number of left mappings. Sort
occurrence points by key and value using the requested direction. Mark
all positions of the first value per key, then retain marked positions
in original order. This costs O(n log n) comparisons and O(n) memory.
Projection, DISTINCT, ordering, slicing and grouping use the existing
downstream operators. A COUNT mirror still builds its mandatory bag.

On a 64-bit host the additional reservation covers 24n bytes of
occurrence points and 8 ceil(n/64) bytes of winner bits. The budget
simultaneously charges the retained vector capacity and each row's ID
capacity, including spare space. The stack used by proof search and
in-place sorting, individual dictionary decodes and diagnostic logs
are outside this ledger. Trace fields `required`, `inspected`, `groups`
and `outcome` describe the attempt. `required` includes the retained bag.
On a late decline the inspected prefix and its cost remain visible.
The input remains untouched through all fallible validation steps.

Run `cargo test -p triplelight-exec --lib join::optional::extrema` for
both directions against a direct pairwise oracle on every four-row
sequence with two keys and three values, ordered output and COUNT
comparisons against ordinary evaluation, unsafe shapes, mixed types,
an exact reservation boundary, interruption and a late storage error.
