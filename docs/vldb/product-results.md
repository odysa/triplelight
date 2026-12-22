# Two COUNT product trials and a separate OPTIONAL retry

## Before and after

```mermaid
flowchart LR
  subgraph Before
    U[Independent triple patterns] --> B[Ordinary count]
    G[Guarded components] --> D[Direct scalar fold]
  end
  subgraph After
    U --> W[Checked product of posting counts]
    G --> S[Checked product of component counts]
    W --> L[Typed integer and final bit width]
    S --> L
    L --> V[Reconcile clean captures against available references]
    O[Original OPTIONAL attempts] --> R[Separate longer-budget repeats]
  end
```

## Capture boundary

First use the [terminal-product registration](terminal-product.md)
and the [generated controls](product-controls.md). Next run the
[three blank-node checks and timeout groups](../../bench/vldb/wdbench/factor_rematch.md).
Only then run the [guarded component trial](guarded-product.md).
Each stage authenticates the preceding private responses. Keep
all three original protocols and the same source revisions.

Use the offline four-order `derived-55-v1` graph. The versions,
binary hashes and stage-specific archive commitments are in the
[terminal](../../bench/results/wd-terminal-products/report.json),
[retry](../../bench/results/optional-rematch/report.json) and
[guarded](../../bench/results/wd-guarded-products/report.json)
receipts. Both product trials use fresh embedded ID workers,
128 MiB of query reservations, 64 MiB of cache and three seconds
per query. The host file cache is shared. This is a local check of
semantics and resource admissions. Timing comparisons require
a separate experiment.

Keep three claims distinct. A typed global count is one solution
and does not deliver the original SELECT bag. An archived native
posting total checks arithmetic on that store. An independent
scalar match needs a separate reference for the same source and
semantics. A lower bound alone only tests compatibility.

## Findings

All 717 scheduled attempts reached a worker. The two product
trials cover disjoint sets of 227 and 106 original bodies.
The first uses one posting per independent triple. The second
allows a posting witness shared by several constraints within
each component.

| Panel and arm | Attempts | Typed integers | Storage errors | Confirmed route | Peak query bytes | Maximum sampled RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Independent, ordinary | 227 | 226 | 1 | 226 | 0 | 1,150,304,256 |
| Independent, wide | 227 | 227 | 0 | 227 | 8 | 1,177,157,632 |
| Shared roots, direct | 106 | 104 | 2 | 104 | 128 | 1,148,272,640 |
| Shared roots, guarded | 106 | 106 | 0 | 106 | 136 | 1,113,276,416 |

Here an ordinary route means a complete response with the
experimental marker absent. Each wide, direct or guarded
activation requires its own plan marker. Each storage error
lacked such a marker. The three changes from error to a typed
integer occur among historical joint memory refusals. The 57
other bodies give equal scalar answers in both arms. Keep
the errors separate from verified overflow traces.

The wide arm made 469 prefix counts and agreed with all 227
archived products. Fourteen of those had exact independent
references at the opening of this comparison. All fourteen
matched both arms. The other 213 have no independent exact
test in this first pass. In the guarded panel, 11 had exact
independent references and all matched both arms. Of the
106 guarded answers, the archived posting proof certified one
exact value and supplied compatible lower bounds for 105.
There was no reference disagreement.

The two component traversals matched in every one of their 104
joint completions, including per-query prefix seeks, counts,
descriptor bytes and visited components. The guarded arm
increased the median and maximum paired reservation by eight
bytes. Across all 106 guarded requests it made 21,051,869 prefix
counts and 17,599,938 seeks. The two direct failures lack
complete traversal records, so comparing the totals over all
attempts would change the denominator.

No arm logged a budget refusal or spill. The ordinary and direct
arms logged 678 and 312 materialized rows respectively. That
averages three logged rows per completed scalar. Both
experimental arms logged zero. They still delivered one literal
per request in the final ID result. The query ledger measures
individual reserved buffers. RSS samples include the rest of the
worker and graph state, and sampling can miss short peaks.
The wide arm has the larger maximum RSS in the independent
trial. These samples offer no evidence of a uniform process
memory reduction.

## Separate retry results

Three earlier window skips now yield three complete typed
SELECT bags. Each matches its independent HDT projection after
blank-node normalization. Both the isolated-label comparison
and the exhaustive permutation check agree. This leaves the
original three skips recorded in their initial trial.

The 48 COUNT retries used the same three bodies across 16
controls with a ten-second query limit. All 48 matched their
independent HDT lengths. All 23 earlier completions reproduced
their integer and all 25 previous timeouts completed this time.
The [original score](../../bench/vldb/wdbench/factor_defer_verified.md)
still includes its 25 timeouts. The new cap and acquisition
preclude pooling the two runs into one timed comparison.

## Verification

Recreate the private captures in the order above with the
linked recipes. Run each scoring command twice with distinct
`PYTHONHASHSEED` settings. The two reports were byte-identical
within each of the three archives. The public tests also check
that each group partitions its panel, that the earlier archive
hashes are carried into the later reports and that each
receipt agrees with its frozen schedule.

```sh
python3 -B -m unittest docs.vldb.test_product_controls docs.vldb.test_product_results
```
