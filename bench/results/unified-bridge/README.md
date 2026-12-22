# Physical stream comparisons on the full Wikidata snapshot

Register the [panel](protocol.json) before the first native comparison in
this series. This extends the [first two orders](../unified-orders/README.md)
and the [other four](../unified-order-extend/README.md) to different images.
The 100M diagnostics finished first. Their receipts supply the census,
production source hashes and dictionary identity. Their timings and
failures stay separate.

```mermaid
flowchart LR
  subgraph Earlier
    T[Production snapshot] --> S[SPO and POS]
    S --> M[One succinct image]
    M --> R[Ordered replay]
  end
  subgraph Comparison
    A[Production snapshot] --> H[Six independent feed digests]
    A --> I[Priced input feeds]
    I --> P[Point permutation]
    I --> D[Succinct support]
    I --> E[Adaptive occurrence]
    I --> F[Grammar catalog]
    H --> V[Full ordered verification]
    P & D & E & F --> V
  end
```

## Fixed schedule and outcomes

The snapshot contains 1,253,567,798 dictionary-encoded triples. Check
every full stream against its production order. Pay the producer,
grouping, synthesis and pipe costs. Give subsequent readers credit only
after successful construction, exact checks and cache preparation.
A failed construction leaves the dependent launches unavailable. No
worker may replace an unsupported operation with a synthetic score.

| Panel | Cold input to construction | Cold and warm orders | Planned phases |
| --- | --- | --- | ---: |
| A, reference streams | Existing production store | All six | 12 |
| P, point permutation | SPO and POS | All six | 13 |
| D, succinct | POS and SPO | All six | 13 |
| E, occurrence | SPO | All six | 13 |
| F, grammar | SPO and POS | SPO, POS, OPS | 7 |

Keep PSO, OSP and SOP unsupported for F. The order within each pass
is SPO, POS, PSO, OSP, SOP and OPS with unsupported orders omitted.
Check the kernel residency of every relevant input before the phase.
Report this preparation separately. Apply a 24 GiB address-space limit,
a 4 GiB disk reserve, a 2 GiB regrouping grant and a 2,700 second
deadline per phase. Physical input and output validation can dominate
measurement. The result is a pipeline cost and cannot identify isolated
reader bandwidth. This is a single fixed-order series. Repeated cache
states are not independent hardware replications.

## Audit

The [driver](https://github.com/odysa/triplelight/tree/4a8546922a4b12307f416f3e13e321b3fdfefa35/bench/vldb/unified/trial)
and [VM script](wd2-bridge-vm) bind the same Linux boot, full source,
31 driver files and seven executables from five source builds. The
[offline reader](recheck-bridge.py) validates every included file and
reconstructs each outcome against the reference archive. Preserve any
unsupported, refused, timed-out, unstarted or malformed phase.

`freeze` checks the transfer manifest, VM script and protocol. Run
`sha256sum -c freeze` from this directory, and
`sha256sum -c bench/results/unified-bridge/drivers.sha256` at the root
of the pinned driver tree. The source revisions and compiler hashes are
bound in `builds`. Binaries, graph files and temporary build trees stay
outside the repository. A registration alone establishes no result.
