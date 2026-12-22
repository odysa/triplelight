# Missing OPTIONAL parents explain 52 unresolved memory refusals

Every one of the **52** selected memory refusals has an independent
output floor above 100,000 rows. The local subject counts alone
prove this for just one. Dropping the unbound-parent contribution
would miss the other 51. The [replay](../../../bench/results/wd-wildcard/report.json)
keeps every original worker status.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[752 paired memory refusals] --> B[154 unresolved on the subject ledger]
    B --> C[52 with dependent OPTIONALs in scope]
    C --> D[1 over the row cap by local mass]
  end
  subgraph After
    E[184 independent projections and checks] --> F[16 controls agree]
    F --> G[73 cardinality intervals]
    G --> H[52 of 52 focus floors above the row cap]
    G --> I[17 of 21 comparison floors above the row cap]
    H --> J[102 of 154 still unresolved]
  end
```

## Verification

The [frozen input](../../../bench/results/wd-wildcard/registration.json)
and [receipt](../../../bench/results/wd-wildcard/capture.json)
cover one serial read of the mapped 1,253,567,798-triple HDT.
All 154 subset projections, 24 distinct global continuation counts
and six additional checks completed. Ten global counts agreed with
the earlier subject scan. The six additional lengths agreed with
typed controls. All syntax, source hash, dependency and graph
identity checks passed. The read used the full 55-object mapping.

The [interval calculation](README.md) preserved all existing
independent lengths, lower bounds and native witnesses. Two private
replays with different Python hash seeds produced byte-identical
aggregate reports. Workload text and raw transcripts remain private.
The HDT code and data source are shared with earlier references.
Their results are independent of the native query engine.

## Original SELECTs

| Group | Assigned | Local floor above cap | Full floor above cap | Straddles cap | Upper within cap |
|---|---:|---:|---:|---:|---:|
| Unresolved joint memory refusals | 52 | 1 | 52 | 0 | 0 |
| Other admitted assignments | 21 | 4 | 17 | 3 | 1 |
| Total | 73 | 5 | 69 | 3 | 1 |

A missing parent increased the floor for 71 originals. The floor
crossed the row cap for 64. Both endpoints coincided for two
comparison assignments. One was a previously known empty result.
The other already had an independent over-cap proof and now has an
exact size. The three straddling intervals alone leave row eligibility
open. Prior exact answers can still resolve those cases.

Even the minimum [JSON framing](../output_limits/costs.py)
exceeds the protocol limit for all 52 focus assignments. A model
that buffers a complete dense table also exceeds 1 GiB on all 52.
This is a conditional implementation bound. Streaming, an aggregate
or a different result contract can avoid a complete dense table.
The floors cannot identify the structure that consumed the original
worker's memory or certify a typed answer.

## Keep the registered denominator

This report starts with the frozen
[subject-only ledger](../output_limits/subject.md). It adds 53
independent row exclusions out of the 69 proven here. Sixteen were
already excluded. Of the 53 additions, 52 came from the focus group
and one from the comparisons. Independent exclusions rise from
1,120 to 1,173 of 2,658. Including 34 native-only cases gives
1,207. Counts from separately calibrated numerical and path
extensions require a new per-assignment reconciliation.

The paired meeting records retain 752 memory limits each. Of these,
607 now have independent row exclusions on this ledger, 34 have
only native exclusions, 102 are unresolved, eight have independently
small ordinary lengths and one has a blank-node restriction.
The original 1,211 typed comparisons remain unchanged. These
selected diagnostics support no elapsed-time claim.

## Replay

Follow the [acquisition procedure](README.md#replay) and use the
same private checkout with the recorded scan. The validation tests
also work without a graph or query files.

```sh
P=bench/results/wd-wildcard
python3 -B -m unittest docs.vldb.wildcard.test_{model,review,observations}
python3 -B -m docs.vldb.wildcard.review "$CHECKOUT" "$OUT/private" "$OUT/second.json"
cmp "$OUT/private/capture.json" "$P/capture.json"
cmp "$OUT/second.json" "$P/report.json"
```
