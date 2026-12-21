# Interleaving exact OPTIONAL counts

`TL_OPTIONAL_MASS=race` is an opt-in schedule on the
[existing optional star domain](optional_mass.md). The direct and
exception routes can each finish the count independently. A race
requires no prediction of how many roots have nonunit degree.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Compare posting totals] --> B[Run selected route to completion]
    end
    subgraph After
        C[Share mandatory totals and smallest source] --> D[Direct accumulator]
        C --> E[Exception accumulator]
        D --> F[Advance smaller probe tally by one root]
        E --> F
        F -->|unfinished| F
        F -->|first complete| G[Return complete answer and discard other sum]
    end
```

Forced and competing routes use the same resumable state machine.
The mandatory phase visits the same smallest source. Direct includes
the OPTIONAL multiplier immediately. The exception route accumulates
the mandatory sum first, skipping that scan when a single posting
already supplies the sum. It then enumerates repeated optional keys
in the order used by the forced evaluator. At most two backend
cursors are live per component. The two totals and the cursor
positions are constant-size state. Both routes share one charged
descriptor vector. A cursor may have its own storage-layer caches.

With no optional arm the race control runs the direct schedule once.
An empty anchor ends the star at the common prefix. Each completed
route computes the same value by the independent-witness argument.
An interruption or storage failure aborts the query, even during
speculation. A losing sum is never checked as the final answer.
The same checked count arithmetic allows a later zero product
to annul an oversized intermediate.

## Bound in logical probes

A probe is one invocation of snapshot or cursor count or seek by
the operator. This includes terminal seeks and cache hits. It excludes
loop control, cursor creation, dictionary lookup, actions within a
backend method and downstream aggregation. For width m, one advance
takes at most one seek, one source degree count and one count per other
spoke. Its charge is at most m + 1. Transitions that skip a missing
or unary source need no extra probe.

Let D and E be the costs of complete forced direct and forced
exception runs on the same immutable snapshot. Charge their common
mandatory prefix once. Thereafter advance the route with fewer
accumulated probes, with ties going to exceptions. A route always
executes a prefix of its forced sequence. Both sequences terminate
because their cursors advance monotonically over finite postings.

The chosen cost just before any advance, including its common
prefix, is at most min(D,E). The cheaper route cannot have exceeded
its own complete cost. So each prefix is always bounded by
min(D,E) + m + 1. The cheaper route itself is bounded by min(D,E).
The two prefixes together, with their common setup paid once, cost
at most

```text
2 min(D,E) + m + 1.
```

One can subtract the h probes of common setup from the displayed
bound. If min(D,E) exceeds h and every unfinished route still has
at least one paid probe left, integral costs save one further probe.
Indeed the least charged unfinished prefix then costs at most
min(D,E) - 1 at the start of any advance. A route that has just
visited the largest representable key can instead have a final
zero-cost transition. The displayed bound also covers that case
and immediate completion at setup.

For an independent product, both forced runs visit the same
components up to any annihilating zero. The summed bound is at most
twice the smaller whole-query forced total plus the sum of m + 1
over raced components. This uses the fact that a sum of pairwise
minima cannot exceed either complete sum. The guarantee concerns
successful runs in the stated probe model. It implies no bound on
CPU time, index bytes or physical device traffic.

Traces include all speculative seeks, counts, repetitions and
corrections. `races` counts raced components, `exceptions` counts
components that finished by corrections and `abandoned` counts
probes unique to discarded prefixes. Subtracting abandoned probes
leaves the complete work of the winning routes with setup.

## Diagnostic plan fixed before execution

Use both scales of the deterministic 12-case generator. Scale 1,024
retains the exact prior 10,336 triples and original forced counters
as a regression check. Scale 16,384 has 163,936 triples and SHA-256
`be27d95f7048b49ef3823989fc0c0bb848593d735a5768e7e82eec346f61ae32`.
Each graph has a single concentrated spike, wide dense and disjoint
postings, sparse and inverse postings, duplicated leaf domains, a
failed earlier owner, two mandatory arms and two independent products.
Compare direct, exceptions, auto and race under the same build. Use
the verified common four-order loader and 64 MiB application cache.
The query budget is 128 MiB with a three-second interrupt and a
five-second supervisor limit. Run one low-priority process at a
time with one Rayon thread. No public graph or hosted VM is involved.

At each scale rotate four mode orders over four repetitions, shifted
by the case index. Pair traced and plain runs per mode and alternate
which starts first for each repetition. Each of the 768 fresh workers
answers a transport check followed by an initial and a repeated
request. Retain all 1,536 assignments, including any failures,
and verify each scalar result against the typed construction count.
A fresh process resets its application cache. The OS page cache is
uncontrolled. The existing application-level disk tracing counts
bytes returned by positional reads, including reads that hit the OS
cache. Split index and dictionary bytes and record reads separately.

The supervising process samples the child immediately around the
exchange. The Darwin [XNU task counters](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/bsd_kern.c#L1186-L1242)
supply user plus system CPU, page-ins and OS-attributed disk read bytes.
Use [Mach time-base conversion](https://developer.apple.com/library/archive/qa/qa1398/_index.html)
for CPU. The child CPU interval includes receiving input, parsing,
execution, serialization and reply handling. Worker elapsed time
covers parsing and execution through raw ID production. The empty
transport observation provides a separate overhead reference. All
workers run on a shared host. Record plain and traced durations to
show the cost and variability of enabling traces.

For each route and case keep the lower median of the four observations
separately for initial and repeated requests. Compare the logical
probe bound against forced traces and contrast the corresponding
CPU and byte ratios to the smaller forced value of each metric.
Use plain times, traced index bytes and both sets of OS observations.
Report zero-denominator cases separately. No comparison filters out
a scheduled failure. The observational contrasts do not establish
a production speedup.

For each metric, check whether the forced arm with fewer probes
also costs less. Separate ties in work first, then ties in the metric.
For positive forced minima, count observations where the measured
race ratio exceeds the logical bound divided by the cheaper forced
probe count. That comparison only tests how well probe units transfer
to each metric. Compare traced to plain lower medians for every case
and mode, and report the lower median and maximum of those ratios.
