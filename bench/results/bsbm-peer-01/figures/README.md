# First and repeated calls on BSBM Explore

TripleLight and Oxigraph 0.5.14 ran 20 captured SELECTs on a 10,102,032-triple
graph. Pair 1 ran TripleLight first. Pair 2 reversed the order. All 480
Explore calls per interface matched the saved Jena ARQ 5.4.0 answers.

Read each ratio as **Oxigraph time divided by TripleLight time**. Values above
one favor TripleLight. The registered comparison uses the median of calls three
through six per query and start. First calls and six-call sums show how the
result changes with repetition. Every label had to pass all 24 answer checks
across four healthy starts. Ratios require positive times on both sides.
Each figure has its own clock and logarithmic scale.

## Embedded Rust

TripleLight had the lower warm median in all 40 [comparisons](../owned/pairs.csv).
Oxigraph took less time on 24 first calls and 18 six-call sums. It also had
lower peak resident memory in both pairs.

![Rust warm p50 was 0.163 ms for TripleLight and 0.742 ms for Oxigraph. Peak memory reached 153.9–154.1 MiB and 66.4 MiB respectively.](explore-owned.svg)

In pair 1, `q002` had a warm ratio of 3.82. TripleLight spent 11.21 ms on its
first call, more than the 4.49 ms Oxigraph spent on all six calls combined.

The [Rust clock](../owned/README.md#measurement-boundaries) includes parsing
and materializing owned rows. Export and destruction follow outside that clock.
The [process peak](../owned/lifecycle.csv) covers opening the store, queries,
exports and teardown. Separate workers passed eight count checks.

## Loopback HTTP

TripleLight had the lower warm median in all 40 [comparisons](../http/pairs.csv).
Oxigraph took less time on 27 first calls and 15 six-call sums. Its maximum
sampled server memory was lower in both pairs.

![HTTP warm p50 was 0.645 ms for TripleLight and 1.703 ms for Oxigraph. Sampled server memory reached 217.7–225.6 MiB and 66.1–66.7 MiB respectively.](explore-http.svg)

The [HTTP clock](../http/README.md#measurement-boundaries) runs from POST through
receipt and close of the JSON response. All four count checks passed.
[Server samples](../http/lifecycle.csv) after groups of three calls can miss
peaks. Keep them separate from the Rust process peaks.

[Shapes](../http/README.md) used a different graph. Of 72 calls, 60 matched.
All 12 Oxigraph Q3 answers differed in numeric spelling. Q3 stays outside
paired timing for both engines.

## How query choice affects totals

The [Rust](../owned/phases.csv) and [HTTP](../http/phases.csv) percentiles pool
individual calls across both starts per engine. Two labels selected after
inspection, `q010` and `q013`, supplied 16 of 160 warm calls per engine.
They accounted for 92.54% of Oxigraph’s warm time and 64.76% of TripleLight’s
in [Rust](../owned/attempts.csv). Over [HTTP](../http/attempts.csv) the shares
were 86.65% and 33.27%. Both labels remain in the results.

Count checks and earlier requests can warm caches before first calls. Cache
settings differed between engines. Two pairs on one serial capture cannot
establish cold-cache latency or a full BSBM score.

## Reproduce the charts

Run from this directory with Python 3.11 or later.

```sh
python3 -IB ../replay.py owned
python3 -IB ../replay.py http
python3 -IB explore.py Owned ../owned explore-owned.svg
python3 -IB explore.py HTTP ../http explore-http.svg
```

Add `--write` to a renderer command to regenerate its SVG. To check the shares,
filter each attempts file to `suite=Explore` and ordinals 2–5. Within each
engine, divide summed `elapsed_ns` for the two labels by the total across all
labels. Replay trusts the recorded grades. Regrading requires the original
responses and references.
