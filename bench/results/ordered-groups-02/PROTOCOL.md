# Protocol and receipt format

This is a fixed-panel test of ordered projection after a grouped
positive-length path join. Each comparison uses one measured implementation
with four runtime settings. The earlier exploratory study motivated the
matched reversals. This study compares strategies within the corrected
implementation and never combines timings across trials.

## Workload

The [generator](../ordered-groups-01/source/README.md) specifies 24 public
lockfiles, graph encoding, selector IDs, 160 queries and a 258,028-triple
default graph. Each of 20 adjacent release transitions contributes a drop
action on the old state and an add action on the new one. For each action
each event binds a supplier `?y`. Test each candidate local package `?x`
for a positive-length path to that supplier, then return the full projection
ordered by `?action ?event ?x ?y`.

For a stored predicate P and its physical transpose Q, spelling `t` uses
`?x P+ ?y`, `i` uses `?y ^P+ ?x`, `r` uses `?x ^Q+ ?y` and `s` uses `?y Q+ ?x`.
A request such as `i-review-deno-01-add` names its spelling, project,
transition and sign. The four spellings share one answer. All 40 actions
enter every screen. The `strict` sensitivity calculation excludes Rust
transitions 04 and 05 because of a lockfile source ambiguity. Its 36 actions
never decide a screen.

## Strategies and provenance

All workers used a clean environment with `LANG=C`, `RAYON_NUM_THREADS=1`,
`BENCH_CACHE_MIB=128`, `TL_EXPORT_PIPE=1` and `TL_BRIDGE=bits-few`. The
disk server used `--disk --cache-mb=128`. A dash means unset.

| Arm | `TL_ORDERED_PROJECT` | `TL_GROUP_PROJECT` | Expected operation |
|---|---|---|---|
| A | – | – | ordinary sort after expanding matches |
| W | 1 | – | pack lexical ranks after expansion, then sort |
| F | 1 | 1 | encode successful groups once, combine matching lanes, then use the packed sort |
| M | 1 | mask | rank active groups, then stream matches from a mask |

The corrected release narrows projection eligibility. It also checks
whether compressed sparse row traversal is enabled and can decline the
specialized path. A diagnostic decline disqualifies the run. A fresh
replication needs a build that implements these settings and exposes the
declared counters. Environment switches alone cannot establish activation.
This design does not estimate the cost or prevalence of fallback on arbitrary
requests.

One Apple M1 Max host ran macOS 27.0 on arm64 with ten logical CPUs, 64 GiB
RAM and Python 3.12.12. The controller checked the boot, [store files](../ordered-groups-01/source/observed-store.sha256),
source and build inventory, binaries and plan across phases. The following
observed SHA-256 values identify the experiment. A new build may have a
different digest. The packet contains receipts and analysis code. It omits
the executables, machine logs and original response bodies.

| Artifact | Observed SHA-256 |
|---|---|
| `embedded_bench` | `48f92d2fce733661a5ed9ab87bf1331e08b0029e4bd07cba5b108564c0640519` |
| `triplelight` | `9b238b5376dead45906616972128265ec65b28d410e88eff24672f50e0494299` |
| Experiment plan | `e1d2ac49b766c57c10fce49860258189c7397a78d167baaaca9a55eb65d0707e` |
| Jena ARQ 5.4.0 ordered status table | `34c4c66235145391a1dcd4c95181c93b7b451e8fd936718df8e72a7d7ca4dd1b` |

## Acquisition and activation

A fresh process and fresh copy of the same disk store serve 160 queries
and then the same 160 in the same order. One caller submits them serially.
The first pass can include warmed data and related requests. The repeat
reuses the worker. There is no OS cache flush.

| Stage | Workers | Assigned | Matched | Missing, refused, incorrect or timed out |
|---|---:|---:|---:|---:|
| Pilot with five sentinel actions first | 8 | 2,560 | 2,560 | 0 |
| Full diagnostic in reference order | 8 | 2,560 | 2,560 | 0 |
| Timed first pass | 128 | 20,480 | 20,480 | 0 |
| Timed repeat in the same workers | 128 reused | 20,480 | 20,480 | 0 |

Both traced phases cover all strategies, APIs, spellings and passes. In each
diagnostic, workers run in A, W, F, M order, IDs then HTTP per strategy.
The pilot moves five actions listed in [receipts.py](receipts.py) to the front.
Diagnostics set `TL_BRIDGE_TRACE=1` and, except in A,
`TL_ORDERED_PROJECT_TRACE=1`. Every diagnostic call must expose a bridge
marker. W and F also need a packed sort marker, F needs a packed grouping
marker and M needs a direct mask marker. Missing, extra, malformed or
fallback markers disqualify a phase. All arms agreed on producer work.
No W/F scatter counts differed. An independent replay checked the two
diagnostics before timing. Timed workers disabled tracing and emitted
no activation markers. The diagnostic calls do not establish the physical
path of individual uninstrumented calls.

### Matched reversals

A timed block consists of eight workers, one per API and strategy. The
eight rosters each run in two consecutive blocks. Within a roster the
query order and leading API stay fixed while **both** API-specific arm
orders reverse. The table lists the orders in the two blocks of each row.
Indices start at zero.

| Roster | Blocks | First API | Rust IDs orders | HTTP orders |
|---:|---|---|---|---|
| 0 | 0, 1 | IDs | AWMF, FMWA | FMWA, AWMF |
| 1 | 2, 3 | HTTP | WFAM, MAFW | MAFW, WFAM |
| 2 | 4, 5 | IDs | FMWA, AWMF | AWMF, FMWA |
| 3 | 6, 7 | HTTP | MAFW, WFAM | WFAM, MAFW |
| 4 | 8, 9 | IDs | WFAM, MAFW | MAFW, WFAM |
| 5 | 10, 11 | HTTP | AWMF, FMWA | FMWA, AWMF |
| 6 | 12, 13 | IDs | MAFW, WFAM | WFAM, MAFW |
| 7 | 14, 15 | HTTP | FMWA, AWMF | AWMF, FMWA |

A Williams design places each strategy four times in each slot and each
ordered adjacency four times per API. Sort actions by the SHA-256 of the
ASCII prefix `query190|` followed by the action name. For roster j use
rotation `k = min(j, 7 − j)`. In the sorted action list, zero-based action i
uses spelling row `(i + k) mod 4` of `tisr, irts, rsit, stri`. Rotate left by
40k requests and reverse the whole sequence when j ≥ 4. Every query appears
four times per request quarter and spelling slot. Rosters j and 7 − j mirror
one another. Forms, passes, APIs and rotations are correlated. The 16 blocks
do not provide 16 independent workload samples.

The optional replay output includes `assignments.tsv` in dispatch order.
For a fresh worker, take its pass-0 keys, append `.rq` in `inputs/q` and run
the full list twice. The Rust `passes` command takes the list once. Apply
the switches above to the [example commands](../ordered-groups-01/source/README.md).
Use a new loopback connection per HTTP request. Keep all failures and do not
retry individual outcomes, replace a failed cell or impute a missing clock.

## Measurement boundaries

- **Rust IDs** times the native `query_ids` call and traversal of all row
  slices, including sorting and writing ID vectors. JSON serialization and
  pipe export occur outside this clock. The program records destruction in
  `drop_ns`. The caller checks frame boundaries and the native count.
- **HTTP** sends a pre-encoded form POST to `/sparql` with `Connection: close`.
  Start before constructing the loopback connection and stop after reading
  the full response body. Require status 200, SPARQL Results JSON and a body
  no larger than 32 MiB. Request encoding and client validation are outside
  the interval. SIGTERM stops the server after the last response.
- **Worker wall time** includes store copying, startup, statistics readiness,
  both passes, export, validation and cleanup. Peak RSS is the child's
  `wait4` maximum in bytes on this host. It covers both passes and operations
  outside request clocks. It does not measure per-query allocation peaks.
- The query guard is 150 s, HTTP socket timeout 120 s and worker guard 1,800 s.
  Acquisition rejects missing coverage, host or input changes, deadline
  breaches, failures, unexpected exits and trace leakage. A speed screen
  can fail even when all receipts verify.

## Replaying the evidence

[workers.tsv](workers.tsv) gives all 144 sessions. Its `run` is a zero-based
index. Embedded child exit is 0, planned HTTP shutdown is −15. Timed
`launch_offset_ns` is relative to the first timed dispatch. Sessions do
not overlap. Diagnostic clocks are omitted.

[responses.tsv.gz](responses.tsv.gz) expands to 46,080 tab-separated rows.
Join on `run`. The pass, index and request key must agree with the computed
assignment. `offset_ns` is relative to that worker's loop. `ns` is request
time and `drop_ns` is destructor time, zero for HTTP. A dash denotes absent
fields. The replay reconciles integer nanoseconds, rows and bytes against
the worker table.

[answers.tsv](answers.tsv) retains 40 unique ordered references. Each observed
typed-term and wire digest was mapped independently to its zero-based
`typed_id` or `wire_id` in this dictionary. The typed digest covers four
ordered bound IRI strings per row with tab separators and LF. The wire
digest covers the complete compact JSON. An otherwise valid alternative
serialization fails this stricter check.

Within each worker, `route` marks each action's first occurrence as `literal`
during diagnostics or `pinned` during timing. The former compares with the
reconstructed response and the latter with its pinned digest. All subsequent
occurrences are `repeat` and still require the same answer. Each worker has
40 first occurrences and 280 repeats, independent of the pass label. Each
pass covers 2,349,092 rows and 462,782,164 body bytes.

By default [replay.py](replay.py) checks the digest dictionaries, schedule,
all receipts and original ARQ status commitment. With `--source` it also
verifies the generated queries and graph. [proof.py](proof.py) propagates one
bit per supplier on the transpose. A bit contributes to the answer only
after traversing at least one edge. Cycles can therefore witness a positive
path to self. The checker reconstructs sorted tuples, complete JSON bytes,
endpoint geometry and group counts, and bounds lexical scatter passes using
inversions. The digest checks support offline replay of this evidence.
They cannot authenticate the originating machine.

The [diagnostics](diagnostics.tsv) give counts per action and spelling.
Multiply the sum of a count column by four for one worker pass.

- `bridge_counts` contains the inverse flag, rectangle count, witness slots,
  two oriented endpoint counts, product, flip flag, matching cells, rows,
  edge visits, reserved zero and propagation block count. Normalized work
  agrees over all arms and spellings. Per pass there are 4,808,212 slots,
  1,769,228 endpoint pairs, 530,508 matching cells and 713,440 reported
  edge visits.
- `sort_counts` records W and F rows, runs, keys, distinct IRIs, varying keys
  and scatter passes. All projected tuples are unique in this panel.
- `group_counts` records F or M mode, rows, matching cells and encoded
  entries. M adds active local count and emitted runs. The two candidates
  each report 80,776 group entries per pass, including 8,344 active locals.
  Both emit the full answer.

## Speed screens

[latency.tsv](latency.tsv) pools 2,560 clocks per API, arm and pass.
Nearest rank takes one-based element `ceil(n × p / 100)`. `serial_qps`
divides 2,560 by summed request seconds. `worker_qps` divides 5,120 by
the 16 worker wall times summed in seconds. Both passes share worker
throughput and RSS.

[screens.tsv](screens.tsv) uses candidate/control pairs. The total ratio is
the geometric mean over 16 blocks of the ratio of the two sums of 160 clocks.
Each project uses its 40 clocks. The p99 ratio uses rank 159 in each block.
Dividing pooled p99 values from the latency table gives a different statistic.
`wins` counts faster total blocks.

A screen requires total time ratio strictly below 0.90, each project ratio
strictly below 1.05, and p99 and peak RSS ratios each at most 1.05.
[summaries.py](summaries.py) compares rational products against each threshold
raised to the number of included blocks. Six-decimal values are for display.
F/W and M/W must each pass on Rust IDs first, IDs repeat, HTTP first and HTTP
repeat. M/F, W/A, F/A and M/A are descriptive comparisons.

[blocks.tsv](blocks.tsv) retains 384 block comparisons. [rosters.tsv](rosters.tsv)
reports both block ratios per roster, with `first` and `reversed` indicating
arm order within the roster, plus their geometric mean `paired`.
[mirrors.tsv](mirrors.tsv) combines omissions of complementary rotations.
The `without_total` and `without_failed` columns reapply the screen after
removing one block, a two-block roster or both mirrored rosters, retaining
15, 14 or 12 blocks respectively. A dash means every bound held.
`loo_failed`, `roster_failed` and `mirror_failed` give failure counts out of
16, 8 and 4. These sensitivity checks do not change the original decision.

[symmetry.tsv](symmetry.tsv) compares form totals within an arm by geometric
means over blocks. `within_5pct` requires both t/i and r/s in [1/1.05, 1.05].
The t/r and i/s ratios compare physical transposition.

## Losses and sensitivity to order

For a given API, pass, pair and request, write r for a candidate/control
clock ratio in one block. Each statistic treats the 160 requests separately.
A loss is strictly above one. A severe loss exceeds 1.5. Exact equalities
do not count.

- [losses.tsv](losses.tsv) uses the arithmetic midpoint of the 8th and 9th
  sorted r values. [spikes.tsv](spikes.tsv) retains every individual ratio
  above 1.5, including those with a fast median. `slower_observations` and
  `observations_over_1_5` have denominator 2,560 per comparison.
- [action-losses.tsv](action-losses.tsv) reports actions with net time lost
  across four spellings and 16 blocks. `b0` through `b15` are signed
  differences in ns. Positive `excess_ns` means net time lost.
- For each roster, let e and l be r when the candidate runs earlier and
  later, respectively. Its matched ratio is √(e l). For the log median of
  those eight matched ratios, multiply the fourth and fifth sorted products
  e l and take their fourth root. The result is on the original ratio scale.
  [paired.py](paired.py) tests thresholds on exact rational fourth powers.
- [matched-losses.tsv](matched-losses.tsv) includes every matched loss and
  every request with slower ordinary medians in both the earlier and later
  subsets, eight clocks each. These sets overlap. The flags `paired_loss`
  and `both_orders_loss` identify membership. `r0` through `r7` are the eight
  matched ratios. `adverse_pairs` counts how many exceed one.
- [centers.tsv](centers.tsv) separates changing the midpoint from pairing.
  `arithmetic` counts ordinary median losses. `pooled_log` changes only the
  midpoint to the geometric mean of the same two central values. It cannot
  add a loss because the geometric mean never exceeds the arithmetic mean.
  `matched_log` then pairs opposite orders before taking the log median.
  Removed and added refer to loss classifications between successive rules.
  This decomposition is exploratory.

[order-effects.tsv](order-effects.tsv) counts forms by outcome. A descriptive
order sensitivity replaces e l with e / l in the fourth-root calculation.
This gives the median on the log scale of √(e / l), returned to ratio units.
`order_above_band` and `order_below_band` use strict limits 1.05 and 1/1.05.
The band has no effect on the registered screens. `opposite_signs` requires
one conditional median strictly below one and the other strictly above.
`arm_position`, `request_quarter` and `form_slot` report conditional outcomes
for each of four subsets of four blocks. `all_loss` requires all four medians
to exceed one.

For instance, if elapsed time multiplies by the same fixed factor at each
successive arm position, reversing the order cancels that effect in each
matched product. Nonlinear position costs, carryover, temporal drift and
interactions need not cancel. Relative arm order depends on slot in this
design. The summaries cannot separate these causes or identify a routing
rule.

With `--output NEW`, replay additionally writes `all-forms.tsv`,
`all-actions.tsv`, `all-slower.tsv`, `all-orders.tsv`, `all-centers.tsv`
and `assignments.tsv`. These retain every comparison or, for `all-slower`,
every individual slowdown, including those below the spike threshold.
The measurement manifest covers the files in this directory. The reused
[workload source](../ordered-groups-01/source/SHA256SUMS) has its own manifest.
