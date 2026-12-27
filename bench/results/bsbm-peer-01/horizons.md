# When do repeated calls repay a slower first call?

In this [BSBM Explore capture](README.md), TripleLight took less time than
Oxigraph 0.5.14 on **every repeat**. That was 100 of 100 paired calls after
the first in each engine order on each interface. Seven queries cost
TripleLight so much on the first call that Oxigraph finished all six
calls faster in both orders on both interfaces.

This post hoc check uses 20 captured SELECTs on a 10,102,032-triple graph.
The [registered comparison](figures/README.md) uses the median of calls
three through six. Here we sum each query’s time **from the first call
through call `k`**. Cells count queries with a lower TripleLight sum, out
of 20. Pair 1 started TripleLight first. Pair 2 started Oxigraph first.
No cumulative times tied.

| Calls per query | Rust 1 | Rust 2 | HTTP 1 | HTTP 2 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 8 | 8 | 6 | 7 |
| 2 | 8 | 8 | 8 | 8 |
| 3 | 8 | 8 | 8 | 9 |
| 4 | 8 | 8 | 11 | 11 |
| 5 | 10 | 9 | 13 | 12 |
| 6 | 11 | 11 | 13 | 12 |

TripleLight first led on a majority at six calls in Rust and four over HTTP.
Its largest six-call losses were on `q006` in Rust (8.789 and 8.898 ms)
and `q008` over HTTP (5.430 and 5.882 ms). The seven persistent losses
were `q002`, `q003`, `q005`, `q006`, `q008`, `q009` and `q016`.
[View both orders and the Rust opening costs](horizons.svg).

## Total time depends on the mix

Sum each engine's query times, then subtract TripleLight from Oxigraph.
Positive differences favor TripleLight. The table uses **query clocks only**.
All entries are milliseconds.

| Queries and calls | Rust 1 | Rust 2 | HTTP 1 | HTTP 2 |
| --- | ---: | ---: | ---: | ---: |
| All 20, first only | 107.689 | 94.477 | 88.101 | 78.125 |
| All 20, six each | 1,190.806 | 1,129.498 | 1,292.972 | 1,193.488 |
| Omit `q010` and `q013`, six each | −5.337 | −10.179 | 49.435 | 21.233 |

With all 20 queries, even if each keeps a different number of calls from
one to six, the first row is a lower bound. Every additional recorded
call increases the difference. This requires both engines to keep the
same calls for each query. It assumes no distribution of session lengths.

Of the 480 single-query omissions, only one flips the lead. At one call each in
Rust pair 2, removing `q010` puts Oxigraph ahead by 6.349 ms. Removing
[both expensive queries identified after inspection](figures/README.md#how-query-choice-affects-totals)
puts Oxigraph ahead at every common length in Rust. HTTP favors Oxigraph
through three calls and TripleLight from five. At four calls the differences
are +1,183 ns in pair 1 and −15.628 ms in pair 2. Rounding to hundredths
of a millisecond would hide the small positive difference. All omissions
retain the original cache history.

## Query clocks, opening and process time

[Owned Rust](owned/README.md#measurement-boundaries) covers parsing through
materialization. [Loopback HTTP](http/README.md#measurement-boundaries) covers
the POST through receipt and close of the JSON response. Compare within
each interface and engine order. Both issued three consecutive calls per
query, then repeated the pass. Only `k = 3` and `k = 6` end complete passes.
In actual schedule order the query-time difference stayed positive from
slot 28, the first `q010`, through slot 120 in all four comparisons.

Adding one [Rust opening](startup/README.md) per workload worker and
destruction of each selected result reverses the first-pass lead. The differences
at three calls per query become −44.128 and −94.145 ms. At four they are
+183.505 and +128.791 ms. In schedule order this partial accounting
favors TripleLight from slot 88 through 120, starting at the fourth `q010`.

TripleLight opened a separate base copy and waited for fresh statistics.
Oxigraph reopened the same compacted image its count worker had used, read-only.
The opening clocks cover different work. Export, process launch, bookkeeping
and exit remain in a residual. We measured process differences of +624.770
and +541.265 ms for the **full 120-call workers**. Shorter selections have
no such measurement. Preparation, copies and count workers precede the
workload. HTTP has no comparable worker clock.

These are sums of recorded serial calls. Two process pairs share one
capture per interface. Count checks and earlier calls can warm caches.
Cache settings differed. Results cannot predict cold starts, other mixes,
concurrency or break-even beyond the observed calls.

## Reproduce

Use Python 3.11+ and the standard library in this directory.

```sh
python3 -IB -W error horizons.py
python3 -IB -W error test_horizons.py
python3 -IB -W error horizon_chart.py
python3 -IB horizons.py --table prefixes
python3 -IB horizons.py --table labels
python3 -IB horizons.py --table order
```

[The verifier](horizons.py) checks the [paired inputs](replay.py) and
[opening observations](startup/replay.py) against the fingerprints in
[the release checks](check.sh). Each query needs four healthy starts and
all 24 answer checks against the saved Jena ARQ 5.4.0 reference. Explore
matched 480/480 calls on each interface. All eight separate Rust count
checks and four HTTP count checks passed.

The [separate HTTP Shapes graph](http/README.md) passed four count checks
and matched 60/72 calls. All 12 Oxigraph Q3 responses differed in numeric
spelling. Paired timing excludes Q3 for both engines. Only Explore contributes
to the sums. Replay checks recorded grades. Independent regrading needs the
omitted answers and references.

[The renderer](horizon_chart.py) checks the figure byte for byte. Add
`--write` to regenerate it. The TSV reports give 24 totals at common lengths,
480 per-query prefixes with single-query omissions and 480 chronological
positions. Durations are integer nanoseconds. `tl_lower_at_k` counts wins
on just the kth call. `tl_lower` counts wins on the cumulative sum. Blank
fields mark unavailable intervals.
