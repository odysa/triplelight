# WDBench path projection bounds

[Proof, algorithm and architecture](../../../docs/vldb/injection/projections.md) ·
[Report](frozen.json) · [Small-graph replay](fixtures.json)

These are arithmetic predictions for the fixed 481-slot independent path
campaign. They are an exploratory analysis. At 01:22:39 UTC on 22 December
2026 we locally fixed the assignment-to-size digest
`9c25d2ef41ec8a39ffb88458dedc63f37628646414c775b21556195cceffbdfd`,
before acquiring the dedicated HDT path results. This is a local provenance
statement, separate from the [public path registration](../wd-cardinality-paths/).
The preliminary analysis inspected coverage on the historical roster,
including the relationship between some candidate bounds and logged
lengths. Those lengths are excluded from the proof premises.

## Results

A finite upper bound requires a certified projection cover for **every**
additive branch. Equality with an independent lower bound is an exact
prediction. New means lacking an exact input in that row's source pool.
A known threshold is still eligible. Nothing here upgrades a status,
verifies a complete bag or implies new row-cap exclusions after other
studies are deduplicated.

| Exact inputs | Cohort | Assigned | Finite upper | Tighter using two covers | Exact | New |
|---|---|---:|---:|---:|---:|---:|
| Historical, 1,248 | Controls | 24 | 8 | 0 | 3 | 0 |
| | Focus | 306 | 5 | 0 | 4 | 0 |
| | Secondary | 151 | 4 | 0 | 2 | 2 |
| Calibrated, 2,001 | Controls | 24 | 17 | 0 | 3 | 0 |
| | Focus | 306 | 206 | 3 | 11 | 7 |
| | Secondary | 151 | 72 | 2 | 15 | 15 |
| Plus diagnostics, 2,003 | Controls | 24 | 17 | 0 | 3 | 0 |
| | Focus | 306 | 206 | 3 | 11 | 7 |
| | Secondary | 151 | 72 | 2 | 15 | 15 |

* The first pool includes exact historical sizes. Independently certified
  crossings of 100,000 rows enter only the lower-bound calculation.
* The calibrated pool adds the [direct results](../wd-cardinality-hdt/RESULTS.md)
  that passed the **supplemental** comparison. Its two original gate
  failures remain failures. Calibration uses the separately completed
  control, but the calibration-only answer is excluded from the additions.
  The final pool additionally includes two separate numerical diagnostics.
* Twenty-two new sizes follow under either expanded pool. The seven focus
  cases are in `paths`, totaling 106,238,021 rows. The secondary group
  contains two `paths` and thirteen `c2rpqs`, totaling 721,218,112,182 rows.
  All 22 exceed 100,000 rows.
* The only three exact control predictions were empty. The twofold
  cover reduced the upper bound on five slots but recovered
  no further exact lengths here. The final pool leaves 186 targets without
  a finite cover and 266 more with a gap. The implementation searches a
  restricted proof family. Absence of a cover has no general implication
  about answer size.
* An early empty-witness-only check across all 2,658 assignments recovered
  eleven already known zero results and no new empty target. A preliminary
  projection screen on all calibrated inputs found 74 finite bounds in
  the secondary cohort. Requiring the same nullable-source safety rule
  on both sides reduced that count to 72. The exact assignment digest
  did not change. Only the stricter version is used here.

## Small-graph controls

The [standalone check](../../../docs/vldb/injection/projection_tiny.py)
evaluates all 55 earlier patterns against 260 graphs, omitting the
target itself from both searches. For every finite cover, compare the
bounds with the size from explicit bag evaluation.

| Assigned | Uncovered | Covered | Exact | Twofold tighter | Only twofold exact | Contradictions |
|---:|---:|---:|---:|---:|---:|---:|
| 14,300 | 4,159 | 10,141 | 4,571 | 469 | 30 | 0 |

The unit tests compare the optimizer with enumeration on 674 small
instances. They include projected-away sequence witnesses, duplicate
branches, repeated source use, optional variables and a tight triangle
where the twofold cover is strictly better.

## Reproduction

Run from the repository root with `source` set to the private pinned
WDBench checkout. The fixture replay needs neither that checkout nor
any large graph. Both commands are offline.

```bash
set -euo pipefail
r=bench/results/wd-path-projections
p=docs.vldb.injection
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest "$p.test_projection" "$p.test_injection"
python3 -B -m "$p.projection_tiny" | cmp - "$r/fixtures.json"
python3 -B -m "$p.projection_report" "$source" | cmp - "$r/frozen.json"
```

The report commits to every lower proof, upper proof and interval,
including empty and unknown entries. The full assignment mapping stays
with the private source checkout. Its canonical digest and the aggregate
tables allow direct comparison. No query text, term dictionary,
production database or raw RDF graph is needed in the publication.
