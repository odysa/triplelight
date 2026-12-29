# Sampling a plan from 60,679,682,819 equal slots

**Three cumulative endpoints suffice.** The largest [archived slot requirement](../raw/slots.json) is for the meeting proof family on batch `c2rpqs/143`. The all-cap witness has three outcomes. A uniform integer slot therefore selects a plan with at most two endpoint comparisons. If independent fair bits are available, the interval method can select the same distribution directly in **exactly three bits on average**. A particular draw can require arbitrarily many bits.

| Original index | Half-open slot interval | Mass numerator | Cost at cap 1 | Cost at cap 2 | Cost at cap 16,096 |
|---:|---|---:|---:|---:|---:|
| 0 | [0, 26,265,629,244) | 26,265,629,244 | 43,768 | 55,211 | 478,029 |
| 1 | [26,265,629,244, 31,521,010,893) | 5,255,381,649 | 44,641 | 56,934 | 471,457 |
| 2 | [31,521,010,893, 60,679,682,819) | 29,158,671,926 | 44,139 | 56,163 | 474,879 |

Three 36-bit endpoints fit in **24 bytes using three 64-bit words**, including the denominator. A literal two-bit label for each slot would take 15,169,920,705 bytes. Both are representation calculations. A drawing routine also needs control state and a way to locate the plans. The [derivation](DERIVATION.md) accounts for these separately.

This demonstration selects an index and the corresponding archived plan commitment. The [game evidence](../../crj-price-game-01/evidence.jsonl) is redacted. It provides costs and identifiers, without the executable prefix vectors. Selection assumes the support and probabilities are known. The cost of finding, storing or executing the plans remains outside this calculation.

## Reproduce offline

Start in this directory with CPython 3.12 or 3.14 and its standard library. The first two checks are self-contained. The third re-extracts every support, probability, histogram and plan commitment and joins the original denominator records.

```bash
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_sample.py
python3.12 -IBS -Werror verify.py --evidence ../../crj-price-game-01/evidence.jsonl --slots ../raw/slots.json
```

Supply a slot or a finite binary string, most significant bit first. These examples contain no random draws.

```bash
python3.12 -IBS -Werror sample.py c2rpqs/143 meeting --slot 26265629244
python3.12 -IBS -Werror sample.py c2rpqs/143 meeting --bits 1
python3.12 -IBS -Werror sample.py c2rpqs/143 meeting --bits 101100
python3.12 -IBS -Werror sample.py c2rpqs/143 meeting --bits 01 --method tree
python3.12 -IBS -Werror sample.py c2rpqs/143 paired --bits 111 --order 102
```

The first command selects index 1, exactly on its lower boundary. The single bit `1` leaves the interval decision pending. The longer tape `101100` resolves to index 2 after three bits. The separate tree method can consume a different prefix. Both target the same law. In Python, retain the stepper and supply a fresh suffix after an unfinished draw. The CLI starts a new stepper for each invocation.

```python
from sample import Interval, feed

state = Interval((26265629244, 5255381649, 29158671926))
assert feed(state, "1") == 1 and state.choice is None
assert feed(state, "01100") == 2 and state.choice == 2
```

## Results across the archived supports

[The compact input](laws.json) contains 20 batch/model pairs with 40 intervals. An interval corresponds to one support entry within one game. The two singletons need no bits. Sixteen two-plan distributions require exactly two fair bits on average by either direct method. The remaining two are below. Values in this table count input bits per completed draw under the independent fair-bit model.

| Model on 143 | Equal slots | Rejection | Interval in archive order | Best interval order | Probability tree |
|---|---:|---:|---:|---:|---:|
| Meeting | 60,679,682,819 | 40.769843 | 3 | 3 | ≈2.984862 |
| Paired | 48,386,723 | 36.060108 | 2.5 | 2.25 | ≈2.249973 |

The paired case illustrates a small layout effect. Putting support indices in order 1, 0, 2 lets the two interior boundaries share a binary prefix for one more step. The output still names the original index. All six permutations tie on the meeting case. Both three-plan cases average four boundary updates in the interval method. The probability tree minimizes the number of unfinished inputs at each depth. It may perform more arithmetic per bit.

[Exact costs](costs.tsv) include rational expectations or rigorous bounds from 96 levels, the best permutation, and a cap attaining the ideal ratio. [Budget results](budgets.tsv) cover 8, 16, 32 and 64 bits plus each proposal width, deduplicated. For 143 meeting with a 36-bit budget the probability of needing further bits is 8,039,793,917 / 68,719,476,736 under rejection and 1 / 34,359,738,368 under either direct method. At 64 bits the two direct methods leave respectively two and one unfinished input strings out of 2⁶⁴.

**Bias changes the guarantee.** Using a 36-bit word modulo the meeting denominator raises the worst expected cost ratio by about 0.000612646. Rounding cumulative probabilities down to a 36-bit grid raises it by about 4.69 × 10⁻¹⁴. Both increases are strictly positive against the exact ideal 20,745,032,991 / 17,337,052,234. Every nontrivial archived case showed a positive excess under both forced rules at every listed budget. These are exact logical work comparisons conditional on the archived cap optima. An interrupted exact draw is unresolved. Forcing an answer or discarding an unfinished prefix can change the distribution.

The [tests](test_sample.py) propagate every surviving prefix through 96 bits, check all 35,504 integer cap positions across the 20 games, exhaust small input tapes and force 4,096-bit boundary cases. The study contains no engine runs, entropy source, cache model or timing evidence. The sampling techniques are established. The experiment measures their arithmetic implications for these specific certified lotteries.
