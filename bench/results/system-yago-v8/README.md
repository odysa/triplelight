# Weighted POS placement across three physical graphs

**Every active projection adds cold read cost under the bounded
whole-frame model on all three inputs.** Optimizing weighted storage
and reads together still beats independent placement on 19 of 44
scenarios with carry. The largest high-demand prefix improvement in
that model is 13,570 byte-equivalents on SP²Bench, under 0.004% of
the baseline. It saves 37,481 stored bytes and adds 23,911 read
byte-equivalents. There is no basis here for enabling a default.

[Proofs](../../../docs/pos-demand-cut.md) establish the conditions.
[Reproduction](../../vldb/yago_demand/README.md) explains the
[anonymous geometry](profile.json.gz) and [complete scores](summary.json).
The [compact table](summary.csv) retains all 88 comparisons.
The original graphs are the same two biased [YAGO subsets](../system-yago-v6/)
and [SP²Bench 1M](../system-sp2-v1/donors.md). Both extractions of each
profile agreed byte for byte, including the full candidate geometry.
The YAGO team at Télécom Paris publishes the source and adapted YAGO
data under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The [Freiburg workload](https://arxiv.org/abs/0806.4627) is synthetic.

## Inputs and coverage

| Graph | Triples | POS frames | Eligible | Uniform pairs | Links | Predicates | $(p,o)$ keys |
|---|---:|---:|---:|---:|---:|---:|---:|
| Compact | 299,694 | 1,171 | 114 | 21 | 16 | 115 | 143,756 |
| Expanded | 1,001,790 | 3,914 | 1,074 | 20 | 15 | 116 | 845,171 |
| SP²Bench | 1,000,206 | 3,908 | 1,748 | 860 | 836 | 69 | 504,415 |

The 860 eligible uniform SP²Bench projections are drawn from all 1,748
possible offers. A prior priced writer selected only 1,232 offers,
of which 855 are uniform. All three models reuse measured adaptive
lengths. No new query or build timings enter this comparison.

## Which cold reads could improve?

Each row minimizes compulsory donor bytes divided by the primary
payload saved by a descriptor. A ratio above 1 rules out cold payload
savings on **every** active subset under that permission. The last
column repeats the minimization pretending the descriptor costs zero.
It addresses payload only. Even the free descriptor fails on every
strict chain. SP²Bench comes closest, missing by 60 bytes on ranks
2,579–2,912.

| Graph | Permission | Connected intervals | Lowest ratio | Witness ranks | Free descriptor |
|---|---|---:|---:|---|---:|
| Compact | Strict carry | 199 | 3801/3293 | 880–889 | 1267/1171 |
| Expanded | Strict carry | 1,158 | 4835/4139 | 3623–3635 | 967/885 |
| SP²Bench | Strict carry | 95,910 | 1115/858 | 1323–1342 | 335/334 |
| Compact | Unlimited | 641 | 15875/14736 | 236–259 | 15875/15264 |
| Expanded | Unlimited | 11,606 | 15224/14429 | 1041–1087 | 7612/7473 |
| SP²Bench | Unlimited | 179,119 | 77/81 | 1235–1236 | 539/611 |

Every strict ratio exceeds 1. With complete 22-byte descriptors the
bounded call-count argument therefore gives a strict loss for any
active request at any nonnegative call price. An unused descriptor
saves storage and has zero effect on read cost. For YAGO even unlimited
reuse inside one cold request loses for prices from 0 to 256 under
the additional short-component check. Across all unrestricted SP²Bench
paths, exactly three improve payload at 22 bytes per descriptor.
Ranks 1,234–1,236 and 1,235–1,237 each save 6 bytes. Their common pair
saves 28 bytes. The earlier single-scan witness occurs here again.
Charging one call at 64 removes the pair's gain when no primary call
changes. Adjacent raw overlap permits the same three wins.
Unrestricted free descriptors admit 8,860 winning and 163 tied SP²
paths. This sensitivity is outside the current format.

The strict ratios also bound a hypothetical warm fraction. With
all donors warm on fraction $h$ of otherwise identical visits, ignore
calls and charge only the remaining donor payload. Even the best
interval needs $h>1-1/\rho$ to save bytes. The thresholds are 13.36%,
14.40% and 23.05% respectively. These are conditional break-even
calculations, never observed cache rates.

## Why optimize the joint objective?

Use the 44 combinations of four price settings and eleven graph
workloads, each with and without carry. The independent selector
prices every fetch separately, and the cut assumes arbitrary donor
retention and optional reads across gaps. Reprice each selected set
under actual model limits. Every nonsingleton request on these strict
chains covers its complete chain. The general overlap solver and
common-span specialization agree on optimal gain and descriptor
count in every cell. Separate tests exercise partial overlaps.

One visit per $(p,o)$ key with 64 byte-equivalents per call gives the
following results. All columns are joint savings against ordered
inline, in byte-equivalents. Each key fits in one ordered primary
read here. The ideal column uses the cut's relaxed cost. The next
column prices those same choices under bounded carry. All other
columns except the final one use bounded carry. The final column
optimizes and runs without carry.

| Graph | Recorded writer | Independent | Ideal cut | Cut under limits | Bounded | No carry |
|---|---:|---:|---:|---:|---:|---:|
| Compact | 0 | 0 | 4,767 | 2,058 | 4,471 | 4,471 |
| Expanded | 0 | 0 | 4,684 | 2,442 | 4,227 | 4,227 |
| SP²Bench | −752,078 | 89 | 25,120 | −18,148 | 13,570 | 10,922 |

The SP²Bench independent choice takes three descriptors. The ideal
cut takes 943. Bounded service with carry takes 836 and without carry
830. Repricing the latter set with carry earns 13,538. Reoptimizing
the selected set contributes the final 32. In the opposite direction,
using the carry choice without reuse earns 10,894, losing 28 against
the no-carry optimum. The cut choice without carry loses 20,920.
Taking every eligible descriptor with carry loses 37,804,366.

| Graph | Bounded selections | Stored B saved | Extra read cost | Joint gain as % of ordered cost | Joint gain with scatter |
|---|---:|---:|---:|---:|---:|
| Compact | 19 | 6,277 | 1,806 | 0.003743% | −7,689 |
| Expanded | 17 | 5,542 | 1,315 | 0.000789% | −7,741 |
| SP²Bench | 836 | 37,481 | 23,911 | 0.003976% | 8,834 |

The final column prices physical scatter against the same ordered
inline baseline. Changing this physical order reverses both YAGO
gains. With one tenth of a visit per key and 256 per call, the
independent and bounded selectors tie on all three graphs. They
save respectively 11,761, 12,216 and 115,590 stored bytes, for
joint gains of 9,337.6, 9,497.3 and 91,842 after weighted reads.

## Negative results and interpretation

* With either carry policy, bounded placement improves on independent
  placement 19 times and ties 25 times. The cut choice loses to
  bounded placement 24 times and loses outright to inline 14 times.
  Both comparisons use pre-overflow gain. Carry improves the optimized
  score on nine of the 44 matched cells.
* With carry, 41 of 44 bounded placements add read cost. The remaining
  three have no active projections. At the high-demand 64-byte price,
  only 5 of 114 compact and 12 of 1,074 expanded offers are touched
  by the 24 mapped YAGO slots. The model saves 58,165 compact bytes
  entirely outside that demand. Of 637,890 stored bytes saved on
  expanded, 636,487 are also untouched. Demand shift is a material risk.
* The scatter price exceeds ordered inline for 17 of 44 cells under
  each carry setting. For the ordered SP²Bench full scan at weight
  100 and price 64, greedy primary boundaries force 6.4 extra weighted
  donor cost with carry, or 16.9 without carry. Aligning the primary
  boundaries to the donor partition avoids both penalties with the same
  number of primary calls. Alignment is an offline alternative.
* The worst ratio of a feasible price to the bounded optimizer's
  primary-relaxed lower bound is below 1.000499 over 176 ordered
  and scatter trials. This is an upper bound on the finite layout
  gap. The exact optimal coupled layout remains unknown here.
  The gain and bound are both small relative to total cost.
* The checks cover 2,720 tiny instances and 26,597 layouts, enumerating
  both service choices. An additional 32 instances per carry setting
  enumerate coupled primary and donor partitions. These do not test
  query semantics. The original physical and typed checks remain in
  the source studies.

Changing actual donor width, permitting independent consumption of a
verified lane, serving a rank interval from a certificate or starting
with resident data can escape the lower bound. A shorter descriptor
alone cannot do so under the measured strict geometry. Timed integration
would still have to account for metadata, scheduling CPU, cold and
warm page traffic, ingestion and query mix.
