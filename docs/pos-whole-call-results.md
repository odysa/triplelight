# Exact zero-price limit under arbitrary terminal retention

On the [reserved 1,253,567,798-row source](pos-wd-holdout.md),
maximum POS storage saving is **5,573,908 B** when no complete
sorted sweep may request more read bytes than an equally cached
inline POS layout. That is 0.1226% of the POS body and 0.0211% of
the 26,451,598,094 B snapshot, or 0.00445 B per triple. This
retrospective optimum assumes fixed reference choices, one
independent donor read per use and no cost per call. A stronger
guarantee also protecting the number of calls can rule out all
sharing, as in the [strict sweep test](pos-sweep-results.md).

| B charged per read | Feasible stored saving B | Upper B | Remaining gap B |
|---:|---:|---:|---:|
| 0 | 5,573,908 | 5,573,908 | 0 |
| 64 | 3,788,250 | 3,788,277 | 27 |
| 256 | 1,093 | 1,093 | 0 |

## Removing repeated decisions

The [first packing](pos-integral-results.md) left an 88 B gap
and stopped before the zero-price pass at 36,948,015 potential
transitions. The [repeated-copy bound](pos-whole-call-proof.md)
committed 459 additional selections and dropped 1,453 copies
before planning the table. Both independent packings now fit
within the unchanged [limits](pos-whole-call-protocol.md).
Their optimum adds 64 B to the attainable saving and lowers the
previous upper bound by 24 B.

| Zero-price packing | Earlier stop | Contracted |
|---|---:|---:|
| Free choices | 2,047 | 135 |
| Distinct types | 41 | 41 |
| Remaining capacity B | 189,476 | 19,177 |
| Binary groups | 195 | 70 |
| Planned transitions | 36,948,015 | 1,342,460 |
| Planned decision bytes | 4,618,502 | 167,808 |

The recovered witness has 7,332 references. It saves 49,983,380
requested bytes and adds 275,993 calls for separate starts.
Retaining a boundary frame at every opportunity saves just
4,430 B with 7,328 additional calls. The worst mixed-reset
sweep still saves 8 B. There are 1,281 individual keys with
possible losses of up to 6,996 B. All numbers refer to aggregate
physical requests in a model of the journal. The experiment
made no queries or index changes.

## Where the fixed adversary fails

At 64 B per call a common reset pattern provides an integer
upper bound on how many primary calls an improving layout could
eliminate under that pattern. The same witness minimized each
price and eliminated two primary calls. Even the strongest
deduced allowance is therefore 128 B. The earlier bound of
66 B survives, and the [one-byte counterexample](pos-integral-results.md)
remains in the evidence.

| Additional price g | Minimum | Primary call ceiling | Peak forward / reverse labels |
|---:|---:|---:|---:|
| 80 | −325,830,449 | 7 | 40 / 13 |
| 143 | −325,838,513 | 5 | 41 / 14 |
| 286 | −325,856,817 | 3 | 46 / 16 |
| 571 | −325,893,297 | 2 | 56 / 20 |

The two directional oracles agreed in all four cases. A common
pattern can undervalue layouts that pay more under a different
mix of resets. One way to recover that information would be to
keep the true maximum in the objective while using this fixed
pattern solely to count whole primary savings.

## Reproduction

The [receipt](../bench/results/vldb-pos-wd-v1/whole.json)
and [bounds](../bench/results/vldb-pos-wd-v1/whole-bounds.json)
include a commitment to each mask, the prior stop and all four
weaker prices through the chain of checks. One low-priority
Python 3.14.5 process on shared Darwin arm64 used 97,763,328 B
peak RSS at the last audit phase, 77.50 s elapsed, 63.82 user
seconds and 0.14 system seconds. The process monitor observed
97,779,712 B peak through shutdown. These are audit costs.

```sh
p=bench/vldb/packed_study
python3 -B "$p/reset_whole_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_reset_whole test_reset_whole_receipts
```

The public checks cover six physical controls and generated
cases with exhaustive subsets, independent per-key partitions,
repeated types and explicit stop conditions. To derive choices
from the [original private journal](pos-wd-holdout.md#reproduction-and-retention),
use worker `9864c8923e15f16e9443b042302bbba4019b76a3` or the
identical worker files in this release.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/reset_whole_worker.py" "$s/journal/frames.gz" "$r/whole.json"
python3 -B "$p/reset_whole_check.py" --compare "$r/whole.json"
```
