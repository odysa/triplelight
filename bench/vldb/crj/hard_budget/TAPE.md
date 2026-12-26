# Hard logical cell limits from finite paired or meeting tapes

```sh
python3 -B -m unittest bench.vldb.crj.hard_budget.test_tape
python3 -B -m bench.vldb.crj.hard_budget.panel "$OUT" --private "$OUT.private/events.trace"
```

Use a fresh [subset diagnostic](../prefixes/subset.md) for each policy.
Run after timing. Optional repeated `--cap N` arguments replace the four
default ceilings at 25%, 50%, 75% and 100% of each request's observed
distinct cells, rounded up and deduplicated. Compare policies at common
absolute caps when their observed cells differ.

The public summary preserves every original request. A priced request
must have status `ok`, match its independently pinned typed answer and
match the exact registered graph, strategy, query and historical event
bytes through the subset audit. The adapter rechecks each selected
record digest before parsing. This is conditional on the original trace
validation against the graph. It does not perform a new graph read.
No root lengths, keys or raw private records enter the report.
The default limits are 4,096 distinct pairs, 65,536 events and four
million meeting probes per pass. Oversized traces and over-budget
meeting intersections keep their own inspection status.

For expanded recordings run a separate offline process with
`--expanded`. This permits 524,288 pairs, 1,048,576 events, 128 MiB
per private record and 500 million meeting probes per pass. Both
profiles allow up to 500,000 extra deliveries. Repeated caps on one
profile reuse at most eight recent optimal scalar allocations.
The process can still require substantial RAM for decoded JSON,
queues, cells, constraints and flow networks. These are sampling
limits and provide no bound on process memory. No expanded WDBench
timings or real-data results are bundled here.

### Two kinds of work

The report starts with actual delivered events and distinct immutable
cell counts. It then constructs an offline [deterministic
allocation](README.md) for the same requests with fewer allowed cells.
This can change how much each individual BFS runs. It gives neither a
causal admission rule nor a worker memory prediction.

* **Delivered** truncates each root to at most its actual delivered
  tape. Preserve every observed arrival, exhaustion and compatible
  meeting. Give an unreached axis of an unfinished tape one sentinel
  beyond its end. A unique sentinel charge exceeds the cost of *all*
  ordinary deliveries and cells at the current price. The actual tapes
  already certify every pair, so every scalar optimizer avoids sentinels.
* **Cached** first extends each root only while the next oriented cell
  is present elsewhere in this same request's measured inventory. The
  immutable value advances the queue exactly as a fresh delivery would.
  Use round robin until no such step is possible or the extra-event
  budget is exhausted. Then apply the same observed-only rule. Extra
  replay work during this analysis is reported separately. Every event
  retained by a proposed allocation counts towards its E, including a
  delivery reconstructed this way. Its U counts only the cells used by
  that allocation, independent of the analysis inventory.
* **Optimistic** replaces the sentinel of each still-incomplete tape by
  its actual next key. One further event is allowed to certify any
  unresolved demand incident to that root, regardless of the unknown
  value. Truncating a complete feasible allocation just after each first
  missing delivery therefore stays feasible in this relaxation. Neither
  cost can rise. A cell-cap impossibility proved here is genuine.

At a cap the lower bound is the larger of the registered event-only
optimum and the rounded-up optimistic supporting price bound. The best
recorded feasible upper plan comes from delivered or cached prefixes.
`exact` means the two bounds coincide. `bounded` retains a nonempty
interval. `unknown` indicates a possibly feasible optimistic plan and
no observed upper plan. An infeasible observed cut alone cannot prove
infeasibility. The algorithm can miss feasible lower-cost plans within
a tied price face, as the [untruncated example](README.md) shows.

### Generated control

For both proof models take edges 1→3, 2→3, 3→4, 7→5, 8→5, 9→5, 10→6
and negative demands (1,5), (2,6). The scheduler takes 16 events and
15 cells. Forward root 2 stops immediately after receiving 4. Root 1
has already observed the remaining ends for 3 and 4. Reusing those
two cells makes a seven-cell plan with ten deliveries possible in
the inspected prefixes. With the extension limit set to zero the
seven-cell classification is unknown. At eight cells the optimum is
eight events. Six cells are impossible. These are logical model costs
on generated data.
