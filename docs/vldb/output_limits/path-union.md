# Delivery limits after independent path counts

The original WDBench run has 2,658 assignments. The updated evidence
proves that **1,216** answers exceed the 100,000-row delivery cap.
Another 30 exceed it according to the native snapshot alone. They
remain conditional. The evidence changes our understanding of the
original outcomes. It does not change a single run status or certify
the individual bindings in a SELECT result.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Archived proofs and direct HDT checks] --> B[1,139 independent exclusions]
  end
  subgraph After
    C[Initial path counter at 768 MiB] -->|incomplete| D[Zero credit]
    E[Separate diagnostic at 1,280 MiB] --> F[Verify 24 controls and remove them]
    F --> G[230 initial sizes plus 69 retries plus 85 secondary]
    B --> H[Check every prior length and lower bound]
    G --> H
    H --> I[1,216 independent exclusions]
    I --> J[1,246 including native-only evidence]
  end
```

## Cohorts and checks

Use the full [calibrated direct ledger](calibrated.md), including its
two separately identified extended outcomes. The first 768 MiB path
counter failed its [registered attempt](../../../bench/results/wd-cardinality-paths/failed.jsonl).
Give it zero credit. All three new stages below come from a subsequent
**post hoc 1,280 MiB diagnostic**. Its [verified capture](../../../bench/results/wd-cardinality-paths/capture.json)
keeps the original packet and records the heap change. Hold back all
24 controls. Twenty-three supplied complete lengths on the initial
pass and one did so on retry. Recheck each against its independent
prior length and reject any missing or conflicting control.

| Stage | Eligible assignments | Lengths checked after holding out controls | Independent exclusions | Including native only | Without independent size or bound |
|---|---:|---:|---:|---:|---:|
| Earlier direct ledger | 2,658 | — | 1,139 | 1,173 | 271 |
| Initial path pass | 306 | 230 | 1,164 | 1,198 | 238 |
| Remaining initial assignments | 76 | 69 | 1,196 | 1,230 | 199 |
| Separate secondary assignments | 151 | 85 | 1,216 | 1,246 | 176 |

The second denominator includes every still-uncovered initial
assignment, whether it received a retry or was ineligible for one.
The 306 initial and 151 secondary records are disjoint. Adding the
three stages of successful sizes gives 384 checked assignments.
Only **77** supply new independent exclusions. Some lengths overlap
an earlier size or row threshold, and others lie within the cap.
The [reducer](path_union.py) checks every exact answer against the
earlier lengths, the strongest independent lower bound and the
available snapshot witnesses. No stage promotes a native-only
answer. Counts include solution multiplicities.

## What this leaves for the engine

The [full record](../../../bench/results/wd-output-limits/paths-extended.json)
has 2,380 independent exact sizes, 102 additional lower bounds and
176 assignments with neither. Of the exact sizes, 1,114 exceed
the row cap. All 102 lower bounds do as well. The conservative
JSON and buffered-output floors exclude no additional assignment.
The 1,199 path-family assignments account for 1,131 exact sizes,
43 lower bounds and 25 still uncovered using independent evidence.

Both meeting configurations retain their original 752 memory refusals.
Of these, 575 now have independent evidence that the final result
exceeds the row cap. Another 30 have only a native exceedance, 135
remain unresolved, 11 have sizes within the row cap and one is in
the separate blank-node category. The independent evidence therefore
establishes at most 1,442 possible deliveries over all 2,658 queries,
or 1,413 candidates for the historical comparison after its 29
blank-node exclusions. These ceilings say nothing about how many queries will finish
successfully. A confirmed delivery barrier can coexist with avoidable
join work and retained intermediates.

## Reproduction

Set `CHECKOUT` to the pinned source checkout containing `Queries`.
Use the public path records and the earlier delivery artifacts.
This replay does not read the graph or run an engine.

```sh
python3 -B -m unittest docs.vldb.output_limits.test_path_union
python3 -B -m docs.vldb.output_limits.path_union "$CHECKOUT" "$OUT/paths.json"
cmp "$OUT/paths.json" bench/results/wd-output-limits/paths-extended.json
```

Two replays with Python hash seeds 11 and 37 produced identical bytes.
The report includes the parent digest for each increment and the
source receipt, cohort size and answer digest for each stage.
