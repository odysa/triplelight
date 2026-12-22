# Mixed path products and independent full-bag verification

The [scope receipt](../../../bench/results/wd-product-bags/scope.json) fixes 103 candidates among 1,199 WDBench path requests, 2,658 in the full suite. The existing disjoint path product requires a terminal closure in every component. Here one component has a terminal closure and a separate component has a fixed edge. This is a retrospective search prompted by an unsupported 31,986-row result. The selection rule uses syntax alone. Cardinalities and historical outcomes enter only the later breakdown.

## Scope before seeing a new answer

`scope.py` reads the frozen SELECT projection with an independent path grammar. A walk root has a private variable subject, two labeled steps in sequence, a terminal star or plus, and a constant terminal object. Either step may be inverse. Mark all such roots first. An ordinary edge to a fixed endpoint establishes a new component at its variable endpoint unless already marked. Every remaining edge must touch one root, with a constant guard or a fresh variable leaf at its other end. Limit to 16 patterns and two to four roots including both types. Distinct variable names can still bind to the same RDF term.

| First decision on a path request | Requests |
| --- | ---: |
| Outside the supported expression grammar | 757 |
| No extra component with a fixed endpoint | 294 |
| Unsuitable anchor or repeated walk root | 31 |
| Unassigned or coupled extra edge | 5 |
| Variable predicate | 5 |
| Repeated leaf | 2 |
| Width or no walk | 2 |
| Eligible | 103 |

All 103 have one walk. Ninety have one fixed component and thirteen have two. Ninety-seven have no extra guard, 92 have no variable leaf. References cover 46 exact typed bags including two empty, 56 cardinalities above 100,000 and one positive cardinality below that cap without a typed bag. All 22 joint historical memory failures among these requests are **over** the delivery limit. A runtime improvement here cannot recover any of those 22 end-to-end SELECTs at that limit. A COUNT mirror is a distinct diagnostic task.

A walk from the constant endpoint first computes the set of reachable hidden values. Each hidden value supplies one posting for the next step. The same visible root reached through two hidden values must contribute twice. A repeated edge to a constant then contributes one Boolean predicate. The direct component supplies exactly one posting. The disjoint visible bags multiply.

## Verification path

```mermaid
flowchart TD
    subgraph Earlier
      p[HDT mapped graph] --> a[Anchored nested loops]
      a --> c[2048 rows and 8 MiB]
      c --> d[One blank per row signature]
    end
    subgraph Proposed
      g[Same mapped graph] --> b[Same anchored nested loops]
      b --> e[100000 rows and 32 MiB]
      e --> v[Typed bag with hidden multiplicities]
      v --> w[Exact marginal factorization]
      w --> h[One global blank-node bijection]
      h --> t[Canonical full bag digest]
    end
```

The [registration](../../../bench/results/wd-product-bags/bindings-plan.json) commits to a two-limit transformation of a private copy of the Java source. The graph and JAR hashes, 12 s per request, 300 s query phase, 360 s worker limit, 1,280 MiB heap, one serial JVM and 300 s for input hashing stay fixed. The output ceiling tests the ASCII buffer before its final newline. The worker checks the number of rows before publishing any part of a bag. Each refusal retains its reason and work counters without a digest.

The earlier 16 Jena controls retain their order. Add both empty product controls, then the smallest and largest remaining historical products with 2,049–65,536 rows, breaking ties by query hash then request key. The unique eligible positive at most 100,000 rows lacking a typed answer goes last. To accept a target all 20 controls must pass with exact original bag hashes, its length must match the earlier count, and its entire bag must admit [one consistent relabeling](partition.md). The cardinality and typed groundings share graph data and traversal primitives, so they are correlated references. No target outcome is claimed by this registration.

The [generated fixture](../../../bench/results/wd-product-bags/fixture.json) uses 16 RDF triples, a cycle, two hidden witnesses, linked blank nodes, lexical integer variants, language tags and an empty result. A 2,187-row case now succeeds. A 104,976-row case reaches the row limit and returns no partial bag, then the same process correctly produces six rows. The first fixture instead used eleven slash patterns, giving 22 path atoms plus eleven projection markers. The parser declined width 33 before graph execution. `fixture.replay_width` reconstructs the failed input and verifies the original error digest before replaying the valid width-32 fixture.

## Reproduction

Use the pinned WDBench checkout, Java tool directory, graph and reverse index from [the earlier protocol](../anchors/bindings.md). Give each process a new private directory under `scratch`. Set `stop` to the end of a reserved window in UTC formatted `YYYY-MM-DDTHH:MM:SS`. Keep transcripts and query text private.

```sh
umask 077
p=docs.vldb.product_bags
e=bench/results/wd-product-bags
python3 -B -m unittest "$p.test_partition" "$p.test_reference"
python3 -B -m "$p.scope" "$checkout" | cmp - "$e/scope.json"
python3 -B -m "$p.fixture" "$tool" "$scratch/generated" "$scratch/fixture.json"
cmp "$scratch/fixture.json" "$e/fixture.json"
python3 -B -m "$p.reference" register "$checkout" "$scratch/register" "$scratch/plan.json" --tool "$tool"
cmp "$scratch/plan.json" "$e/bindings-plan.json"
python3 -B -m "$p.reference" acquire "$checkout" "$scratch/acquire" "$scratch/result.json" \
  --tool "$tool" --store "$hdt" --index "$index" --stop "$stop"
python3 -B -m "$p.reference" review "$checkout" "$scratch/acquire" "$scratch/review.json"
cmp "$scratch/result.json" "$scratch/review.json"
```
