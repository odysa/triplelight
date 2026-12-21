# Can seven observations recover sixteen OPTIONAL probe ledgers?

For one query, four mandatory-root sources and four OPTIONAL
consumers give sixteen combinations. Suppose each source emits
the same ordered roots with the same multiplicities and each
consumer's scalar work depends only on that stream. Suppose
further that the charged producer work is independent of its
consumer. Can we recover the missing scalar measurements?

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[4 sources] --> B[All 16 pairings]
        C[4 consumers] --> B
        B --> D[16 observed ledgers]
    end
    subgraph After
        E[Ordered consumer at 4 sources] --> F[7 calibration entries]
        G[3 other consumers at scalar source] --> F
        F --> H[Predict 9 pairs of counters]
        H --> I[Commit aggregate digest]
        I --> J[Score against the 9 masked cells]
    end
```

## What can be identified

Write W(s,c) for the vector of seeks and prefix counts under
source s and consumer c. Under these assumptions W(s,c) =
B(s) + C(c), including all source-independent work in C. A
common source change has the same absolute effect on every
consumer. For source s₀ and consumer c₀ the following expression
therefore recovers each missing entry independently in both
coordinates.

```text
W(s,c) = W(s,c₀) + W(s₀,c) − W(s₀,c₀)
```

The [checker](factor_shift.py) uses unbounded integer arithmetic
and rejects a negative prediction. Production controls are
independent, complete executions. This is a reconstruction of
operator counters. A changed schedule, fallback, asynchronous
work sharing or reuse of state between producer and consumer
could break the assumptions. A seek has a unit price here
regardless of the number of decoded records. We make no
prediction of bytes, CPU time, process footprint or latency.

For arbitrary nonnegative additive prices observed only through
complete entries, m sources and n consumers require m+n−1
observations in the worst case. Make a bipartite graph of the
sources and consumers with one edge per measured entry. If
connected, pick one source potential arbitrarily, then traverse
a spanning tree. Subtract each known potential from its edge
to determine the next one. A common shift of the source
potentials and opposite shift of the consumer potentials
preserve every sum. The split between the two terms can remain
ambiguous even when every entry is known.

For necessity, answer every observation with four units, as
when all potentials equal two. A disconnected graph has an
unobserved source-consumer pair in different components.
Increase all source potentials in one component by one and
decrease all consumer potentials there by one. Prices remain
positive integers. Every observation is unchanged and the
cross-component sum changes. This also defeats a deterministic
adaptive procedure on the all-four transcript. The argument
applies to the entry-only model. It does not assert that
every such matrix arises from an RDF graph. Additional
statistics or access to the internal prices could reduce the
number of observations needed.

The [test](test_factor_shift.py) checks all 65,536 observation
patterns for a four-by-four matrix. It reconstructs a fixed
additive matrix for each connected pattern and exhibits two
consistent, distinguishable completions for each disconnected
one. Exactly 4,096 connected patterns use seven observations.

## Frozen masked comparison

Use the [752 attempts](factor_defer_verified.md) at worker
`09689f67fdbb7281f0d06e391067beb90e9215e9`. Anchor at the
scalar source and ordered consumer (`joined`). Read its four
source choices and the scalar-source direct, eager (`follow`)
and delayed (`defer`) consumers. This gives 329 observations
over 47 queries. The [first pass](factor_shift_verified.py)
opens only the seven assigned controls per query and writes a
digest over its predictions before the second pass can score
them. This masks entries within the checker. It is not a blind
trial of previously unknown settings. The independent parent
study reduces all sixteen arms.

Of the 423 masked cells, 141 repeat the three non-scalar eager
settings of [an earlier campaign](factor_compressed_verified.md).
The other 282 use the direct and delayed consumers at the three
non-scalar sources. The older 423-attempt archive supplies no
cost measurements to this checker. Repeated settings use new
executions. Keep earlier answer tiers and independent HDT
verification in the parent study.

Keep all assignments, including incomplete or unconfirmed
executions and changed results or producers. Compare counters
only on complete equal-number observations with the predicted
selection. A correct total with different separate counters is
a distinct failure. Report absolute and maximum errors so
opposite signs cannot cancel in aggregate. Sum predicted and
actual costs only over matched eligible cells. Matching scalar
answers alone cannot prove identical intermediate streams.

## Separate unmeasured scenarios

The [reader study](factor_filter.md) measures only the ordered
consumer for six primary and two supplementary readers. These
282 + 94 attempts run a different binary. The
[counterfactual calculation](factor_shift_counterfactual.py)
adds the three scalar consumer differences from the 752 panel
to each of these 376 observed ordered anchors. It checks the
ordered suffix and answer for observable changes and requires
nonnegative forecasts. Totals use anchors with all three
translations available. This can produce at most 1,128
conditional counter pairs. None of them is a measured result,
an additional answer check or evidence that a different
consumer would admit the same root source. These scenarios
never enter the masked accuracy denominator.

## Reproduction

Use the pinned checkout and fresh output directory from the
[16-arm replay](factor_defer_verified.md). Set `PANEL` to its
private archive and `REPORT` to its aggregate. The commands
read receipts only and never run a database worker.

```sh
B=bench/vldb/wdbench
R=bench/results/vldb-wave75
S="$B/factor_shift_verified.py"
python3 -B -m unittest discover -s "$B" -p test_factor_shift.py
python3 -B "$S" "$CHECKOUT" "$R" "$PANEL" "$OUT/commitment.json"
python3 -B "$S" "$CHECKOUT" "$R" "$PANEL" "$OUT/reconstruction.json" \
  --commitment "$OUT/commitment.json" --baseline "$REPORT"
```

For the unmeasured scenarios use the two separate private
reader captures and their verified aggregates.

```sh
F="$B/factor_shift_counterfactual.py"
python3 -B "$F" "$CHECKOUT" "$R" "$PANEL" "$OUT/commitment.json" \
  "$LOCAL" "$LOCAL_REPORT" "$OUT/conditional-local.json"
python3 -B "$F" "$CHECKOUT" "$R" "$PANEL" "$OUT/commitment.json" \
  "$SPLIT" "$SPLIT_REPORT" "$OUT/conditional-split.json" --split
```

## A negative control on earlier generated graphs

The following [exploratory calculation](factor_shift_synthetic.py)
uses only [published generated summaries](../../results/optional-defer/report.json).
It has a separate denominator from the original-query panels.
For each of the 14 eligible generated cases, use both sizes and
both phases. This gives 14 × 2 × 2 × 9 = 504 reconstructions
per metric. Apply the same three-corner calculation to each
reported lower median. The timings were collected on a shared
host and include ordinary run-to-run variation.

| Metric | Exact | Absolute error above 10% of measured | Negative forecast |
|---|---:|---:|---:|
| Scalar probes | 504 | 0 | 0 |
| Index bytes | 504 | 0 | 0 |
| Index reads | 504 | 0 | 0 |
| Dictionary bytes | 504 | 0 | 0 |
| Process CPU | 1 | 150 | 2 |

The [receipt](../../results/optional-shift/synthetic.json)
retains negative values in the absolute error and threshold
counts. Among positive CPU forecasts, eight differ from the
observed value by more than a factor of two. All observed
CPU medians are positive. This invalidates direct use of the
identity on these CPU medians. The experiment does not
distinguish variation in individual calls, the nonlinear
effect of taking medians and state shared by the two operators.
The exact byte and read matches apply only to these graphs
and these accounting boundaries. No such identity is assumed
for the WDBench readers.

```sh
python3 -B "$B/factor_shift_synthetic.py" bench/results/optional-defer/report.json \
  "$OUT/synthetic.json"
cmp bench/results/optional-shift/synthetic.json "$OUT/synthetic.json"
python3 -B -m unittest discover -s "$B" -p test_factor_shift_synthetic.py
```

## Masked replay on the frozen 752 assignments

A first pass restricted to the seven registered controls per
query produced [329 input records](../../results/optional-shift/commitment.json).
The [scoring pass](../../results/optional-shift/reconstruction.json)
checked the forecast digest before reading the nine targets per
query. The complete capture had already been scored for independent
cardinality, so the mask applies to the predictor's inputs.
This is a reconstruction check on the same graph. It offers
no independent cross-graph prediction test.

| Target cells | Assigned | Exact on both counters | Missing input |
|---|---:|---:|---:|
| Eager with three source settings used earlier | 141 | 132 | 9 |
| Direct and delayed with those settings | 282 | 264 | 18 |
| Total | 423 | 396 | 27 |

For each of nine targets, the 44 fully observed queries had
exact seek counts, exact prefix counts, the same active
producer and the same integer answer. The 396 comparisons sum
to 39,920,400 seeks and 76,220,766 prefix counts. No seek error
cancelled a count error. All 27 missing predictions are for the
three queries with incomplete controls in the native-length
tier. Those gaps include targets where a worker did return an
answer. The forecast refused to infer a missing corner from a
different source. The [matched replay](factor_defer_verified.md)
keeps the 25 actual timeouts in its own denominator.

The 423 masked cells and the 423 earlier worker assignments
share 141 settings. They answer separate questions. These
results only test scalar counters. No inference about runtime,
memory or bytes decoded follows from this table.
