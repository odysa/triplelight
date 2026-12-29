# A one-probe forecast error

Each campaign matched all five modeled counters in **160 of 168** nested diagnoses. In the remaining eight, `fill_seeks` exceeded the registered prediction by one. The two predicate orders of the four-rank shortcut account for these misses across both programs and both interfaces. Edge seeks, survivor-order seeks, active peak and depth peak agreed throughout. This pair was diagnostic only.

The discrepancy surfaced in G/H. The explanation was developed after those measurements and before G/E. Both campaigns retain the same [registered predictions](../common/predictions.json) and their original scores. G/E reproduced the discrepancy. No answers, timings or worker records were replaced.

## What went wrong

The original [endpoint model](../common/witness.py) labels local terms 2 through N+1 and uses N+2 for exhaustion. Its early exit for a cached value equal to a target can therefore treat exhaustion as an exact match. Every other nested relation has an outside sink greater than the last candidate. Only shortcut emits the largest local term. Its final target N+2 coincides with the sentinel. The first subject stream appears to hit that target exactly, so the model skips checking the second stream.

In Rust, `Arm::endpoint`, `minimum` and `merge` in `cycles/union.rs` distinguish an absent result from every ID. P has subjects 2, 3 and 4. Q has only 5. After 5 is emitted the next bound is 6.

| Predicate order | Registered final check | Actual cursor protocol | Missing probe | Registered → observed |
|---|---|---|---|---|
| P then Q | P already holds the sentinel from bound 5 | P is absent, Q must be exhausted | Q at 6 | 9 → 10 |
| Q then P | Q advances to the sentinel | Q is absent, P still holds 4 | P at 6 | 10 → 11 |

The extra check only establishes exhaustion. It cannot add a candidate. Its effect cancels in the paired arm difference.

## Independent check

[The second model](audit.py) consumes four sorted iterators and represents exhaustion with `None`. It verifies emitted IDs by set intersection. In [G/H](H.json) and [G/E](E.json), each call triple gives the subject or object axis and predicate, requested bound and result. A null result means exhaustion. All original misses remain in `preregistered_misses`. The separate `posthoc_misses` list applies only the revised endpoint cost.

The trial verifier regenerates the call sequences and checks that they explain the retained summaries. To verify every measured residual from the released captures, run these commands from the trial directory with a fresh absolute output path in `OUT`.

```sh
set -eu
(cd ../path-union-age-01 && PYTHON=python3.12 bash verify.sh --emit "$OUT")
for x in H E; do
    python3.12 -IBS -Werror endpoint/audit.py "$x" common "$OUT/G$x/report.json" \
        > "$OUT/check-$x.json"
    cmp "$OUT/check-$x.json" "endpoint/$x.json"
done
```

The check requires a pinned original report, all 168 accepted nested diagnoses and unchanged forecasts. It exits 3 if residuals remain after the separate calculation or if the registered miss count differs from eight.
