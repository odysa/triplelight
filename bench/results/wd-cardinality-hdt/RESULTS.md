# WDBench direct cardinality evidence

**381 of 384** original direct ID refusals with a numerical observation
match an independently computed size in the primary experiment. Two more
match in a separate extended-limit experiment. One multiple-BGP case has
no exact independent size here. Across all 1,459 direct questions the
original methods yield 1,192 distinct exact readings and the extended
limits add two. The third, control-only intervention is excluded from
both sets.

This is a cardinality result. All 1,447 incomplete outcomes in each
registered native run remain incomplete. Every registered run still has
1,211 independently verified typed results covering 8,880,047 rows.

## Control history

Both [the primary gate](PRIMARY.md) and [the extended-limit gate](DIAGNOSTIC.md)
**failed** because one of thirteen supported typed residual controls
timed out. Six supported subject controls passed, twelve supported
residual controls passed and the nested control remained unsupported.
The original failures remain replayable. We used an additional
control-specific diagnostic. It was selected after the earlier failures
and pinned at `96a6e2e05d867d8738d549cedae76ac29dfc368c` before its
2026-12-21 23:29:21 UTC start. The JVM closed by 23:34:09 UTC.

| First mandatory edge | Per-case ceiling | HDT searches | Consumed hits | Cache hits | Outcome |
|---|---:|---:|---:|---:|---|
| Class restriction | 20 s | 11,890,688 | 21,914,895 | 0 | Timeout |
| Class restriction | 120 s | 51,159,040 | 93,082,755 | 0 | Timeout |
| Link between class members | 180 s | 11,438,037 | 13,871,195 | 2,385,127 | 65 rows |
| Link between their values | 180 s | 77,335,552 | 92,008,050 | 5 | Timeout |

The first alternative supplied exactly the independently typed
65-row control cardinality. This covers every supported typed control
**across attempts**. The other order timed out. Its hit counter before
interruption was over six times the total for the successful order.
The additional record checks the same query against a reference fixed
before acquisition. It does not rerun or rescue any actual workload
refusal. The active graph can be warm. The order test does not identify
an unbiased speedup or validate a production planning policy.

## Target cohort

| Family | Original refusals with sizes | Primary independently matched | Primary matched rows | Additional matches | No size here |
|---|---:|---:|---:|---:|---:|
| Single BGP | 74 | 74 | 460,169,946 | 0 | 0 |
| Multiple BGP | 146 | 145 | 1,050,905,833 | 0 | 1 |
| OPTIONAL | 164 | 162 | 794,415,674 | 2 | 0 |
| Total | 384 | 381 | 2,305,491,453 | 2 | 1 |

The two additional OPTIONAL observations contribute 4,039,200 rows.
There were no numerical disagreements on any comparable completed size.
The first two methods overlap on six readings and agree on all six.
Of the primary 1,192 readings, 415 check independently typed outcomes,
381 check the focus cohort, and 396 supply previously absent main-ID
worker sizes. Of those 396, **395 exceed the 100,000-row cap and one
is empty**. The latter was memory-limited on both main interfaces.
Subsequent targeted investigations do not contribute to this census.

The widest answers are 75, 81 and 93 bits. The numerical streams and
`wide_sizes` retain their exact integers. The historical archive checker
has an unsigned 64-bit length field, so those three results are kept
outside its added anchors. This matters when a tiny collection of
independent postings encodes a very large Cartesian product.

## What can be verified on the two interfaces?

| Historical observations | Assigned | Earlier exact | With primary | With sixfold supplement | Still without exact size |
|---|---:|---:|---:|---:|---:|
| Main embedded IDs, incomplete with count | 690 | 29 | 386 | 388 | 302 |
| Forward embedded IDs, incomplete with count | 691 | 30 | 387 | 389 | 302 |
| Main HTTP, completely received arrays over row cap | 116 | 0 | 35 | 35 | 81 |

The 116 arrays agree with embedded counts on 26,245,186 rows.
Independent HDT enumeration verifies 35 of those lengths, totaling
8,556,500 rows. The other 81 represent 17,688,686 rows. Agreement
between two interfaces alone cannot exclude a shared execution error.
The older Jena evidence also supplies 101 lower-bound confirmations
of a row refusal, which can overlap the exact checks. Interrupted
byte-limited bodies contribute no array length. The original and
augmented ledgers include every observer stratum, including ineligible
and absent-hook cases.

## Cross-checks outside the main cohort

The independent earlier OPTIONAL study has 47 matched source cases.
The subject sweep agrees on 45, including three blank-node cases,
eleven previously native-only cases and seven previously open cases.
Two typed controls have nonlocal arm syntax outside the subject method
and were outside the residual selection. Neither additional count
changes this intersection. Both studies use the same mapped graph.

Of 594 questions without earlier precise or threshold evidence in the
initial injection study, the primary reads yield 245 exact sizes,
the supplement one more. They directly test 54 positive lower bounds
including 47 of the 122 implied row exclusions. No checked inequality
is contradicted, but no positive bound in that intersection is tight.
The primary verifies 197 more row exclusions outside those 122,
the supplement one more. This comparison is specific to that frozen
baseline. It must be deduplicated against other evidence before citing
an overall coverage total.

## Evidence boundaries

```mermaid
flowchart LR
  P[Primary counts and refusals] --> L[Unchanged primary ledger]
  D[Two additional exact sizes at sixfold caps] --> A[Separate augmented ledger]
  P --> A
  R[Typed control evaluated with a different first atom] --> C[Separate control verification]
  J[Earlier independent typed answer] --> C
  C --> L
  C --> A
  L --> O[Optional and injection cross-checks]
  A --> O
```

A verified cardinality says nothing about which bindings occur or how
many times an individual mapping occurs. Independent numerical matches
never convert an oversized, unscored blank-node, memory or timeout outcome
into a successful typed answer. All score tables retain the twelve-job
registered input. Later jobs require a separately named snapshot.

The partial ledger is useful for checking reported numerical work and
locating cases above the output cap. It does not time a new TripleLight
query, materialize the missed bindings, or show performance transfer
between machines. Subject and residual methods share a dictionary and
a mapped graph. Agreement is independent of TripleLight's engine and is
not a second validation of the upstream graph conversion.

## Offline replay

From the root of the checkout, the following commands verify the three
immutable stages and reproduce the two scoring tables without opening
the benchmark graph. The earlier controls deliberately fail and their
unchanged results are asserted in tests.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-hdt
for file in SHA256SUMS primary.SHA256SUMS diagnostic.SHA256SUMS results.SHA256SUMS
do
    shasum -a 256 -c "$r/$file"
done
python3 -B -m unittest docs.vldb.cardinality.test_hdt \
  docs.vldb.cardinality.test_followup docs.vldb.cardinality.test_first_edge \
  docs.vldb.cardinality.test_screen
python3 -B -m docs.vldb.cardinality.calibration | cmp - "$r/calibration.json"
python3 -B -m docs.vldb.cardinality.comparison | cmp - "$r/verified.json"
python3 -B -m docs.vldb.cardinality.direct_ledger --include-diagnostic | cmp - "$r/augmented.json"
```

The [original acquisition](README.md), the [sixfold replay](PRIMARY.md)
and the [control-only order experiment](DIAGNOSTIC.md) include the
separate graph replay instructions. Each diagnostic selects rows using
the **published** previous record so that a faster or slower rerun does
not change the assignment. Independent machines may hit different
cooperative limits. Preserve all differences in coverage and compare
individual completed sizes.

For downstream analyses use
`calibration.counts(java.EVIDENCE)` to read primary **numerical**
measurements only. Passing `include_diagnostic=True` admits the two
additional numerical observations. The extra ordering diagnostic itself
is used as a control only. Both calls check the earlier failed gates and
the new control record. Without the ordering supplement,
`checked.subject_counts(java.EVIDENCE)` checks the subject sweep alone.
The original `screen.counts` and `checked.counts` continue to refuse.

The two private overlap checks require the prior digest-bound inputs.
Set `WDBENCH` to the pinned text checkout, `OPTIONAL_RECEIPT` to
the 47-case receipt and `INJECTION_RECEIPT` to the earlier complete
inequality file. The public summaries expose only aggregate comparisons
and input commitments. The first invocation for each check uses the
primary numerical readings, the second also includes the extended limits.

```bash
python3 -B -m docs.vldb.cardinality.optional_check \
  "$WDBENCH" "$r" "$OPTIONAL_RECEIPT" | cmp - "$r/optional.json"
python3 -B -m docs.vldb.cardinality.optional_check \
  "$WDBENCH" "$r" "$OPTIONAL_RECEIPT" --include-diagnostic | cmp - "$r/optional-plus.json"
python3 -B -m docs.vldb.cardinality.inequalities \
  "$r" "$INJECTION_RECEIPT" | cmp - "$r/inequalities.json"
python3 -B -m docs.vldb.cardinality.inequalities \
  "$r" "$INJECTION_RECEIPT" --include-diagnostic | cmp - "$r/inequalities-plus.json"
```
