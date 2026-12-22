# Six strict scans at the opening bound

The [registered source and comparison](../../study/fixtures/universal-points.md)
at `e7701563cf3a67613c979f843b61ea679c16a338` completed **190 of 190
stages** between 02:08:22 and 02:08:49 UTC on 2026-12-22. The
[15 generated](universal-generated.jsonl) and
[four training](universal-training.jsonl) graphs each had one build,
six original native replays and three sweeps. All 171 replays verified
strict independent reference streams through exact EOF. The earlier
[PSO](sweep-pso.md) and [native](point-transfer.md) controls matched
in image bytes by hash and in counters for their shared actions.
No retries, omissions or refusals occurred in the registered panel.
Smoke tests separately required failure on a one-byte short vector
allowance and a truncated record for each derived order. Canonical
and native feeds had matching counters. These are structural checks
on repeated inputs on a shared host.

## Training

For one order R is the original bounded native scan charge, Q the
replacement scan and T eight times the new scratch word reads and
writes including initialization. The registered conservative comparison
charges zero for the old heap. Each side pays the same opening. The
last column rounds the exclusive upper price for Q + λT < R. See
[all exact fractions and observations](universal-training.txt).
All byte counts are nominal. They exclude heap comparisons, CPU
time, external oracle costs and physical I/O.

| Input | Order | Sweep scratch B | Q | Q−R | T | Q+T−R | Strict λ below |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | SOP | 8,944 | 38,815,256 | −17,897,616 | 5,747,200 | −12,150,416 | 3.114 |
| Ontology | PSO | 8,944 | 41,748,800 | −26,047,504 | 1,264,680 | −24,782,824 | 20.596 |
| Ontology | OSP | 80 | 17,888,272 | −210,840 | 2,384,112 | +2,173,272 | 0.088 |
| Citations | SOP | 0 | 185,042,560 | −171,435,328 | 0 | −171,435,328 | Any |
| Citations | PSO | 0 | 182,220,104 | −21,560,328 | 0 | −21,560,328 | Any |
| Citations | OSP | 0 | 24,942,688 | −13,861,152 | 0 | −13,861,152 | Any |
| Compact | SOP | 37,464 | 170,537,296 | −90,193,224 | 54,195,480 | −35,997,744 | 1.664 |
| Compact | PSO | 37,464 | 160,134,136 | −133,103,048 | 37,531,816 | −95,571,232 | 3.546 |
| Compact | OSP | 1,840 | 115,501,104 | −6,835,840 | 3,131,184 | −3,704,656 | 2.183 |
| Expanded | SOP | 125,224 | 555,115,592 | −475,439,656 | 524,691,800 | +49,252,144 | 0.906 |
| Expanded | PSO | 125,224 | 571,356,992 | −120,995,728 | 95,245,672 | −25,750,056 | 1.270 |
| Expanded | OSP | 1,856 | 670,689,864 | −47,864,680 | 3,156,016 | −44,708,664 | 15.166 |

The three derived scans replace the corresponding native scans in
the six-order sum. SPO, POS and OPS stay fixed. Fresh opening reads
add six times the single charge below to each sum. Amortizing a single
open adds it once. All twelve per-order packed charges fall. At unit
scratch price ten fall and two rise. The expanded graph's SOP incurs
9,623,134 heap comparisons. No training row or object required bitmap
fallback. Only PSO did. This leaves substantial selection risk on
different degree distributions.

| Input | Prior six R | Sweep six Q | T | Q+T−R | Strict λ below | Q/R−1 |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 203,722,120 | 159,566,160 | 9,395,992 | −34,759,968 | 4.699 | −21.67% |
| Citations | 846,020,056 | 639,163,248 | 0 | −206,856,808 | Any | −24.45% |
| Compact | 982,130,136 | 751,998,024 | 94,858,480 | −135,273,632 | 2.426 | −23.43% |
| Expanded | 3,735,258,768 | 3,090,958,704 | 623,093,488 | −21,206,576 | 1.034 | −17.25% |

**Earlier unrestricted visitor.** The same comparisons to the
[general point visitor](slots.md), which can materialize groups,
give the following changes in packed scan reads. Six per-order
regressions remain. The largest is PSO at +398.40% on citations.
There one predicate makes SPO and PSO identical. Both use the sampled
inverse once per row of the triple relation. The earlier PSO visitor
can sort a whole predicate in memory. The final column prices the
new scratch at one per byte and ignores the visitor's own scratch.

| Input | SPO | SOP | PSO | POS | OSP | OPS | Six | Six at unit price |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology | −27.63% | −27.63% | +159.15% | −64.25% | +2.01% | 0% | −8.07% | −2.65% |
| Citations | −6.41% | −6.41% | +398.40% | −31.78% | −34.72% | 0% | +17.55% | +17.55% |
| Compact | −29.35% | −29.35% | +56.06% | −70.66% | +1.69% | 0% | −17.07% | −6.61% |
| Expanded | −12.51% | −12.51% | −5.33% | −80.12% | +0.28% | 0% | −17.87% | −1.31% |

**Opening and vectors.** The shared allowance equals image bytes,
a 16 MiB reserve and one bit per row rounded to words. The two RSS
columns give the highest replay process peak among six original and
six replacement orders in this panel. This includes validation for
each process. The independent driver peaked separately at 651,919,360
bytes including Python reference generation. Allocation overhead and
process state are outside the vector model.

| Input | Image B | Packed reads per open | Shared vector allowance B | Native RSS B | Sweep RSS B |
|---|---:|---:|---:|---:|---:|
| Ontology | 298,569 | 8,934,456 | 17,084,729 | 3,407,872 | 2,801,664 |
| Citations | 1,178,719 | 28,329,896 | 18,000,039 | 4,866,048 | 4,489,216 |
| Compact | 2,582,425 | 47,815,264 | 19,397,105 | 8,175,616 | 5,931,008 |
| Expanded | 11,965,409 | 193,297,392 | 28,867,849 | 17,629,184 | 15,613,952 |

## Adversarial controls

All [45 order comparisons](universal-generated.txt) remain in the
denominator. Counts below are wins, ties and losses in that order.
The empty graph ties throughout with zero scan reads. Its positive
planning floors explain the nonzero admission estimate. Both the
193-row partial word and 321-row nonaligned full-width graph pass.
The equal-object test includes predicate and object IDs at both ends
of the u64 domain.

| Comparison | SOP | PSO | OSP | Six together |
|---|---:|---:|---:|---:|
| Packed | 5 / 1 / 9 | 13 / 1 / 1 | 7 / 1 / 7 | 13 / 1 / 1 |
| Unit scratch price | 4 / 1 / 10 | 11 / 1 / 3 | 5 / 1 / 9 | 8 / 1 / 6 |

The giant single-subject graph retains the PSO regression of 670,464
packed bytes. The flat case has a single object. OSP can therefore
use sequential SPO and pay inverse lookups. Its packed cost increases
from 431,808 to 8,337,448 bytes. This shortcut preserves order but
can be very expensive. Two independent capacity boundaries exercise
the limits at N = 16,256 and K = 127.

| Group | Order | Groups × width | Extra tests | Q−R | T | Q+T−R |
|---|---|---:|---:|---:|---:|---:|
| Row tie | SOP | 128 × 127 | 0 | −3,315,136 | 10,461,168 | +7,146,032 |
| Row overflow | SOP | 127 × 128 | 2,064,512 | +33,695,864 | 17,036,288 | +50,732,152 |
| Object tie | OSP | 128 × 127 | 0 | −4,392 | 10,981,360 | +10,976,968 |
| Object overflow | OSP | 127 × 128 | 32,258 | +7,293,936 | 778,256 | +8,072,192 |

Row overflow pays for 127 complete walks of the OP label permutation.
It increases six-order packed reads from 23,300,768 to 52,639,424.
Object overflow scans 127 bitmaps of 254 words. Both hit the proven
upper bound on the number of overflowing groups.

```sh
for arm in generated training
do
    python3 -B study/fixtures/universal_points.py "results/staircase/universal-$arm.jsonl" |
        cmp - "results/staircase/universal-$arm.txt"
done
```

The metered worker SHA-256 was
`7e9e2fc2516fa58e7bf68f4ca8d07487b56917c0e067f24d4816a94aacc503b4`.
The generated and training ledger hashes are
`cad9e401bad4fe1ec7dd9873337cd4da008ecfc4c5461a22889457cd46c54e57`
and `13ea412e006f90e0c2ca2254eeae46883f0075abb6f2b67d5f1b7a4235a86e98`.
