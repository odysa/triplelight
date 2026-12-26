# Preserving aggregate disagreements

V10 agrees with the historical main binary on all 120 fixed aggregate
queries and with Apache Jena on only 40. Five additional paired-layout
disagreements remain on filtered or wrapped stars. The separate
[eight-workload experiment](../value-ids-local-01/README.md) cannot
establish a safe default.

## Independent replay

From the repository root, use Python 3.11 or newer. The replay checks
compressed inputs, reconstructs the graded records and compares their
canonical bytes with [outcomes.json](outcomes.json).

```sh
s=bench/vldb/value_study/stress
r=bench/results/value-folds-local-01
for suite in . double wide optional seeds; do
  (cd "$s/$suite" && python3 -B -W error -m unittest discover -s .) || exit 1
done
python3 -B "$s/retained.py" "$r" --sha256 ba6401f31e3952f3569f88f39157e51347ebe160ef1728cb8fa79fcf4b13039e
```

* [Fixed folds](../../vldb/value_study/stress/README.md) preserve the
  original generator and Jena reference. The archive adds 14 observations
  of the same 120-query design, one legacy and one source reader for
  V3, V5, V6, V8, V9, V9a and V10. Each agrees with main on 120 and differs
  from Jena on 80. These differences include choices of floating-point
  order and the treatment of integral overflow. A baseline match alone
  earns no independent correctness credit.
* [Optional joins](../../vldb/value_study/stress/optional/README.md)
  have 20 explicit controls in each V10 layout. Both matched all 20.
* The separate [seed scorecard](../../vldb/value_study/stress/seeds/release-v10.md)
  preserves 810 replies on 90 cases, including the older regressions.
  V10 agrees on the 76 explicit checks and 12 historical comparisons.
  Two unordered LIMIT cases are inconclusive.
* The wider differential probe retains its graph, query texts, responses
  and errors in [observations.json.gz](observations.json.gz). It compares
  projected variables and complete RDF bindings as multisets. The four
  observed arms are historical main (A), an earlier source control (V3),
  and V10 on legacy and source layouts. The labels in this probe are
  historical. They lack separate binary attestations. Exact raw inputs
  bind the replay to the observed answers, without proving their origin.

## All wider probes

| Suite | Scheduled per arm | Unsupported per arm | Source differs from legacy |
| --- | ---: | ---: | ---: |
| matrix | 309 | 0 | 0 |
| mixed | 128 | 0 | 0 |
| more | 43 | 0 | 2 |
| smoke | 12 | 2 | 0 |
| fanout | 32 | 0 | 0 |
| rectangle | 60 | 0 | 0 |
| seeded | 76 | 0 | 0 |
| replicas | 126 | 0 | 0 |
| degrees | 60 | 0 | 5 |
| Total | 846 | 2 | 7 |

The two unsupported queries call an unknown function. Equal errors do
not earn matches. The two `more` cases each feed an unordered slice to
a sum. They may choose different rows. We exclude them from correctness
conclusions. The five `degrees` cases involve the correlated double fold,
both mismatched filters and both unions with an empty alternative. They
have equal solution bags before folding and different aggregate answers.
The results expose encounter order even where witness counts agree.

There is a distinct difference against A on `mixed/count/lhs`. Both V10
layouts pick the integer spelling `01` for MIN and A picks `1`. They
represent the same number. Their RDF terms differ. We retain this as a
strict control difference. No reader should infer a source-layout effect
from that pair.

These challenges reuse patterns and intentionally expose order. They
do not estimate frequency on application workloads. Offline verification
checks recorded answers and classifications. It does not run a stored
program, reimport a graph or replace a fresh engine comparison.
