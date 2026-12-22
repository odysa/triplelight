# Independent delivery bounds after checking the residual control

The [direct HDT validation](../../../bench/results/wd-cardinality-hdt/RESULTS.md)
extends the [subject-only ledger](subject.md) in two steps. Across
the same 2,658 assignments the calibrated primary now identifies
1,138 bags exceeding 100,000 rows. The extended attempts raise
that number by one. None of the new exclusions changes the
1,211 original successful typed comparisons.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[1148 subject counts] --> B[1120 independent exclusions]
        A --> C[311 unsupported direct queries]
    end
    subgraph After
        C --> D[44 more original counts]
        D --> E[18 new exclusions]
        C --> F[267 without original counts]
        F --> G[2 additional diagnostic counts]
        G --> H[1 new exclusion]
        E --> I[1138 after calibration]
        B --> I
        I --> J[1139 with extended attempts]
        H --> J
    end
```

## Conditions on the new evidence

The primary and extended-control gates each retain a timeout on
the same supported typed query. A later [order-only
check](../../../bench/results/wd-cardinality-hdt/calibration.json)
obtained the known 65 rows on one permutation. The other
permutation timed out. This permits a separate **post-primary**
analysis that requires coverage of each supported control across
attempts. It preserves the two failed gates. The reordered
control itself contributes no new count. This distinction matters
because the later permutations were selected after the timeouts.

For the [first step](../../../bench/results/wd-output-limits/calibrated.json),
check that the 1,192 direct answers include all 1,148 subject
answers without alteration. For the [second step](../../../bench/results/wd-output-limits/extended.json),
check that the 1,194 answers include all 1,192 without alteration.
Every new size is checked against prior exact sizes, independent
lower bounds and any corresponding native probe. No disagreements
were found. The reference uses the same mapped HDT graph. A
numeric agreement does not establish typed bag equality.

| Newly checked answers | Added sizes | Already exact | Prior threshold | Previously unknown | Above 100,000 |
|---|---:|---:|---:|---:|---:|
| Calibrated original joins | 44 | 7 | 19 | 18 | 37 |
| Extended joins alone | 2 | 0 | 1 | 1 | 2 |

The seven calibrated lengths within the row limit include one
zero. All seven already had exact evidence. Both extended sizes
are over the limit and one had a previous threshold. The other
265 direct assignments without a size from these methods may
still have other independent witnesses.

## Same denominator throughout

| Stage | Exact sizes | Threshold only | Neither | Independent exclusions | With native witnesses |
|---|---:|---:|---:|---:|---:|
| Subject only | 1,969 | 399 | 290 | 1,120 | 1,154 |
| Calibrated primary | 2,006 | 380 | 272 | 1,138 | 1,172 |
| Extended | 2,008 | 379 | 271 | 1,139 | 1,173 |

The calibrated delivery ceiling is 1,520 and the historical
comparison ceiling is 1,491 after excluding 29 under-limit
blank cases. The extended pair is 1,519 and 1,490. Including
conditional native arithmetic gives 1,486 and 1,457 at the
calibrated stage, then 1,485 and 1,456 after the extension.

The 32 MiB JSON lower bound excludes 700 cases at calibration
and 702 with the extension. The complete-buffer 1 GiB model
excludes 439 at either stage. All already exceed the row limit.
These are output constraints under the stated [representations](README.md).
Streaming may avoid the full buffer.

Neither stage reclassifies any of the 752 joint memory refusals.
Each meeting run still has 555 independently over the row limit,
34 additional conditional exclusions, 154 unresolved, eight
ordinary small and one under-limit blank case in this group.
Among archived ID meeting runs the number of observed sizes still
lacking verification or a sufficient exclusion falls from 99 to
81 and then 80. Of those 80, 63 observed sizes exceed the row
cap and remain uncredited.

## Reproduction

Use the pinned private query checkout. No fresh store access is
required. Two hash seeds reproduced both reports. The [tests](test_calibrated_union.py)
bind each report to its immediate predecessor and hash.

```sh
P=bench/results/wd-output-limits
python3 -B -m unittest docs.vldb.output_limits.test_calibrated_union
python3 -B -m docs.vldb.output_limits.calibrated_union "$CHECKOUT" "$OUT/calibrated.json"
python3 -B -m docs.vldb.output_limits.calibrated_union "$CHECKOUT" "$OUT/extended.json" --diagnostic
cmp "$P/calibrated.json" "$OUT/calibrated.json"
cmp "$P/extended.json" "$OUT/extended.json"
```
