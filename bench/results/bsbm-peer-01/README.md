# TripleLight and Oxigraph on BSBM Explore

The [paired charts](figures/README.md) follow 20 captured SELECTs from the
first call to the sixth. TripleLight and Oxigraph 0.5.14 ran two process pairs
per interface, reversing engine order in the second pair. All 480 Explore calls
per interface matched the saved Jena ARQ 5.4.0 results.

The primary comparison divides Oxigraph’s warm median by TripleLight’s for
each query and pair. Warm uses calls three through six. A ratio above one
favors TripleLight. First calls follow graph checks and can use a warm cache.
Two labels accounted for [most of Oxigraph’s warm time](figures/README.md#how-query-choice-affects-totals)
on both interfaces.

The [post hoc check](horizons.md) includes the first call. TripleLight took
less time on every repeat. Oxigraph had lower six-call totals on nine of
20 queries in each Rust pair and on seven and eight in the two HTTP pairs.

![TripleLight first wins a majority of the 20 cumulative query times at six calls in Rust and four over HTTP in both orders. Including Rust opening and destruction, it leads on total time from four calls.](horizons.svg)

## Query time and process time

With [owned Rust results](owned/README.md), TripleLight had lower warm medians
in all 40 comparisons. Oxigraph took less time on 24 first calls and 18 six-call
sums. Its workload process also had lower peak resident memory in each pair.

Each workload process ran 120 calls. Dividing Oxigraph’s time by TripleLight’s
gives **6.079 and 5.760** for the sums of query times in pairs 1 and 2.
For the [whole worker intervals](startup/reconciled.csv), those ratios shrink
to **1.728 and 1.615**. The query clock stops after owned row materialization.
The process clock also includes opening, exports, result destruction and exit.

TripleLight spent 603 and 622 ms opening a separate copy of its base and
waiting for fresh optimizer statistics. That took about 70% of each workload
process. Oxigraph spent 21 and 19 ms opening the compacted image read-only.
In each start, its count worker had already used that image.

The [opening study](startup/README.md) covers the same eight Rust processes,
four for count checks and four for the workload. The opening operations
differ. Preparing and copying the store precede the process clock.

A [separate six-block comparison](../bsbm-peer-02/README.md) measures
reopening with persisted statistics and reruns Explore without the two
most influential labels. Keep the two studies separate.

## HTTP responses

Over [loopback HTTP](http/README.md), TripleLight had lower warm medians in
all 40 comparisons. Oxigraph took less time on 27 first calls and 15 six-call
sums. Here the clock includes receipt and close of the JSON response.
Oxigraph had lower sampled server memory in both pairs. Samples after groups
of three calls can miss peaks.

The HTTP release also retains 72 calls on a separate Shapes graph. Sixty
matched. The 12 Oxigraph Q3 answers differed in numeric spelling. They stay
in the elapsed totals, and Q3 has no paired timing.

## Reproduce the comparison

From this directory, use Python 3.11 or later. The final command checks all
eight Rust process intervals against the paired release.

```sh
python3 -IB replay.py owned
python3 -IB replay.py http
python3 -IB figures/explore.py Owned owned figures/explore-owned.svg
python3 -IB figures/explore.py HTTP http figures/explore-http.svg
python3 -IB horizons.py
python3 -IB test_horizons.py
python3 -IB horizon_chart.py
python3 -IB startup/replay.py --paired owned
```

Replay checks the assignments, grades as recorded and arithmetic. Independent
regrading needs the omitted responses and references. These serial runs cover
one capture. Cache settings differed between engines. A full BSBM score and
concurrent throughput remain unmeasured.

## Other engine comparisons

The [embedded controls](../embedded-controls-01/README.md) include PyOxigraph
and DuckDB. The [six HTTP configurations](../system-peers-01/README.md) include
Fuseki, QLever and Virtuoso. The [larger-graph study](../../../docs/competitors.md#paired-runs-on-larger-graphs)
uses six blocks and its own answer checks. The [WDBench Oxigraph import](../wd-linux-oxigraph-01/README.md)
failed the graph check before any query timings.
