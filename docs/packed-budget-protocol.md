# Funding a rolling source from the active workspace budget

The [dense source exclusion](packed-source-fences.md) motivated a
different question. Can the same target reader run when a 256 KiB
source buffer would overdraw its owner? This protocol freezes the
intervention and sensitivity grid before any timing comparison.
The rank data have already been examined. A preliminary calculation
found 119 of 248 skewed subsets too large for the empty local 64 MiB
setting and enough potential headroom if both read caps shrank.
These inputs cannot serve as unseen validation.

## Intervention

Only a local rolling source with exact role sizing and ordinary
contiguous unshared V5 storage can ask for a smaller read buffer.
Keep eligibility, candidate order, cancellation, target plans, frame
checks and consumer boundaries. Keep the full cap available.

```mermaid
flowchart LR
  subgraph Before
    A[Actual spans] --> B[Ask for full workspace]
    B --> C[Read or decline]
  end
  subgraph Experiment
    D[Same spans] --> E[Separate fixed charge from source cap]
    E --> F[Request a legal range under one lock]
    F --> G[Debit actual grant or decline]
    G --> H[Read with granted source cap]
    H --> I[Same targets and consumer]
  end
```

For cap `C` and floor `F` the minimum legal request keeps `min(C,F)`
source bytes. Keep all other bytes fixed. Grant as much as possible
up to the original request. Only idle revocable source masks can be
reclaimed. Reclaim to reach the minimum when feasible. Protect idle
data on impossible requests and whenever a smaller buffer already
fits. Keep debits live through callbacks including cancellation and
nesting. Preserve default behavior, split borrowing and whole lenders.

## Frozen controls

* Disabled uses the original reader. `TL_PACKED_SOURCE_FLOOR=frame`
  allows a minimum equal to the maximum legal triple frame of 6,171 B.
  Numeric settings in **bytes** correspond to 8, 16, 32, 64, 128, 192,
  224, 240 and 256 KiB. The maximum is a fixed-width control.
* Model all 431 written-subset occurrences including the 183 short,
  missing or balanced cases. Preserve every refusal and indeterminate
  outcome for the 248 skewed subsets. Report the 170 eligible whole
  groups separately. These are feasible inputs to a reader. Planner
  selection remains unobserved.
* Model the empty 64 MiB POS owner and competing debits of 32, 64,
  128, 192 and 256 KiB. Include the actual 776 B directory, 64-bit
  accounting, single-or-rolling sizing, clipped spans, no grouped
  target planner, no donors and no borrowing. Bound incomplete
  endpoints with compulsory interior and full spans. Separate
  application bytes, read calls and workspace charges.
* Test exact and one-byte-short debits, an invalid floor, cancellation,
  a bad checksum, callback backpressure, an existing competing charge,
  idle and pinned sources and insufficient reclaimable credit.
  Compare the ordered stream and count against generated IDs.
* A later timing experiment requires its own frozen workload,
  schedule and executable identity. This study alone makes no
  throughput prediction and changes no default.
