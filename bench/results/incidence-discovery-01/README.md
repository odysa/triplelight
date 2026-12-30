# Which WDBench requests reached the SEG client deadline?

**All 137 SEG HTTP client cutoffs were among 161 requests with a variable predicate or an open nullable subpath.** The distinguishing detail was the implicit variable between two steps of a path. Ignoring such connectors would miss 76 cutoffs, including 44 answers delivered by V5.

This is a retrospective screen of [one full WDBench campaign](../incidence-wd-01/README.md) against 1,253,567,798 triples. The patterns were identified after inspecting the failures. This study measures no optimization and offers no estimate of out-of-sample accuracy.

## Which syntax mattered?

The [classifier](screen.py) assigns the first matching row below. Lost means V5 returned an accepted answer and SEG reached the HTTP client deadline for the same request hash.

| First match | Requests | SEG client cutoffs | V5 delivered | Lost |
|---|---:|---:|---:|---:|
| Wildcard, a variable in predicate position | 38 | 37 | 26 | 25 |
| Open star or postfix question mark | 123 | 100 | 55 | 49 |
| Other star or postfix question mark | 888 | 0 | 605 | 0 |
| Remaining | 1,609 | 0 | 566 | 0 |
| **Total** | **2,658** | **137** | **1,252** | **74** |

A star or postfix question mark permits a zero-length match. The screen calls this subpath *open* when both of its local endpoints are variable positions. A sequence introduces a hidden connector between its operands. Alternatives inherit both endpoints and inverse swaps them. In a sequence from a fixed start to a variable end, a star on the second operand is open because the connector supplies the other variable. Reversing only which endpoint is fixed can change the classification.

[Feature ablation](analysis.json) shows the effect of including connectors. Each row recomputes a set union on the same requests, without changing execution.

| Screen | Candidates | Cutoffs covered | Losses covered |
|---|---:|---:|---:|
| Variable predicate alone | 38 | 37 | 25 |
| Also open subpaths with two explicit variables | 66 | 61 | 30 |
| Also open subpaths involving an implicit connector | 161 | 137 | 74 |
| Any star, postfix question mark or variable predicate | 1,049 | 137 | 74 |

One request satisfies both the wildcard and open-subpath tests. Of the [161 candidates](candidates.tsv), 24 avoided the cutoff. Seven completed and 17 reached a memory limit. Replacing a cutoff with a refusal would still leave the answer undelivered. Of the 137 cutoffs, V5 delivered 74, reached memory limits on 51 and hit byte or row caps on 12.

This syntax scan handles the five hash-pinned files only. It ignores variable equality, join order, propagation of bindings, OPTIONAL scope and whether the expression actually runs. It descends into nested operators but does not infer general semantic nullability. A negated property test alone is outside the wildcard class. A bound connector at execution time could avoid the broad search the syntax suggests.

## Observed costs and alternative explanations

The two HTTP arms ran serially in fixed order, SEG then V5, with one unsliced request per position. SEG client cutoffs stopped the exchange after about 62 seconds, with no native clock. They accounted for **8,494.04 of 13,361.05 summed SEG exchange seconds (63.57%)**. Including startup and time outside exchanges gives the [original 61.55% share of sweep elapsed time](../incidence-wd-01/http_budget.tsv). Engine-reported timeouts are separate. The 74 losses cost 4,588.02 SEG exchange seconds versus 45.45 V5 seconds. These censored observations cannot predict speedups.

The process baseline is the ready sample or the previous request's sample in the same worker. The endpoint is the request sample or the last process sample on abort. These windows can include unrelated work. Quantiles use nearest ranks, with decimal GB below.

| SEG process measure | 137 cutoffs, min / median / max | 2,521 others, min / median / max |
|---|---:|---:|
| `rchar` change | 6.222 / 6.852 / 7.486 | 0 / 0.062 / 3.431 |
| `read_bytes` change | 0.789 / 1.592 / 5.995 | 0 / 0.000188 / 0.990 |
| Last anonymous memory | 6.932 / 7.752 / 9.000 | 0.307 / 1.164 / 5.143 |

The [frame check](analysis.py) uses the `original` column of the [8,604-frame ledger](../incidence-reversible-01/evidence/frames.tsv). It excludes requests with variable predicates or negated properties. Charge the entire 3,086,177,252-byte dictionary, 275,360 directory and footer bytes and one read of each named frame. For `k` distinct named properties the `k` largest frames maximize that charge. SEG `rchar` exceeded it on 92 of 99 applicable cutoffs, including 47 of 49 losses. Charging per textual occurrence instead gives 76 and 34 respectively. Pairing the largest mention counts with the largest frames maximizes the latter charge, since exchanging an inverted pair cannot reduce the sum. This bounds only those models. Cached and repeated reads, pipes and unrelated files can contribute to `rchar`. The counters cannot establish a whole-graph scan or identify which operator allocated memory.

Process history also matters. Of the 137 cutoffs, 103 occurred after at least one request in the worker. Yet 135 occurred on that worker's **first candidate**. Only two candidates had a prior candidate in their process. Byte aborts and client cutoffs retire workers, so these groups are selected by earlier outcomes. File residency was observed at sweep boundaries only. The embedded SEG sweep halted at position 137 with a monitor error and a missing final sample. Only ten HTTP cutoffs had any embedded SEG attempt. No transport comparison follows from that prefix.

## Offline replay

From this directory use Python 3.12 or 3.14 with the standard library and a SHA-256 utility. The default needs only the shipped [campaign receipts](../incidence-wd-01/evidence/index.json), frame ledger and this directory. It verifies the full position and request-hash roster, rechecks status transitions and process boundaries, and rebuilds [candidates.tsv](candidates.tsv), [panel.tsv](panel.tsv) and [analysis.json](analysis.json) byte for byte. It accepts the [anonymous features](features.tsv) as a pinned input.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
```

To **recompute the syntax** from [WDBench revision 6767ee2](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab/Queries), follow the [source preparation instructions](../../vldb/wdbench/README.md) and set `QUERIES` to its local `Queries` directory. The verifier checks all five raw file hashes, preserves body whitespace after the first comma, wraps each SELECT exactly as in the original campaign and checks all 2,658 request hashes before accepting the reconstructed features. No network access, database or worker is needed.

```sh
PYTHON=python3.12 sh verify.sh --queries "$QUERIES"
python3.14 -IBS -Werror verify.py --queries "$QUERIES" --emit panel.tsv | cmp - panel.tsv
```

* `features.tsv` records one row in [roster order](../incidence-wd-01/evidence/eligibility.csv). The five flags mean variable predicate, explicit open, connector open, fixed endpoint at a star or postfix question mark, and negated property. Flags can overlap. `mentions` gives descending textual predicate frequencies without names. A dash means none.
* `candidates.tsv` includes every marked position, the paired statuses, the partial SEG IDs outcome, restart history and two byte deltas. `analysis.json` keeps all five families, overlapping screens, exceptions, process partitions, frame bounds and resource distributions. Its `timeouts` fields count SEG HTTP client cutoffs. The two first-request bits in `v5_seg_first_lost` are ordered V5 then SEG.
* `panel.tsv` selects the two lowest request SHA-256 values in each of 13 nonempty family and first-match cells. The selection command above reads no outcomes. The strata themselves came from this campaign. The 26 cases include ten historical cutoffs and seven losses. They could guide instrumentation of predicate reads, endpoint bindings, active-node enumeration and cancellation progress. They are unsuitable for estimating corpus-wide completion.

Only sanitized evidence is replayed. Historical answer agreement comes from the previous campaign's typed-bag commitments. This kit cannot independently regrade original bindings, infer a causal mechanism or certify a routing rule.
