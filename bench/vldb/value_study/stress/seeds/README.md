# Mixed seed and fold checks

This directory is self-contained. Python 3.11+ generates 90 SELECTs over
11 synthetic triples. The offline tests mock all CLI calls. An optional
capture runs existing TripleLight binaries locally. The suite records
correctness only.

```bash
p=bench/vldb/value_study/stress/seeds
python3 -B -m unittest discover -s "$p" -p test_seeds.py
python3 -B "$p/seed_check.py" "$out" --arm V8 "$bin8" "$rev8" --arm V9 "$bin9" "$rev9"
```

Use a fresh output directory with an existing parent. Each revision is
the full lowercase Git SHA for its binary. Save the printed
`report_sha256` as `pin` outside the capture. A difference or incomplete
answer causes exit code 1 **after** the report is written. This also
applies to replay and to inherited differences in an extended capture.

```bash
python3 -B "$p/seed_check.py" "$out" --check "$pin"
python3 -B "$p/seed_check.py" "$next" --extend "$out" "$pin" --arm V9a "$bin9a" "$rev9a"
```

The second command verifies the prior report and copies its checked
answers and images into a fresh directory. Only the additional
binary runs. The prior output remains intact. Check the new directory
using its own printed SHA. The baseline remains the first arm's legacy
layout. The report also compares every pair of layouts and binaries.

## Reading the results

The [generator](seed_probes.py) expands each VALUES solution
independently. Three values join with five witnesses on a common
subject. Duplicate solutions retain their multiplicity. A fixed witness
in the middle of two free expansions gives 15 + 3 + 15 rows. Prebinding
a real numeric object before one free expansion gives 5 + 15 rows.
Placing it between free expansions gives 15 + 5 + 15. Binding integer
`1` cannot select the distinct lexical form `+1`.

| Checks | Count | Criterion |
| --- | ---: | --- |
| Projected bags | 28 | Exact rows with integer or double spelling, IRIs, tags, aliases and duplicate counts |
| Witness correlations | 28 | Row count, target count and count of that target paired with witness zero |
| Encounter order | 18 | Ordinary SUM, DISTINCT SUM and witness count on complete expansions |
| Ordered LIMIT | 2 | Seven rows after descending numeric order then ascending witness spelling |
| Baseline folds | 12 | Known multiplicity and type or overflow constraints, then comparison to the first legacy result |
| Unordered LIMIT | 2 | Seven valid rows respecting the complete bag's occurrence counts |

For the 76 explicit checks, `match` means exact agreement with the
constructed expectation. The 18 encounter checks use the legacy
engine's arithmetic behavior. The five copies of the signed 64-bit
maximum force overflow, leaving the ordinary integer sum unbound.
The distinct encounter sequence +1, −1, MAX yields MAX. For doubles,
each complete pass adds five copies each of −10¹⁸, 10¹⁸ and 5 in blocks.
The next large operand absorbs the preceding 25, so two independent
passes still leave 25. Combining all equal values into a single sorted
pass would leave 50. DISTINCT gives 5.

Varying widths, prebound hits, equal-width but different witness
sets, shorter filtered blocks and two separate aliases can make
the order-sensitive fold depend on traversal. The twelve baseline
controls record `control` for the first legacy result and `same` or
`different` for the other arms. Bag and witness checks have explicit
expectations even in these cases. Valid unordered slices are always
`inconclusive`. Out-of-bag rows and excessive multiplicity fail.
A failed query, timeout or malformed reply is `incomplete`.

## What is pinned

The [collector](seed_capture.py) builds and verifies a fresh four-order
image per layout. Legacy uses ordinary IDs, while source enables source
value IDs and stratified adaptive storage. Each query gets one local
process with a single Rayon thread and an eight-second deadline.
The inputs manifest hashes the graph, SELECTs, generated expectations
and three executable Python sources. For this version its SHA-256 is
`f2fd53c8efd9a70e82bd361a972159509d2e52aaf3fe1a5b3fa873e27d78e1ea`.

The receipt hashes the binary before and after both runs, all six
legacy or seven source image files, and each raw stdout, including
partial output on timeout. It records the supplied source revision.
A revision label alone cannot authenticate a build. The
[checker](seed_check.py) verifies the externally retained report hash,
recomputes every verdict from the saved bytes, and checks the receipt,
inputs and image files without launching the engine. Keep the full
capture private, including outputs for cases that differ.
