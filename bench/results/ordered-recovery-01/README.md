# Which units should a small ordered page index?

A request for 32 rows might otherwise sort thousands of witnesses. If two
witnesses reach the same endpoint, the query may still need **both** rows
at different offsets. An engine can share the reachability decision and
keep enough information to reconstruct the order and the multiplicity.

Three development experiments ask different questions about this trade-off.
Read the contrasts within each study. A label such as R denotes a build-local
control. First and repeat denote passes through a process. Neither label
implies cold storage.

| Question | Timed calls | Diagnostic calls | Observation |
|---|---:|---:|---|
| [How should we order a tied prefix?](../ordered-bands-01/README.md) | 14,400 | 240 | Buckets with a comparison sort lost 2.14–3.71% on two crossing requests in embedded Rust. Stable scatter saved 3.76–5.48% over weighted packing on four histogram-eligible requests. |
| [What if every inner occurrence needs a bit?](../ordered-pages-01/README.md) | 3,456 | 432 | Rank selection won every one of 1,056 matched calls predicted to fit. One shape exhausted a 128-bit word and accounted for all 75 slower calls against ordinary pagination. |
| [What if each bit names an endpoint group?](panel/README.md) | 9,216 | 1,088 | Grouping recovered 12 deliberately wide pages, winning all 576 primary pairs. The same path lost 164 of 2,304 pairs over the complete workload, all on narrow pages. |

These are synthetic workloads. They share cases, and the three experiments
are neither independent repetitions nor a head-to-head ranking of the
algorithms. In the third study, two launches of the same optimized code
differed by 18.96% at first-pass HTTP p99. Retain the
[losses](panel/tables/losses.tsv) and the [sensitivity analysis](panel/tables/sensitivity.tsv)
when interpreting smaller changes.

## Replay

From this directory use `PYTHON=python3.12 bash verify.sh` or substitute
`python3.14`. The repository includes the earlier
[guarded generator](../ordered-groups-05/guarded/source/README.md) required
by both page studies. The script checks all three manifests, measured
source revisions, ordered answers, timings and failure records offline.
It does not execute the archived engines. The
[band](../ordered-bands-01/source/README.md),
[page](../ordered-pages-01/source/README.md) and
[recovery](source/README.md) instructions describe the respective source
and execution checks.

The [prior test table](../ordered-pages-01/source/history/rust.tsv) quotes
one empty final field to make both trailing columns visible. Its 797 parsed
rows, including the header, are unchanged. The original TSV digest was
`5819bc2b59fed965a70277140a0dbb42384545e95a642644913a4d8c445a89ee`.
The trials retain the unsuccessful builds and the W3C decimal cast failure.
All selectors in these studies remain experimental.
