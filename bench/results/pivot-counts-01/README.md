# How much of a two-edge join should a database precompute?

On a mapped Wikidata graph of **1,253,567,798 triples**, precomputing every degree product took the longest to build and gave the smallest file and fastest read batches. Deferring products for wide pivots shortened every build. Both cutoffs slowed every cold and reopened batch in six matched blocks. A separate experiment asked how often a much smaller summary could settle a row limit without knowing the exact count.

These are detached statistics over an existing immutable snapshot. The production planner and defaults are unchanged.

## Exact counts

![Median build, cold batch, reopened batch and file size for three Gram treatments](tradeoff.svg)

| Treatment | Build (s) | Cold batch (s) | Reopen batch (s) | File (MiB) |
|---|---:|---:|---:|---:|
| E0 | 178.109 | 2.382 | 1.391 | 12.04 |
| H16 | 145.003 | 6.718 | 5.735 | 125.54 |
| T64 | 159.308 | 2.564 | 1.557 | 17.56 |

Each time is the median of six process traces. Build order used all six permutations once. Read services followed in reverse order. Each batch counts 308 distinct fragments. Cold starts had zero observed resident pages in the guarded files. Reopening used a fresh process after the cold pass, with the entire sidecar resident. Both batches include snapshot access, loading, validation and output. The [per-block table](gram/RESULTS.md#all-primary-totals-in-seconds) retains all 18 builds and 36 reads.

Relative to E0, H16 saved a median **32.983 s** per paired build and added **4.338 s** per cold batch and **4.343 s** per reopened batch. T64 saved **18.639 s** and added **0.175 s** and **0.170 s** respectively. The medians of paired differences can differ from differences of medians. H16 decoded [276,555,600 postings per batch](gram/RESULTS.md#observed-work-in-each-308-fragment-batch). E0 decoded none. Only one reopen followed each cold pass. The [reuse calculation](gram/RESULTS.md#exploratory-reuse-calculation) extrapolates those durations.

## Why the counts agree

Consider `?a <p> ?x . ?x <q> ?b` in the default graph. A directional feature specifies the predicate and whether an edge enters or leaves the pivot `?x`. Fix a value x with degrees dᵢ(x) and dⱼ(x). Each first leaf choice admits all second leaf choices. Summing over disjoint pivot bindings gives the Gram entry

$$G_{ij}=\sum_x d_i(x)d_j(x).$$

This is **bag cardinality** on a set of triples. Distinct variables may bind the same term. Even the same edge may satisfy both arms when the features coincide, giving dᵢ(x)². For two outgoing edges of one predicate, a pivot with three neighbors contributes nine bindings for two independent leaf variables. Reusing a single leaf variable would give three. Bound leaves, DISTINCT, filters and surrounding joins can also change the result.

The builder counts predicate prefixes in PSO order, then groups SPO and OSP together by pivot. It found 8,604 predicates and 364,795,285 pivots. Width counts nonzero directional features, with a maximum of 716. Every treatment stores the diagonal. E0 sums all off-diagonal products during construction. H16 and T64 defer those products at pivots wider than 16 and 64 respectively. A read adds the precomputed entry to the dot product of two compressed columns over the deferred pivots. Each pivot contributes exactly once.

## What the earlier interval screen could decide

The [six-flag moment summary](moments/RESULTS.md#post-build-cost) occupied 1,299,113 bytes. It retained per-feature support, total, maximum and sum of squares within groups of pivots. [Degree bounds](moments/FIELDS.md#interval-semantics) placed each fragment at or below 100,000 rows, above it, or left the decision open. This single measured build and screen used a different cache protocol from the exact-count study. Their durations are not paired controls.

| Population | Certified within | Certified above | Open | Of these open, later within / above |
|---|---:|---:|---:|---:|
| 308 fragments | 51 | 53 | 204 | 51 / 153 |
| 32 whole queries | 3 | 10 | 19 | 4 / 15 |

The earlier screen settled 104 fragment decisions and 13 whole-query decisions. The later independent HDT count reference covered the same panel, including the six whole cases previously checked only against a threshold. All 36 exact batches matched it. The 30 point intervals already belong to the two certified columns. Both whole-query points fell among the six threshold-only controls. Counts alone cannot verify the individual RDF bindings.

[Projecting onto just two of six flags](moments/RESULTS.md#exploratory-flag-selection) preserved all 104 decisions but widened 233 intervals. The projected file accounting is 1,045,625 bytes. This retrospective choice used the same panel for selection and evaluation. Only the six-flag file was built on this graph.

## Scope and overlap

The [WDBench census](moments/RESULTS.md#wdbench-scope) found 769 eligible occurrences in 356 of 2,658 requests. Deduplication produced the 308-fragment panel. **Only 32 were entire queries** and these form a subset of the 308. A fragment inside a larger query does not determine the outer answer size. Each fragment receives equal weight, regardless of frequency.

**How many occurrences were settled?** The records give bounds. The 41 repeated-feature occurrences collapse to 26 distinct pairs. Each is exact by the diagonal, so they account for 15 additional settled occurrences beyond the 104 distinct decisions. Each of the 204 unresolved pairs occurs at least once. Thus between **119 and 565 of 769** occurrences were settled. The aggregates do not determine the frequency-weighted rate.

The studies share a degree scan and a graph. Agreement between their summaries cannot rule out a shared scan error. The [moment fold](fold/README.md) recorded 17,208 diagonal targets before the Gram study. Its [moment-only record](fold/moment-only.json) contains no Gram run. The later [accuracy checks](gram/RESULTS.md#count-accuracy-and-the-earlier-interval-screen) compare those targets with actual diagonals. The weighted checks can detect disagreement but cannot establish equality of every entry.

The first moment supervisor stopped over a missing I/O counter before starting a child. The retry retained the failed attempt and made that counter optional. Every exact build came within 1% of the 12 GiB cgroup limit. File bytes, the 1,600 MiB logical core budget, child RSS and cgroup peak measure different costs. The cgroup includes charged file cache. None of these trials measures RDF ingestion, HTTP or embedded SPARQL latency, or the effect of a planner using these counts.

## Offline verification

From this directory, run the standard-library checks with Python 3.12 or 3.14. The optional second command checks the selected source bytes against a full local clone containing the historical baseline.

```sh
sh verify.sh
PYTHON=python3.12 sh verify.sh --history "$CLONE"
```

The top-level check binds all four component inventories, reconciles their graph counts, panel, build schedule and earlier measurements, and regenerates the chart. The nested checks regenerate both reports, reconstruct the example source and exercise synthetic fixtures and rejection paths. Neither command builds Rust or reruns the measurements. The public records omit graph files, per-query answers and machine identities. Rechecking those inputs requires separately retained material.

## Evidence index

| Evidence | Tables and records |
|---|---|
| [Moment protocol and failed launch](moments/README.md) | [Post-build cost](moments/RESULTS.md#post-build-cost) · [Workload scope](moments/RESULTS.md#wdbench-scope) · [Mask prefixes](moments/RESULTS.md#mask-prefixes) · [Flag selection](moments/RESULTS.md#exploratory-flag-selection) · [Bound composition](moments/RESULTS.md#exploratory-bound-composition) · [Synthetic controls](moments/RESULTS.md#synthetic-control) |
| [Exact protocol](gram/README.md) | [Elapsed times](gram/RESULTS.md#elapsed-time) · [Blocks](gram/RESULTS.md#all-primary-totals-in-seconds) · [Paired ratios](gram/RESULTS.md#paired-elapsed-time-divided-by-e0) · [Stage intervals](gram/RESULTS.md#median-trace-intervals-in-seconds) · [Load and batch ratios](gram/RESULTS.md#load-and-batch-time-divided-by-e0) |
| Exact work and bytes | [Build work](gram/RESULTS.md#work-per-build) · [Core](gram/RESULTS.md#core-accounting-in-bytes) · [File](gram/RESULTS.md#published-file-size) · [Posting work](gram/RESULTS.md#observed-work-in-each-308-fragment-batch) |
| Exact resources and outcomes | [CPU, RSS and blocks](gram/RESULTS.md#cpu-child-memory-and-block-counters) · [Cgroup](gram/RESULTS.md#memory-pressure-under-a-12-gib-ceiling) · [Temporary space](gram/RESULTS.md#temporary-and-published-space-in-bytes) · [Completion](gram/RESULTS.md#completion-by-arm) · [Accuracy](gram/RESULTS.md#count-accuracy-and-the-earlier-interval-screen) · [Reuse](gram/RESULTS.md#exploratory-reuse-calculation) |
| Public data | [Moment aggregates](moments/aggregates.json) and [fields](moments/FIELDS.md) · [Gram aggregates](gram/aggregates.json) and [fields](gram/FIELDS.md) |
| Source and cross-checks | [Recovery and synthetic runs](source/README.md) · [Source lineage](source/lineage.json) · [Fold verifier and limitations](fold/README.md) · [Diagonal targets](fold/moment-only.json) |
