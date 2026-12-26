# Double aggregate sensitivity

Replay the 60 double SELECTs from the [frozen input-order challenge](../README.md)
with Python 3.11+ from the repository root. The [diagnostic](diagnose.py)
verifies the parent registration, source graph, queries and response bodies.
It reads the four saved arms and runs no engine.

```bash
p=bench/vldb/value_study/stress/double
python3 -B "$p/diagnose.py"
python3 -B "$p/diagnose.py" --json > double-report.json
python3 -B -m unittest discover -s "$p" -p test_diagnose.py
```

## What the observed answers establish

Every row contains a bound xsd:double SUM. Fifteen also contain AVG.
The first three columns below partition the 60 strict comparisons to the
saved Jena ARQ 5.4.0 arm. The final column compares every projected number
to the exact rational aggregate rounded once to binary64.

| Historical arm | Strict match | Only zero spelling differs | Numeric difference | Rounded exact |
| --- | ---: | ---: | ---: | ---: |
| main | 0 | 4 | 56 | 56 |
| legacyU | 0 | 4 | 56 | 56 |
| U | 0 | 52 | 8 | 8 |
| Jena, self comparison | 60 | 0 | 0 | 0 |

* The model starts with the graph's three exactly representable doubles,
  −10¹⁸, 10¹⁸ and 5. Adding integer zero in the expression probes leaves
  these values unchanged. Only the unfiltered `multi` join duplicates each
  input. Its two witnesses yield six arguments, or three with DISTINCT.
* All 15 AVG values in each arm equal its observed SUM divided by the
  argument count in binary64. Fourteen AVG values in main differ numerically
  from Jena and one differs only in spelling. This split also holds for
  the 15 DISTINCT sums. In U both splits are two and thirteen.
* All four `ordered` probes per arm are consistent with descending input.
  The answers do not reveal a particular traversal. The
  [SPARQL 1.1 algebra](https://www.w3.org/TR/sparql11-query/) in §§18.2.5,
  18.5 and 18.5.1.3–4 defines SUM through conversion of a multiset to a
  sequence, and AVG through SUM and count. The conversion implies no
  particular order. An inner ORDER BY and LIMIT can determine the selected
  rows without specifying the outer aggregate's addition sequence.
* The lexical forms `0` and `0.0e0` denote positive zero under
  [XSD double](https://www.w3.org/TR/xmlschema11-2/#double).
  [RDF term identity](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
  distinguishes them. The numeric comparison uses binary64 values with
  the sign of zero preserved. Every lexical mismatch remains a strict failure.

## Enumerating arithmetic outcomes

For this small input the [ordinary group loop](../../../../../crates/triplelight-exec/src/agg/mod.rs)
adds each value using [num_add](../../../../../crates/triplelight-exec/src/expr/mod.rs)
and computes AVG with `num_div_count`. Double terms use the finite value's
[display spelling](../../../../../crates/triplelight-rdf/src/literal.rs).
The replay models sequential additions from zero. It also enumerates all
binary parenthesizations for every distinct permutation. The first three
numeric columns count left folds. The remaining columns count trees.

| Input bag | Left 0 | Left 5 | Left 10 | Trees 0 | Trees 5 | Trees 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Three arguments | 4 | 2 | 0 | 8 | 4 | 0 |
| Six arguments | 60 | 24 | 6 | 2,688 | 816 | 276 |
| Six with DISTINCT | 60 | 30 | 0 | 120 | 60 | 0 |

Every observed SUM and AVG pair is consistent with some sequential order.
These counts describe possibilities only. For DISTINCT, first occurrence
of each RDF term reduces 90 source permutations to six numeric orders,
15 times each. The frozen graph contains no different spellings of a
single double value. A separate synthetic control adds a second spelling
of 5 and repeats the original. RDF DISTINCT sums to 10 there. Deduplicating
by numeric value would give 5. This control contributes no observed case.

At 10¹⁸, adjacent binary64 values are 128 apart. Adding 5 before cancellation
can therefore lose it. [Compensated summation](https://doi.org/10.1002/zamm.19740540106)
has two outcomes in this replay. Kahan gives the ordinary answer on every
sequence. Neumaier and exact rational accumulation give 5 or 10 as
appropriate on every sequence. The exact average is 5/3 for either bag.
The result establishes order invariance of those two models on this
fixture only.

A replacement returning these rounded exact values would improve main's
agreement with the mathematical target from 56 to 60. It would lose all
four signed numeric matches to Jena and gain none. For U the corresponding
loss would be 52. The report's `exact_signed_gain` and `exact_signed_loss`
count this counterfactual for each arm against the fixed Jena answers.
Keep strict results, signed numeric agreement, and distance from the
mathematical target separate. Choosing a traversal to reproduce the
reference's cancellation would discard that distinction.
