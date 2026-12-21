# From a shared adjacency to a weighted path count

## Running example

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> <urn:A> .
  ?s <urn:b> <urn:B> .
  ?s <urn:c> <urn:C> .
  ?t <urn:d> <urn:D> .
  ?s <urn:left> ?l .
  ?t <urn:right> ?r .
  ?s <urn:edge>+ ?t .
}
```

Three fixed-object restrictions select sources. One selects targets.
The private variables `?l` and `?r` can contribute several witnesses
at a key. The path contributes one Boolean membership result even
when there are many walks. Given the two groups of independent
patterns, let $m_S(s)$ and $m_T(t)$ denote the number of compatible
bindings on each side. The count equals

$$
\sum_{s\in S}\sum_{t\in T}
m_S(s)m_T(t)\,[s\;\mathrm{edge}^{+}\;t].
$$

This follows by partitioning the natural join by its two bound endpoints.
Within a partition the private bindings are independent, so the number
of pairs of bindings is the product of the two masses. Sharing a variable
other than the path endpoints can invalidate this argument. `COUNT(DISTINCT …)`,
unbound keys, correlated expressions, zero-length paths and nested
optionals need their own semantic checks. The comparison also runs
`SELECT ?s ?t` without `DISTINCT`. It pays for every emitted duplicate.
An aggregate alone cannot reveal a loss of multiplicity compensated by a
spurious result elsewhere.

## Implemented boundaries and intended composition

The left side shows a possible row plan. The optimizer can already
choose specialized routes, so actual control plans must be observed.
The right side is the integration target. Dashed arrows identify
connections requiring new integrated evidence. Solid arrows denote
interfaces with existing isolated tests.

```mermaid
flowchart LR
    subgraph Before[Row plan when selected]
        X[Independent orders] --> Y[Scan and join]
        Y --> P[Candidate bindings]
        P --> W[Closure membership]
        W --> C[Count or SELECT]
    end
    subgraph After[Composition under test]
        I[Logical orders] --> L[Private frames and OSP-backed POS]
        L --> S[Ordered access]
        S -.-> T[Compressed restrictions]
        T -.-> F[Sorted keys with binding counts]
        F -.-> A[Implicit demand]
        A --> R[Competitive reachability join]
        S --> R
        R --> D[Weighted count]
        F -.-> H[Row replay for SELECT]
        M[Representation and budget estimates] -.-> T
        M -.-> A
        U[Reservation and cancellation] -.-> F
        U -.-> R
    end
```

The first two-axis [product implementation](../crj-products.md) handles
one unary constraint per side. [Matching and two-label scheduling](../crj-scheduling.md)
can already skip unresolved sets under the product contract. Neither
measurement establishes the full seven-pattern path above. The
[mask experiment](../crj-posting-fan.md) consumes two legs with a shared
center. Its candidate relation is a union of products indexed by that
center. It cannot be replaced by one global product without adding
spurious pairs.

| Owner | Information crossing the boundary | Invariant and rejection behavior |
|---|---|---|
| Storage | Ordered prefix, seek, count, optional intersection and representation metadata | One snapshot, permutation, dictionary and ID order. Check each donor before exposing bytes. Unsupported fast paths decline before emission. |
| Plan | Choice, estimates, capability checks, applicability reason | Statistics may change work only. Exact execution decides answers. Forced choices and ordinary fallback remain available. |
| Factor producer | Sorted distinct IDs, positive integral masses, retained byte charge | Count private witnesses once. Check sums and products. Return no speculative rows on refusal. |
| CRJ | Two role-specific ordered traversals, demand and certificate policy, live prefix budget | One event per neighbor or list end. Test prior evidence before advancing. A paired round always pays both sides. |
| Runtime | Admission, release, cancellation, spill and peak counters | Attribute private allocations once. Observe process RSS, cgroup peaks and shared caches separately. |
| API | Owned RDF terms, IDs or HTTP results | Shared SPARQL semantics, different clocks. Preserve types, language tags, unbound positions, duplicates and applicable ordering. |

### What a trace must demonstrate

1. Record the actual plan, fallback reason, graph, snapshot, formats,
   worker revision and all controls. Check whether each requested
   component was used. A switch alone is insufficient.
2. Measure local and donor bytes, decoded frames, seeks, input keys,
   candidate multiplicity and materialized rows. A streamed Cartesian
   loop still performs one test per candidate.
3. Record logical events, delivered edges, list ends, physical reads,
   reuse, scheduling CPU or wall time with its clock explicitly named,
   and the certificate family used by the offline solver.
4. Check the independent typed result before comparing time. If the
   neighbor order changed, recompute the oracle using that order.
   For a transposed sweep exchange both endpoint roles and path
   orientation. For a positive self-pair require a nonempty path.
5. Separate trace runs from measured latency. Keep private query text and graph IDs out of public evidence.
   Public artifacts contain aggregate work, checksums and query IDs.

See [the experiment ledger](experiments.md) for the existing evidence
and [the protocol](roadmap.md) for the missing integrated controls.
