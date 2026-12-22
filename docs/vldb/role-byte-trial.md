# Charge a packed live-rank filter on shared reachability joins

Freeze the [worker](https://github.com/odysa/triplelight/commit/e4a0d207dcece359cc35d0c470cc199dd8cb9b72)
and the [independent observer, proof and precedents](https://github.com/odysa/triplelight/blob/0e5570e26cb0161a1f827dbbd270be5875949206/docs/vldb/role-byte-guard.md)
before requesting any outcome. The observer saw the original ID
streams. This is a work-count replication on development graphs.

```mermaid
flowchart LR
  subgraph Before
    A[Live suffix] --> B[Hull search]
  end
  subgraph After
    C[Original IDs] --> D[Monotone byte codes]
    D --> E[Intersect bucket with live suffix]
    E -->|empty| F[Advance without ID]
    E -->|one| G[Compare original ID]
    E -->|many| H[Hull on original suffix]
    L[Over 16 present] --> H
  end
```

A bucket match alone cannot register a certificate. The first live
rank strictly after the arriving ID must be preserved even if an
inactive gap admits several equivalent cuts. Nonleaders still
advance the literal clock. At each list end reset the cut and
retain issued ranks. Keep the identity term on original RDF IDs.

## Decision and accounting

* Use one 32-byte descriptor per axis. A byte array with explicit
  little-endian interpretation permits eight-byte alignment here.
  Count 64 bytes per request even on a bypass, with no additional
  cursor field. Each short axis with `n` present owners charges
  `n+2` setup ID reads, separate from sorting. An absent-only or
  long axis does no filter setup. A wide fallback disables both.
* The five `zones` distinguish below origin, in-range zero,
  ordinary, exactly 127 and above 127. Saturate before replicating
  the query byte. Mask padding before reading any owner.
* Classify each leader as `empty`, `filtered_miss`, `exterior`,
  `boundary`, `gap` or `interior`. The new `filtered_miss` counts
  clear buckets and failed boundary singletons, including misses
  inside the hull. A middle singleton pays one probe, with an
  exact comparison hit on equality. An extreme singleton pays
  one boundary comparison. Subtract both before validating Hull
  on long axes and multiples. Only Hull contributes skips and
  clamps. Diagnostics add fixed space outside the search budget.
* Reloading the lane word each time would cost 10,016,450,592
  logical bytes on ordinary requests before origin, shift or
  ID loads. Full-ID totals exclude shifts, broadcasts, packed
  subtractions and population counts. They cannot establish a
  reduction in CPU time, physical reads or cache misses.

## Frozen checks

Replace `--guard hull` with `--guard byte-hull` in the
[paired protocol](role-hull-trial.md). Use 46 packets, both
active-identity star and positive closure, all six projections,
and Forward, Reverse, Paired and Meeting. Keep the 420-second
limit per worker, allocation caps and independent answer check.
Retain every attempt including cutoffs and disagreements.
Compare each assignment before summing the following predictions.

| Charge | Ordinary | Supplemental |
| --- | ---: | ---: |
| Requests | 1,248 | 960 |
| Filter calls | 626,028,162 | 76,734 |
| No live bucket match | 605,530,436 | 50,432 |
| Multiple candidates | 245,128 | 250 |
| Long axis with live ranks | 0 | 6,051,432 |
| Full-ID tests under Hull | 705,027,352 | 6,156,084 |
| Full-ID tests after filtering | 20,932,132 | 6,077,914 |
| Requests with fewer full-ID tests | 1,248 | 488 |

The sixteen wide controls remain in the denominator. Check
original answers, owner counts, traversals and meetings. A
full-ID regression on any arrival would contradict the rule
that an ambiguous bucket restarts Hull, while the other cases
pay at most one full-ID test on a nonempty mask.
