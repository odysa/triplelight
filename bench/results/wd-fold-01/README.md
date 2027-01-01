# Terminal aggregation on signed decimal POS runs

The count experiment used only the lengths of two ordered intervals.
Here SUM and AVG multiply each exact value by its subject count. MIN
and MAX inspect the boundary runs and recover the winning RDF term in
ordinary scan order. A checked absolute sum bounds every intermediate
prefix even if the index reorders rows. See the [argument and scope](method.md).

## Measurements

Local Apple M1 Max, release build, rustc 1.100.0. The same [six Wikidata
projections](../wd-values-01/README.md) provide 600,000 rows. Per predicate
we use an unfiltered aggregate and the half-open interval in that report.
These 48 generated queries are not the original WDBench suite.

Warm latency in microseconds. Each cell gives the median of 12 query
medians over four timed executions each. A and B reverse process order.
Arena uses ordinary memory and ordinary evaluation. Inline changes the
layout alone. Split enables both the layout and numeric aggregate path.

| Operation | Arena A | Inline A | Split A | Arena B | Inline B | Split B |
|---|---:|---:|---:|---:|---:|---:|
| SUM | 18608.88 | 26562.49 | 967.71 | 18663.53 | 26692.72 | 964.72 |
| AVG | 19116.72 | 26417.48 | 988.12 | 18637.34 | 26532.53 | 987.22 |
| MIN | 22498.60 | 28414.38 | 6.77 | 22622.80 | 28374.99 | 6.22 |
| MAX | 21955.17 | 28683.97 | 6.40 | 21901.19 | 28708.99 | 5.77 |

The timer covers parsing through decoded answers, excluding result JSON
serialization. Each process builds one snapshot, then runs all queries in
fixed order. Peak RSS including construction was 235.89 / 198.83 / 191.47
MiB for arena / inline / split in A and 238.56 / 198.67 / 181.67 MiB in B.
The workload is small, cached, single-client and intentionally eligible.
The extrema shortcut applies to ordered tags, while residual runs must
still be evaluated. No inference about general latency tails or cold
storage is justified.

## Regressions and verification

Changing the layout alone slowed all four aggregate medians in both
passes. The original conservative executor also declined five minima
with multiple lexical spellings at the lower bound. Those five queries
were slower than arena. Selecting the earliest subject in each tied run
recovered the exact winning spelling without replaying the full scan.
Both final runs used the interval path in 48 of 48 cases. No final
split query median exceeded the corresponding arena median.

All 1,152 timed answers in the two final runs passed independent arithmetic
and witness checks. Across all seven process groups, including development
runs, the archive checks 4,032 answers. The evidence does not establish
full SPARQL conformance, persistent index savings, HTTP performance or a
competitor ranking. Keep the experiment opt-in.

[Replay instructions](replay.md) · [Raw evidence](raw.zip)
