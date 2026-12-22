# Charging actual primary savings closes the high-price case

On the [reserved 1.25B-row journal](pos-wd-holdout.md), every
complete sorted sweep and reset pattern can avoid extra read
charge at 256 B per request while saving **at most 1,093 B** of
storage. One reference attains this maximum. Even one more
positive-cost item is infeasible. At 64 B per request the
remaining uncertainty drops from 192,984 to 107 B.

The comparison uses the same [all-reset protocol](pos-reset-dual-protocol.md).
Require the worst read charge relative to the equally cached
inline control to be nonpositive. The guarantee concerns aggregate
work in a complete sweep. It does not protect every query and
does not imply a speedup.

| B per call | Earlier feasible | Earlier upper | New feasible | New upper | Gap |
|---:|---:|---:|---:|---:|---:|
| 0 | 5,573,844 | 5,573,932 | 5,573,844 | 5,573,932 | 88 |
| 64 | 3,787,718 | 3,980,702 | 3,788,203 | 3,788,310 | 107 |
| 256 | 1,093 | 402,583 | 1,093 | 1,093 | 0 |

The [earlier upper](pos-sweep-results.md) granted up to 557 primary
savings to every relaxed solution. Here the [dual oracle](pos-reset-dual-proof.md)
charges actual primary changes and the largest cost under the reset
choices for that solution. Hold its active choices fixed and fill
the remaining budget on ranks outside the active intervals to
get a new feasible plan. At zero call price the extra optimization
makes no difference.

## Exact scalar comparisons

`D₀` is the separable minimum ignoring primary call savings.
`D` includes them. Both are integer numerators for the objective
`a E − b S`, with worst excess charge `E` and storage saving `S`.
The upper bound in this table is `floor(−D/b)` before using the
last count test.

| B per call | a / b | D₀ | D | Dual upper B | Peak labels forward / reverse |
|---:|---:|---:|---:|---:|---:|
| 0 | 161 / 93 | −518,375,756 | −518,375,756 | 5,573,932 | 1 / 1 |
| 64 | 485 / 86 | −325,763,633 | −325,794,673 | 3,788,310 | 36 / 12 |
| 256 | 869 / 278 | −400,313 | −400,313 | 1,439 | 7 / 5 |

At 64 B the primary correction improves the scalar optimum by
31,040 units, exactly `485 × 64`. The feasible result adds 485 B
of storage savings over the prior quota. It also costs 22 more
read bytes and one more call at each endpoint. The worst excess
rises from −105 to −19 B equivalents. The new solution still
exposes 1,992 keys with a possible loss, up to 7,912 B on one
key. It uses 4,207 descriptors. Its aggregate savings are small
compared with the 26,451,598,094 B snapshot.

The final test at 256 B minimizes `E − 112 n`, where `n` counts
selected items with positive individual debit. The minimum is
**−111**. Every feasible layout with `n≥1` would give at most
−112, a contradiction. All nonpositive items can be selected
because each shortens the primary frame without increasing any
per-use charge. There is only one. It saves 1,093 B, requests
367 fewer bytes in the fully retained sweep and makes one more
call, for a 111 B gain. This closes the remaining 346 B dual
gap without an integrality assumption.

## Evidence and limits

Both search directions agreed on every active component for all
four evaluations. The positive-count test peaked at five forward
and two reverse labels. The largest active witness tape held
601,554 B. The six [public controls](../bench/results/vldb-pos-wd-v1/reset-controls.json.gz)
also retain the failure to recover a conditioned witness at 256 B
on synthetic V5. Its active choice exhausts the available credit.
The independent control still attains that case's upper bound of
zero. At 64 B on synthetic V5 the conditioned result still leaves
22 B of uncertainty.

The [receipt](../bench/results/vldb-pos-wd-v1/reset.json) contains
both algorithms' work counters, witness commitments, timings and
the active and inactive price decomposition. The [brackets](../bench/results/vldb-pos-wd-v1/reset-bounds.json)
use lower then upper bounds in unscaled stored bytes. The audit
completed on the first attempt in a single low-priority Python
3.14.5 process on shared Darwin arm64, with 97,501,184 B peak RSS,
187.35 s elapsed and 138.89 user seconds. This describes the
audit process. There was no physical index build or query trial.

```sh
p=bench/vldb/packed_study
python3 -B "$p/reset_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_reset_dual test_reset_receipts
```

These commands recheck the published arithmetic and controls.
The generated tests also enumerate every eligible subset and
reset alternative over small instances, including mixed boundaries.
To repeat the interval searches, use the [original private
journal](pos-wd-holdout.md#reproduction-and-retention) and worker
`f6a93ed717547f371d9dbde5e861d0ce594a3776` or the identical
worker files in this release.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/reset_worker.py" "$s/journal/frames.gz" "$r/reset.json"
python3 -B "$p/reset_check.py" --compare "$r/reset.json"
```
