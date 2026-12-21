# Independently anchored lower bounds on original WDBench outputs

**122 of 594 previously unanchored queries must exceed the 100,000-row
cap under the pinned inputs.** The original 818 known exclusions and these
122 yield 940 of 2,658. This panel uses the [earlier reference ledger](../wd-cardinality/README.md)
and [mapped graph registration](../wd-cardinality-hdt/registration.json)
only. It predates the new independent HDT counts and omits other
experiments adding reference sizes, active-domain refinements or native
snapshot information. Do not add totals across those studies. Deduplicate
on original query identity. No original observation, timeout, typed
status or run denominator changes.

The [proof and assumptions](../../../docs/vldb/injection/README.md)
reduce the question to constructing injective images of independent
source solutions inside a target bag. The same pattern can use more
than one source. Counts can be multiplied across independent components
and added over disjoint projected term cells or tagged path branches.
Unknown lower bounds are zero and never evidence of emptiness.

## Denominators and ablations

* Of 2,658 normalized star projections, the earlier ledger includes 1,248
  complete solution sizes, including counts without typed proofs, and
  816 additional strict row thresholds from Jena. Two complete sizes also
  exceed the cap. None of the 594 remaining cases has such an anchor.
* Only single-branch, supported, positive anchors can supply witnesses.
  There are 699 direct and 918 path sources plus three graph facts.
  For each target, all ten methods exclude its own size. The strongest
  gives a positive lower bound on 321 of the 1,248 exact-size controls.
  No positive control bound exceeds its known size. This leaves 927
  exact controls with no informative inequality. This check reuses
  reference-side data and does not independently execute a query.
* The strongest method proves a positive lower bound for 148 of the 594
  unanchored targets. Of these, 26 remain at or below the threshold.
  The 122 new exclusions comprise 40 paths, 20 C2RPQs, 44 OPTIONALs and
  18 multiple BGPs. There are no new single-BGP exclusions.

[initial.json](initial.json) preserves every aggregate and commits the
ordered proof stream. The table isolates which method changes the ceiling
decision on the 594 previously unanchored targets.

| Allowed evidence | Positive lower bound | Above 100,000 |
|---|---:|---:|
| Graph facts only | 22 | 17 |
| Include direct source witnesses | 117 | 88 |
| Include path source witnesses | 126 | 97 |
| Also select safe OPTIONAL bodies | 127 | 98 |
| Previous row plus disjoint cells | 127 | 98 |
| Safe OPTIONALs plus independent products, no cell sums | 148 | 122 |
| Both sums and products | 148 | 122 |
| Also try OPTIONAL subset factorization | 148 | 122 |
| Sums and products plus fixed-separator tables | 148 | 122 |
| Best of all | 148 | 122 |

The two more expensive extensions improve eight and one individual
numeric lower bounds respectively, with **zero new threshold crossings**.
The same 122 labels cross using the simpler component product rule.
Distinct-cell sums improve some lower bounds but add no exclusions
in either comparison. The top-level operation in the final 122 proofs
is a single source in 68, an independent product in 29, a disjoint sum
in 13 and an alternative sum in 12. A selected operation may tie another
proof, so these counts alone cannot measure necessity.

## Cross-checks

* [shape.json](shape.json) commits the structural sequence from two
  parsers. The independent ARQ reader checks all 2,658 wrappers, terms,
  variable names, relevant path operators and optional boundaries.
  A negated link is opaque and only its operator position is retained.
* [tiny.json](tiny.json) covers all 256 edge masks on two nodes and two
  predicates plus four graphs stressing additional roles, term kinds or
  labels. Explicit bag evaluation checks 55 queries on each graph and
  nine lower bounds on each target, 128,700 inequalities in total. No
  inequality fails. This finite exercise does not establish correctness
  for arbitrary software or every SPARQL pattern.
* [scope-topology.json](scope-topology.json) reports 1,291 optional
  arms in 498 originals. One arm meets a conservative exposure screen.
  The [self-join argument](../../../docs/vldb/injection/README.md#scope-audit-for-the-previously-observed-nested-issue)
  discharges its specific shape. On 19,683 finite test bags the size
  condition is exact, including 35 equalities. This does not verify a
  runtime optimizer.
* [Original mutation pairs and W3C probes](scope/README.md) retain earlier
  implementation discrepancies. [The additional compatibility matrix](matrix/README.md)
  separates default and altered evaluator settings on tiny graphs.
  Neither packet establishes an error rate for the benchmark.

## Replay

Run from the repository root. Use the WDBench source at
`6767ee2612ad0cde510c3e2791f4ad7acf7794ab` as `source`, containing
`Queries/`. [The preparer](../../vldb/wdbench/prepare.py) checks all
five byte digests. Use a private fresh directory as `scratch` and the
[pinned Java tool](../wdbench-hdt-tail/registration.json) as `tool`
with its 32 jars under `lib/`. No live graph access is required.
The optional private output contains per-query numbers, references and
proof digests. Do not publish private inputs or individual proof labels.

```bash
set -eu
umask 077
evidence=bench/results/wd-injection-bounds
python3 -B -m docs.vldb.injection.shapes "$source" "$tool" "$scratch/shape" > "$scratch/shape.json"
cmp "$scratch/shape.json" "$evidence/shape.json"
python3 -B -m docs.vldb.injection.tiny > "$scratch/tiny.json"
cmp "$scratch/tiny.json" "$evidence/tiny.json"
python3 -B -m docs.vldb.injection.scope_risk "$source" > "$scratch/scope-topology.json"
cmp "$scratch/scope-topology.json" "$evidence/scope-topology.json"
for seed in 4 5; do
    PYTHONHASHSEED="$seed" python3 -B -m docs.vldb.injection.bounds "$source" \
        --private "$scratch/private-$seed.json" > "$scratch/aggregate-$seed.json"
    cmp "$scratch/aggregate-$seed.json" "$evidence/initial.json"
done
cmp "$scratch/private-4.json" "$scratch/private-5.json"
python3 -B -m unittest docs.vldb.injection.test_injection docs.vldb.injection.test_scope docs.vldb.injection.test_matrix
shasum -a 256 -c "$evidence/SHA256SUMS"
```

Both seed orders yielded identical public and private bytes. The private
commitment is `ae6d64a0628c35f1cdb57347ce102b5c9a0fbfd83dffd43ee547c81616907f3c`.
The public proof-stream commitment is
`07016f44dbfacc13f6f76a07b9aafd1fb950eafd9c9501ce605c71974ac555a3`.
These are integrity checks. Reconstructing the witnesses requires the
pinned query source.
