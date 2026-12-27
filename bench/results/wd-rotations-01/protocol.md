# Direction rotations on the WDBench ten-query panel

This offline reader audits a projection of an untraced timing campaign at TripleLight
revision `ca204fa03acc0bff5975853b8c6246611ddd4445`. It includes a synthetic test panel.
Only a separately pinned, complete session file with its expected report digest
constitutes a measured release. No test value is evidence of engine performance.

## Rebuild

Use Python 3.10+ and the standard library. Set the two variables from the independently
distributed release record. Give the command fresh output names.

```sh
python3 -IB -W error test_replay.py -v
python3 -IB -W error replay.py sessions.jsonl \
  --sessions-sha256 "$SESSIONS_SHA256" --report-sha256 "$REPORT_SHA256" \
  --out checked.json --markdown checked.md
```

An externally trusted session digest binds the redacted inputs. The report digest
binds the recomputed result. The program validates the schedule, worker boundaries,
status and timer contracts, pairing, canonical encoding and both digests. The
private audit additionally checks raw block manifests, driver and build identities,
coverage, cgroups, clocks, residency and V3 answer fingerprints. This public reader
cannot reconstruct query text, verify mapping provenance, authenticate a host,
or recheck answer fingerprints from counts. It trusts the private grades.
A recorded mismatch is a failed correctness gate even if replay succeeds.

## Assignment and scope

Each of seven blocks has seven slots. In slot `j` of block `b`, with both indices
starting at 0, IDS visits `(j+b) % 7`, HTTP visits `(10-j+b) % 7`, counting through
baseline, forward, heuristic, meeting, reverse, paired and independent. IDS goes first
in even blocks, HTTP in odd blocks. Each interface-policy combination visits each
slot once. After each cold session the runner starts a fresh process for the same
policy, interface and ten queries without eviction. There are 196 sessions and
1,960 attempts, including every timeout and wrong result. The panel order is
`c2rpqs/234, 129, 133, 125, 126, 143, 124, 132, 127, 123`, with the same category
for every number. It was selected for path behavior. It cannot estimate performance
across all of WDBench.

* A cold observation means zero resident pages across six monitored store files
  before the launcher. Startup can load pages before the first query. The repeat
  has neither a process cache guarantee nor a disk residency guarantee.
* The launch protocol requests four Rayon threads, a 1 GiB query budget, a 6 GiB
  engine cache, a 12 GiB cgroup limit, zero swap allowance and group OOM handling.
  The engine deadline is 60 seconds. The supervisor exchange deadline is 62 seconds,
  with a separate 300-second startup limit. The result caps are 1,000,000 rows
  and 536,870,912 bytes. Worker startup checks the expected graph cardinality.
  No file-content or graph-equivalence claim follows from that check.
* A match means that the count and canonical typed-bag digest in the collector
  matched the pinned combined V3 reference under the isolated-blank-node protocol.
  The source labels identify Jena for /234 and earlier HDT only for the other nine.
  A complete but different answer
  is a mismatch. All other attempts are incomplete. No timeout is imputed.
* Each policy is a request to the engine. This pass disables tracing. It provides
  no activation, fallback, edge-count, competitive-ratio or scheduler-cost evidence.
  Separate diagnostic passes have different instrumentation and clocks.

## Session records

The file contains 196 canonical JSON lines in physical schedule order. Each session
records `block`, zero-based `position` within the block, `slot`, `policy`, `mode`,
`cache`, `rc`, residency and clock facts, `workers`, `samples` and `peer` comparisons.
All nanosecond fields are integer durations. The projection omits absolute timestamps,
boot and host identities, operands, answers and individual answer digests.

* `before` and `after` are page counts in MANIFEST, dictionary, OSP, POS, PSO, SPO
  order, with 4 KiB pages. `advice` is the pre-session eviction request.
  `before_ns` and `after_ns` measure the observations, including advice if requested.
  `gap_ns` spans the preceding after-observation end to this before-observation
  start within a block. It is null for the first session.
* `elapsed_ns` is the monotonic interval from the end of the pre-session observation
  to the start of the post-session observation. It includes launcher gaps, startup,
  graph count checks, every exchange, answer checking, restarts, shutdown, reporting
  and transition costs. It excludes the two measured residency intervals.
  `utc_span_s` is the whole-second driver cross-check. There is no per-worker
  startup timer. The remainder outside exchange walls combines multiple costs.
* `ids_ns` covers the embedded Rust query, including parsing, planning, evaluation
  and visiting result ID slices. The subsequent typed export and pipe transfer
  are outside that timer. `http_ns` covers a new loopback connection and POST
  through the final response read. `wall_ns` measures the supervisor exchange,
  including typed export and pipe transfer for IDS. It excludes startup and
  subsequent Python answer checking. Failed exchanges may lack a primary clock.
* `workers` describes cgroup controls and ready/final snapshots per process.
  `start` is a 1-based worker ordinal local to a session. A negative exit can
  result from normal supervisor teardown. `cgroup.peak_bytes` is a worker-lifetime
  high-water mark including charged file pages. Request gauges are post-exchange
  samples and event deltas may be null. These are neither per-query RSS nor total
  machine memory. `bytes` counts answer-body bytes. `typed_rows` counts returned rows.
* `peer.cold` on repeat sessions and `peer.ids` on HTTP sessions preserve direct
  pairwise agreement labels from private typed fingerprints. Equal wrong answers
  can agree with each other. Missing complete answers yield incomplete pairs.

## Reading the report

`strata` has four independent interface/cache cells. Each arm has 70 attempts.
`verified_qps` divides the number of V3 matches by the full elapsed seconds in
its scope. For seven sessions the denominator is the sum of all seven brackets.
`by_block` retains each session. `by_query` keeps each query's seven attempts.
`status_ok_primary` includes complete wrong answers as a diagnostic only.
`verified_primary` uses all matches within that arm. `common_primary` requires
each included query to match in all 7 policies × 7 blocks in the same stratum.
Every exclusion is listed. Percentiles are nearest-rank statistics at p50, p95
and p99. The whole-session rate retains failures that latency cohorts cannot.

For each nonbaseline policy against baseline, and meeting against heuristic,
`paired` gives each block's speedup as the sum of control primary nanoseconds
divided by the sum of candidate primary nanoseconds on the common queries.
Larger than 1 favors the candidate. The geometric mean, median, win/tie/loss
counts and seven omit-one summaries treat blocks as the units. Omission ranges
are sensitivity checks. The runner does not randomize all carryovers or furnish
confidence intervals. Zero primary clocks remain in the projection and
distributions. Ratios with a zero denominator and seven-block summaries with
nonpositive or missing ratios are null. Empty common cohorts have no wins or ties.
Rates and ratios are decimal strings rounded to nine decimal places.

`individual_gt_1_5x` lists each strict 1.5× latency contrast on pairwise matches
and labels common-cohort membership. `both_verified_by_case` compares sums
over the paired blocks for that query. A candidate is slower if twice its time
exceeds three times the control time. Faster uses the reverse inequality.
`cold_vs_repeat` and `ids_vs_http` preserve paired counts by block and query,
including typed agreement and each side's completion. No time is pooled between
interfaces, cache conditions, competitors, or diagnostics.
