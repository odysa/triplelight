# How much does pricing actual run departures certify?

The [finite-trace theorem](pos-departure-proof.md) gives an exact
separation on two alternating chains. On the [physical development
panel](pos-pool-results.md) the gain is smaller. In the scalar-price
comparison the square term raises the aggregate lower bound from
430 to 449 pairs. The strongest bounded joint search certifies
**474 pairs against 520 observed**. A matched fixed-price search
with the same per-run cap also certifies 474.

All results use the [standalone protocol](pos-departure-protocol.md).
There are no production changes. A certificate bounds the number
of output pairs. It does not establish throughput, CPU cost or
query performance.

## Physical controls

The standalone reader reconstructed the original 73 verification
records on each of six journals. The [new receipts](../bench/results/vldb-pos-departure-v1/)
retain three scalar certificates for each of seven placements,
including vetoed proposals. An independent reconstruction from
prior physical captures recovers the completion ordinals, widths,
maximum value and both price neighbors on all 126 certificates.
Here and below a neighbor at a negative price is excluded.

The table sums one independently rounded lower bound per admitted
case. The last column takes the smaller observed pair count of the
equal-slot and pooled policies. A given arm contributes its original
weight to these totals.

| Placement group | Cases | Capacity | Fixed uniform time | Bytes | Quadratic | Mandatory terminal | Feasible |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original physical panel | 21 | 388 | 417 | 430 | 449 | 450 | 520 |
| Additional admitted proposals | 12 | 217 | 238 | 246 | 260 | 261 | 301 |
| Vetoed proposals | 9 | 159 | 162 | 163 | 166 | 166 | 191 |

Only the 21 original cases have corresponding paired output
measurements. The remaining two rows use counterfactual schedules.
The fixed uniform time column uses the earlier [price
resolution and run relaxation](pos-forecast-proof.md). The last
three lower-bound columns share exactly the same run cap and
integer price resolution. On 14 of 42 placements the mandatory
terminal adjustment **weakens** the unrounded quadratic result,
with no change after ceiling. On two compact placements it improves
the rounded lower bound by one.

## Matched ablations

The [witnesses](../bench/results/vldb-pos-departure-v1/witnesses.json)
give scalar values, joint prices, fixed-price digests and retained
iterations for each original case. The uncapped group uses the
capacity-only count as an additional lower bound. Both groups
share the same physical inputs and projected search limit.

| Original 21 schedules | Bytes | Quadratic | Mandatory terminal | Variable cuts | Joint |
|---|---:|---:|---:|---:|---:|
| Run cap relaxed in pricing | 425 | 449 | 450 | 472 | 474 |
| Run cap enforced in pricing | 430 | 449 | 450 | 474 | 474 |

Once every run fits the cap, both searches give identical rounded
counts on all 21 cases. The joint witness has a better unrounded
value on 11, ties on seven and is worse on three. Both searches are
finite, with different initial prices. These comparisons do not
order the continuous dual optima. The two-pair fixed-price gain
over the earlier 472 comes from synthetic V5 inline and heavy.
The mixed writer is within 9.71% of the aggregate optimum of this
forward model on the measured inputs.

| Original graph | Capacity | Capped bytes | Capped quadratic | Capped joint | Feasible |
|---|---:|---:|---:|---:|---:|
| Synthetic V5 | 50 | 84 | 98 | 106 | 124 |
| Synthetic V6 | 30 | 33 | 33 | 44 | 47 |
| SP² V6 | 182 | 187 | 191 | 195 | 217 |
| Citations V6 | 9 | 9 | 9 | 9 | 9 |
| Ontology V6 | 15 | 15 | 15 | 15 | 15 |
| Compact V6 | 102 | 102 | 103 | 105 | 108 |

## Artificial 96-chain pressure

The original [synthetic geometry](pos-forecast-results.md#artificial-pressure-case)
streams 4,896,750 records through the same pipe. This workload
contains no graph, dictionary or shared references. Its size
matches the number of frames in the intended billion-triple
workload. No WDBench graph was read.

| Method | Pairs | Scalar price | Peak active lines |
|---|---:|---:|---:|
| Capacity | 10,272 | — | — |
| Earlier uniform time | 446,674 | — | — |
| Bytes | 447,013 | 22,189 | 15 |
| Quadratic | 451,583 | 21,961 | 15 |
| Mandatory terminal | 451,583 | 21,961 | 15 |
| Feasible pool | 526,558 | — | — |

Here byte widths are all 548. The effective cap is 478 records or
261,944 bytes. Each scalar search used 18 evaluations. The seven
placements have identical widths and produce identical certificates.
The [shared Darwin ARM64 probe](../bench/results/vldb-pos-departure-v1/synthetic-96x512.json)
spent 78.24 seconds including input generation and piping. Child
CPU time was 76.73 user and 0.15 system seconds, with peak child
RSS 130,596,864 bytes. The earlier single-price tool reported
93,388,800 bytes. The new cumulative volume vector alone adds
39,174,000 bytes. Neither worker reads a source store or writes
physical POS data.

A [second oracle](../bench/vldb/packed_study/test_departure_stress.py)
checks every stress value without the line envelope. In the first
50,990 rounds, all 96 streams arrive regularly. For a fixed count k,
the sum of `s(s−1)` over run lengths s is minimized by balancing
lengths. Moving one record from the longest to the shortest strictly
improves unequal lengths differing by at least two. For a prefix
of n records the balanced sum is the maximum over integers j of
`2jn−j(j+1)k`. This is convex in k, allowing binary search. The
oracle enumerates possible final runs explicitly across the
remaining 18 rounds on the 95 longer streams, accounting for every
excluded terminal.

## Failures and limits

The compressed [pilot log](../bench/results/vldb-pos-departure-v1/pilots.json.gz)
retains exploratory sweeps and failures, with host paths removed.
The first sweep expected discounting every mandatory terminal to
improve the objective. Synthetic V5 contradicted the claim. The
[proof](pos-departure-proof.md) includes a smaller counterexample
and the incorrect minimum from ignoring expiring pressure lines.
A development test also expected strict separation at m = 1. There
the base run cap already gives n/L. Finally the first stress
checker charged one terminal event on the shorter stream. Its
numerator differed by `2 × 21,961 × 548² × 10`. Correcting the
checker reproduced the frozen worker's value. No measurements
were replaced.

## Replay

The measured worker and drivers are pinned at
[5f2e45c7](https://github.com/odysa/triplelight/commit/5f2e45c7508a73d67ffccd964da3a8f670dc6ab2).
Use a fresh output directory separate from the prior receipts.
The standalone worker has no external dependencies.

```sh
set -eu
P=bench/vldb/packed_study
OLD=bench/results/vldb-pos-forecast-v1
R=bench/results/vldb-pos-departure-v1
mkdir "$OUT"
rustc +1.100.0 --edition 2024 -O -D warnings "$P/buffer_replay.rs" -o "$OUT/replay"
for g in synthetic-v5 synthetic-v6 sp2-v6 citations-v6 ontology-v6 compact-v6
do
  python3 -B "$P/departure_replay.py" "$OUT/replay" "$OLD/$g.json" \
    "$OUT/$g.json" --journal "bench/results/vldb-pos-journal-v1/$g"
done
python3 -B "$P/departure_replay.py" "$OUT/replay" "$OLD/synthetic-96x512.json" \
  "$OUT/synthetic-96x512.json" --synthetic
python3 -B "$P/check_departure.py" "$OUT" --verify "$R/witnesses.json"
python3 -B -m unittest discover -s "$P" -p 'test_departure*.py'
```

Use the evidence revision for the last two commands. The full
40-step check reconstructs every selected witness. Ordinary tests
recompile the worker, verify the sealed physical scalar rows,
compare the analytical stress oracle, check the receipt digest and
exercise the small exact models.
