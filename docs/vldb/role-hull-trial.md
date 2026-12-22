# Avoid comparisons on settled parts of a reachability join

Freeze the [native implementation](https://github.com/odysa/triplelight/commit/fc47de29a77552e2ceebdbf68f55993695b2edf2)
against the [independent observer](https://github.com/odysa/triplelight/commit/e68d3911922e3cdfb5a8531ccfef03539c4732a4)
before starting either full panel. Reuse the [Clipped](role-clipped-trial.md)
and [Dense](role-selective-trial.md) inputs and accounting conventions.
The observer used earlier ID arrival frequencies. These are paired
replays on the development graphs. They are not a holdout or a
comparison of elapsed time.

```mermaid
flowchart LR
   subgraph Reference
     I[Tree interval] --> P[Pivot] --> C[Compare ID] --> B[Old child]
   end
   subgraph Projected
     S[Possible live ranks] --> A{Settled}
     A -->|Yes| E[Stop at right cut]
     A -->|No| N[Read reference pivot]
     N --> D{Forced}
     D -->|Yes| F[Old child without ID]
     D -->|No| M[Clamp pivot between extremes]
     M --> Q[Compare one ID]
     Q --> R[Refine possible ranks]
     R --> S
     Q --> F
   end
```

Run `--guard hull` and `--guard dense-hull` for every packet and
semantics, first the reflexive closure with active identities and
then the positive closure. Each guard gets 46 input packets × two
closures × six representations × four schedules, 2,208 assignments.
Use the same fresh-process driver, resource caps and independent
answer checks on each. Record the first nonzero status with its
input, keep all outputs and report every failure. Do not replace a
failure with a successful rerun.

Each relative suffix must give the same next possible live hits as
its reference. It can advance across inactive ranks, including the
rank of an inactive equality. Count actual interior equalities only.
Never infer the last literal from that cut. The old schedule drives
the children even when the compared rank moved. A skipped node
still counts a record read if scheduled. Five extra 64-bit counters
belong to the query diagnostics. There are no new stored cursor
fields or immutable tables. The live mask and its two bounds are
temporary lookup state.

| Forecast on 1,248 ordinary requests | Hull | DenseHull |
| --- | ---: | ---: |
| Reference ID tests | 726,423,728 | 776,867,810 |
| Projected ID tests | 705,027,352 | 755,458,874 |
| Clamps on paid pivots | 9,118,100 | 9,106,200 |
| Already free branches | 4,768,352 | 4,162,984 |
| Newly free branches | 175,912 | 177,076 |
| Live interior equalities | 27,262 | 27,262 |
| Inactive interior equalities | 6,544 | 6,544 |
| Scheduled nodes | 0 | 110,267,658 |
| Logical table bytes read | 0 | 750,453,580 |

The independent forecasts predict 768 cheaper requests and 480 ties
per arm. All 960 supplements should tie at 6,156,084 tests, including
16 unchanged wide fallbacks. Each paid projected pivot also needs two mask extrema, a clamp
and a membership test on equality. These are outside the full-ID count. Check the observed counts by
request against the frozen observer, report setup work separately,
and preserve traversal, meeting and allocation discrepancies. Direct
comparisons alone cannot establish a CPU speedup.
