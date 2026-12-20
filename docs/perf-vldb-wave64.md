# Wave 64 · Which zero-length paths can see a changed object?

The object substitution audit now covers **2,573 of 2,658 WDBench patterns** and **all 30 fixed gate patterns**. The [previous sufficient condition](../bench/vldb/wdbench/sensitivity.md) covered 1,582 and 20. This is a claim about the effect of a specific term mapping on a fixed relation. It says nothing about execution time or whether any particular engine returns a complete correct answer.

[Aggregate receipt](../bench/results/vldb-wave64/support.json) · [Python checker](../bench/vldb/wdbench/sensitivity.py) · [Independent ARQ parser and incidence checks](../bench/vldb/wdbench/jena/HdtSensitivity.java)

```mermaid
flowchart TD
  subgraph Before
    A[Fixed disjoint predicates] --> B[Reject any star or optional path modifier]
    B --> C[Positive paths and groups]
  end
  subgraph After
    D[Match independent parse trees] --> E[Reject variable and affected predicates]
    E --> F[Compute which paths accept the empty walk]
    F --> G[Mark unchanged constants and endpoints of required nonempty walks]
    G --> H[Spread safety across mandatory paths in both directions]
    H --> I{Every endpoint covered}
    I -->|Yes| J[Insensitive under this mapping]
    I -->|No| K[Unknown effect]
  end
```

## Argument

Start with the original HDT term identities and assume exactly the [declared changes](../bench/vldb/wdbench/variant.json). They replace 55 object-only identities on 56 triples under eight predicates. All replacement terms are fresh. Subjects and other terms stay fixed. As in the first audit, a triple using a variable predicate or a path touching any affected predicate disqualifies the entire query. The extended rule handles mandatory conjunctions. It declines a group containing both OPTIONAL and a nullable path modifier because the right side of a left join need not bind a variable.

Let C be the set of old and new object identities. Every edge available to an admitted path is identical in both graphs and has both endpoints outside C. The subject and object domains outside C are unchanged. Thus any walk that encounters a vertex in C must take zero edges and have the same vertex at both ends. This holds for inverse paths as well. It also means a walk with either endpoint outside C can never visit a vertex in C, even at an internal position.

An edge cannot be empty. Inversion and one-or-more inherit the child's nullability. Alternatives combine it by OR, sequences by AND. Zero-or-one and zero-or-more are always nullable. In particular, one-or-more over a nullable expression can be empty. This distinction matters for nested paths.

Mark each unchanged constant and both endpoints of each non-nullable path as safe. Reject a nullable case with any endpoint constant among the mapped terms. Repeatedly propagate safety from either end of a mandatory path to the other. If every endpoint is marked, every contributing walk stays outside C. The same choices of intermediates, endpoint deduplication, variable equalities and joins remain possible in each direction, so the projected answer bags agree. Propagation takes linear time in the number of endpoint occurrences and paths after parsing.

For example, `?x :p* ?y . ?y :q+ ?z` is covered when both predicates are disjoint. The second path forces `?y` outside C. Replacing that second pattern by an OPTIONAL could leave an isolated identity binding for `?x` and `?y`. A disconnected anchored component also cannot protect a separate unanchored component. Execution order plays no role.

## Scope and checks

| Family | Selected | Previously covered | Added | Unresolved |
|---|---:|---:|---:|---:|
| Single BGP | 280 | 261 | 0 | 19 |
| Multiple BGP | 681 | 662 | 0 | 19 |
| OPTIONAL | 498 | 476 | 0 | 22 |
| Paths | 660 | 130 | 513 | 17 |
| C2RPQs | 539 | 53 | 478 | 8 |
| Total | 2,658 | 1,582 | 991 | 85 |

The two parsers agreed on 2,619 admitted trees and the remaining exclusions. Of these trees 29 use an affected predicate and 17 have an unguarded identity component. The other exclusions are 38 variable predicates and one unsupported syntax case. Unknown effect does not imply different answers.

The diagnostic rechecks the pinned HDT and reverse index, verifies each affected triple by forward lookup, and compares the two syntax trees per query by digest. Private term digests detect mapped constants. The public receipt contains aggregate counts and provenance. No query text, per-term hash or RDF value is exported.

The tiny graph fixture checks nine newly admitted cases against two separately built HDTs and the mapped dictionary view. Seven counterexamples change their answers and remain outside the rule. Two further cases exercise constants from the changed identities. These supplement the original 25 cases. Reversing the textual order of the protecting pattern does not change admission.

Use the [original setup](../bench/vldb/wdbench/sensitivity.md#reproduction) with fresh Java classes, the checked reverse index and an unused output directory.

```sh
w=bench/vldb/wdbench
WDBENCH_REFERENCE="$tool" python3 -B "$w/test_sensitivity.py" -v
python3 -B "$w/sensitivity.py" "$src" "$hdt" "$work/anchored" \
  --tool "$tool" --index "$work/foq" --heap-mb 1536 --anchored
cmp "$work/anchored/support.json" bench/results/vldb-wave64/support.json
```

This result assumes the exact original HDT relation apart from the mapping. It does not establish equality between archives, validate unrelated RDF normalization or replace the execution and independent-answer requirements of the [paper protocol](eval-plan/PLAN.md). Keep the `derived-55-v1` label in execution reports.
