# WD2 counts before expanding the reference

The [frozen protocol](protocol.md) supplements
[the original full replay](../../../docs/vldb/rescore.md).
[Verification and reproduction](../../../docs/vldb/cardinality/README.md)
explain the limits of the data. This is a retrospective check of
status and cardinality, with no latency claims.

The [slot projection](observations.json.gz) captures 12 verified
full jobs on one boot. The baseline has HTTP and embedded IDs.
Forward, reverse, paired and meeting have both interfaces.
Heuristic HTTP had no verified ID counterpart at capture.
The observer is a separate diagnostic ID run. These archives
predate current main. The [initial report](initial.json) preserves
2,658 assigned queries in **each** job. All have the same
1,211 typed answers and 8,880,047 rows, matching the independent
mapped references. The other 1,447 attempts in each job are
incomplete. None is promoted by this ledger.

## Embedded baseline

The baseline supplied 690 additional complete ID counts on 645 row
refusals, one byte refusal and 44 blank-node refusals. The full
rescorer already identified `c2rpqs/526` as a size agreement on
1,193,507 rows. It did not use the 28 mapped Jena blank-node
sizes. All 28 agree on a further 532,355 rows. This leaves **661
counts without an independent complete size** in the initial
ledger, representing 3,353,043,873 rows.

| Family | ID counts only | Rows | Independent size matches | Consistent Jena row thresholds |
|---|---:|---:|---:|---:|
| single_bgps | 74 | 460,169,946 | 1 | 73 |
| multiple_bgps | 146 | 1,076,182,286 | 12 | 95 |
| opts | 164 | 798,454,874 | 11 | 109 |
| paths | 196 | 805,754,488 | 4 | 168 |
| c2rpqs | 110 | 214,208,141 | 1 | 33 |
| All | 690 | 3,354,769,735 | 29 | 478 |

The Jena threshold column only tests whether the other reader
also exceeded 100,000 rows. It is orthogonal to exact agreement.
There were no threshold or count disputes in the initial report.
The Jena record for each size-checked blank result is still a
blank-node refusal. Independent cardinality does not verify
blank-node identity, column bindings, term spelling or duplicates.

## Observer scope

The archived observer emitted 280 batches across 240 cases.
Ten eligible batches cover ten cases. The other 270 were fixed
endpoints (127), unbound endpoints (75), unsupported shapes (62),
identical endpoints (5) or empty (1). The table applies the
observer's case labels to the baseline ID **outcomes**.

| Observer class | Assigned | Typed matches | ID count only | Memory refusal | Timeout |
|---|---:|---:|---:|---:|---:|
| At least one eligible batch | 10 | 9 | 0 | 0 | 1 |
| Observed, all ineligible | 230 | 128 | 34 | 66 | 2 |
| No hook observed | 2,418 | 1,074 | 656 | 685 | 3 |

No-hook cases include requests that may have failed before the
observer could log any batch. Treating all 2,648 cases outside the
positive cohort as proven ineligible would overstate the evidence.

## HTTP observations and disagreements to retain

In each of five comparable policy pairs, the 116 HTTP row
refusals retained complete binding-array lengths. These agree
with the paired ID counts on all 26,245,186 rows. Of those,
101 also exceed Jena's independently recorded row threshold.
At this stage none of the 116 has an independent full size in
the original rescorer. The 531 baseline HTTP byte overruns have
no accepted size. The heuristic HTTP job also has 116 array
lengths. Its missing ID counterpart stays explicit.

For `c2rpqs/143` the baseline timed out on both interfaces.
The four paired candidate ID jobs reached the cap with precisely
the independently verified 709,993 rows. The corresponding
HTTP jobs exceeded the byte budget. The separate
[expanded HTTP verification](../../../docs/crj-http-stream.md)
does not change the original outcome. The reverse ID job alone
recorded a 9,192,669-row count for `opts/373`. It lacks a complete
reference in this ledger. Timeout versus memory refusal differences
also remain in the per-job statuses.

The next primary target is all 74 single-pattern counts in the
baseline. The endpoint and identifier selection is frozen by
the archived outcomes. No new acquisition is included here.
