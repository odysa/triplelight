# Fixed-sequence competitor results

The [registration](../../study/fixtures/answer-points.md) at
`52131813d57c66b57ce628d7c9660f058298f9b4` pinned source
`eff108050dee61b9f01f6d9eb7a1e94c89a67f1e`. All 120 worker calls in
the [ledger](answers.jsonl) passed the independent replay, capacity
and charge checks. Each of the 24 builds had four service intervals.
The [summary](answers.txt) retains both favorable and unfavorable
cases. Inputs were deliberate, synthetic controls only. No prior
transfer set was reused.

* The answer compiler strictly beat the sparse reversal on all 23
  nonempty traces, including full planning and application. The empty
  trace tied. It never needed greater peak vector capacity. This is
  consistent with the [specific dominance proof](window-points.md).
* Cache exactly matched the predicted cost in all cases. It beat
  the answer compiler on 16 traces. Answers won seven, including the
  singleton identity special case, and the empty input tied.
* On the two opposite orders of the 8,212-record duplicate-heavy
  sequence, Cache cost 1,115,072 bytes each, compared with 1,012,381
  for Window and 805,984 for Answers. On the 65,537-row control,
  three requests repeated 1,000 times cost 12,912 with Cache,
  14,784 with Answers and 144,588 with Window.

All prices are nominal bytes besides common input, replay record,
opening and verification charges. The comparison does not establish a
preference between immutable controls on other workloads. It rules
out promoting the measured reversal policy for fully known request
sequences. The opportunity for an orientation map is where subsequent
lookups remain unknown and a fixed answer vector would be insufficient.

```sh
python3 -B study/fixtures/answer_points.py results/staircase/answers.jsonl
```
