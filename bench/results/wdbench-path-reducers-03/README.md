# How does the preceding request affect WDBench paths/10?

With the first `paths/10` call fixed at request two, enabling all three
reducers added **4.739 ms in Rust and 4.015 ms over HTTP** on average
after the expensive primer. The probe took longer in all six pairs on
each API. After the short primer the changes were **+0.366 ms and
−1.210 ms** respectively.
In a post hoc comparison of the full five-request session, savings on
the expensive primer outweighed the extra probe time.

This completes the [registered crossover](../wdbench-path-reducers-02/controls/CROSSOVER.md)
on merged #766. In the [earlier study](../wdbench-path-reducers-02/README.md),
the first-pass probe was fourth through sixth whenever the expensive
primer had already run. That observation motivated this follow-up.
The studies use separate measurements. Here the flag varies within a
fixed build. The reducers remain opt-in.

## First probe at a fixed position

Each timing worker received **P or R, then X, B, X, B**. P is the expensive
`c2rpqs/222` primer. R is the short `c2rpqs/117` primer. X is `paths/10`
and B is the second control, `multiple_bgps/677`. B intervenes between
the two X calls. The primer runs once.

U means `TL_PATH_REDUCE` was absent. A means `all`. Each row compares
six matched blocks. Durations and signed changes are arithmetic means
in milliseconds. Ratios are geometric means of paired native times.
Positive changes and A/U above one mean A took longer. The last column
counts strict losses where twice A exceeded three times U.

| API | Primer | U ms | A ms | A − U ms | A/U | U/A | Losses | Over 1.5× |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Rust IDs | P | 2.808 | 7.547 | +4.739 | 2.688 | 0.372 | 6/6 | 6/6 |
| Rust IDs | R | 7.541 | 7.907 | +0.366 | 1.047 | 0.955 | 5/6 | 0/6 |
| HTTP | P | 10.445 | 14.460 | +4.015 | 1.394 | 0.717 | 6/6 | 2/6 |
| HTTP | R | 16.955 | 15.744 | -1.210 | 0.929 | 1.076 | 0/6 | 0/6 |

On **both** APIs the probe under A still took less time on average after
P than after R. U was especially fast after P. The penalty compares A
with U after the same primer. It would be misleading to say P itself
made the probe slower.

### Registered interaction

For each block, divide A/U after P by A/U after R. The primary estimate
D is the geometric mean of these six ratios of ratios, separately by
API. Above one means a greater relative cost of A after P. The last
column gives the mean change after P minus the mean change after R.

| API | D | Blocks above one | Drop one block | Difference in changes ms |
| --- | --- | --- | --- | --- |
| Rust IDs | 2.566 | 6/6 | 2.532–2.622 | +4.373 |
| HTTP | 1.500 | 6/6 | 1.459–1.533 | +5.226 |

Both APIs met the [additional history screen](screens.txt). D exceeded
1.25, all six leave-one-block-out estimates exceeded one and mean loss
after P was at least 1 ms. Neither API met the separate screen for a
mean loss of at least 1 ms after **each** primer. The [full and omitted
estimates](tables/screens.tsv) use exact integer products and sums for
decisions before rounding.

Holding the position fixed still leaves a difference by preceding work.
R is an active request and can warm data too. The two primers differ in
duration, work and footprint. The interaction cannot identify a cache,
allocator, layout or CPU mechanism, or predict an unprimed first call.
The APIs share one schedule on one boot. The six blocks per API support
a descriptive comparison. Neither screen establishes significance,
equivalence or a reason to change the default.

## Repeated probes and controls

Each cell is the mean candidate time minus U in milliseconds over six
blocks. The `power` setting enables just the power reducer. The first
X penalty after P also appears with that setting. Later calls differ.
After P, A reduced mean repeat X time on both APIs, while repeat B
took longer in five of six Rust pairs and all six HTTP pairs. After R,
repeat X took longer in all six HTTP pairs with A.

| API | Primer | Candidate | X at 2 | B at 3 | X at 4 | B at 5 |
| --- | --- | --- | --- | --- | --- | --- |
| Rust IDs | P | all | +4.739 | -0.800 | -0.032 | +0.322 |
| Rust IDs | P | power | +4.758 | -1.003 | -0.021 | +0.209 |
| Rust IDs | R | all | +0.366 | +0.768 | -0.291 | -0.181 |
| Rust IDs | R | power | +0.312 | -0.013 | -0.275 | -0.162 |
| HTTP | P | all | +4.015 | -0.720 | -0.064 | +0.540 |
| HTTP | P | power | +5.708 | -0.698 | -0.037 | +0.463 |
| HTTP | R | all | -1.210 | +1.845 | +0.236 | -0.136 |
| HTTP | R | power | -0.586 | -1.189 | -0.073 | -0.019 |

The [16 interactions](tables/interactions.tsv) include two primary and
14 secondary comparisons. [Within each primer](tables/within.tsv), the
frozen scorer reports **U over candidate** for native, wall and CPU
clocks. The two order splits give native ratios for the three blocks
with U first and the three with the candidate first. Omission ranges
also use native time.

The [call pairs](tables/pairs.tsv) retain 106 losses among 192 probe
comparisons, including 21 over 1.5×. The 48 primer comparisons add 16
losses and none over 1.5×. Each of 120 U calls participates twice,
once against each candidate. The 240 comparisons reuse the 360 timing
calls and do not increase the number of blocks.

## Full five-request cost, post hoc

This accounting combines the measured primer and both probe passes in
their scheduled proportions. Each row covers six sessions and 30 verified
requests. The first four numeric columns are per-session means. Native
time sums request clocks. Outer time includes worker startup, checking,
teardown and supervision. The last column divides 30 by total outer
seconds. The [exact totals](tables/sessions.tsv) include the registered
primer budgets, wall and CPU costs, startup and peak worker charges.

| API | Primer | Flag | Primer s | Four probes ms | Five native s | Outer s | Verified/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Rust IDs | P | unset | 49.4868 | 12.079 | 49.4989 | 52.4662 | 0.0953 |
| Rust IDs | P | power | 1.6998 | 16.022 | 1.7158 | 4.6381 | 1.0780 |
| Rust IDs | P | all | 1.7296 | 16.309 | 1.7459 | 4.7084 | 1.0619 |
| Rust IDs | R | unset | 0.0345 | 22.383 | 0.0569 | 2.5331 | 1.9739 |
| Rust IDs | R | power | 0.0363 | 22.246 | 0.0586 | 2.5540 | 1.9577 |
| Rust IDs | R | all | 0.0373 | 23.045 | 0.0603 | 2.5440 | 1.9654 |
| HTTP | P | unset | 50.3478 | 39.196 | 50.3870 | 53.0519 | 0.0942 |
| HTTP | P | power | 2.0070 | 44.632 | 2.0516 | 4.6818 | 1.0680 |
| HTTP | P | all | 1.9863 | 42.967 | 2.0292 | 4.7267 | 1.0578 |
| HTTP | R | unset | 0.0625 | 53.419 | 0.1159 | 2.5998 | 1.9232 |
| HTTP | R | power | 0.0590 | 51.554 | 0.1105 | 2.5795 | 1.9384 |
| HTTP | R | all | 0.0598 | 54.155 | 0.1139 | 2.6020 | 1.9216 |

For P sessions the ratio of total outer seconds U/A was **11.143** in
Rust and **11.224** over HTTP. For R sessions A added **10.924 ms** and
**2.247 ms** respectively to mean outer time. On HTTP that increase
coexisted with a 1.976 ms reduction in mean five-request native time.
[Post hoc contrasts](tables/posthoc.tsv) separate ratios of totals from
geometric means of paired ratios. These figures apply only to this mix.

## What was verified

- The [registration](../wdbench-path-reducers-02/controls/frozen/registration.json)
  fixes the merged revision, a 1,253,567,798-triple mapped store, disk
  access with statistics off, four Rayon threads and a 12 GiB worker
  memory limit. Its original prospective status remains intact.
- The [diagnostic](diagnostic.json.gz) covers six fresh workers, one per
  API and setting. Each issued P, R, X, B. All 24 matched. The four
  expected power admissions occurred on P under `power` and `all`,
  with identical counters. No other events appeared. Gate calls have
  no native or wall query clocks. Timing had no dispatch trace.
- [Timing](timing.json.gz) covers two APIs, six blocks per API and six
  combinations of flag and primer per block. All 72 single-worker
  sessions closed healthy. All **360 assignments** matched, including
  36 P and 36 R primers plus 72 first and 72 repeat calls apiece for X
  and B. [Coverage](tables/coverage.tsv) shows zero failed or unissued
  positions in either phase. Timing admissions are marked `NA`. A
  failed gate would stop timing. Any missing, unhealthy or unverified
  position withholds all estimates. The design prohibits replacement
  blocks.
- The [fixed order](../wdbench-path-reducers-02/controls/frozen/assignments.tsv)
  alternates the starting API by block and reverses treatment order for
  HTTP. All six store files passed a zero-resident-page check before each
  worker. Startup and the primer can warm the first pass, labelled
  `cold`. The two repeated calls share that worker without eviction.
  Positions here count from one across the whole session. The ledger
  resets the pass ordinal for the repeat.
- The [API definitions](../wdbench-path-reducers-02/records/README.md)
  keep embedded Rust parsing, planning, execution and ID visitation in
  the native clock. Typed export is separate. HTTP spans a fresh loopback
  POST through the last response byte. CPU charges use microseconds.
  Peak bytes include file pages.
- [Historical checks](../wdbench-path-reducers-01/answers/README.md)
  used direct Jena typed bags for X and B, covering 12 diagnostic and 288
  timing calls. P and R used HDT supplements, covering the other 12 and
  72. The prior sweeps provide a consistency check. There was no fresh
  competitor run or independent regrade here.

## Offline replay

Keep this directory beside `wdbench-path-reducers-02`. Use Python 3.12
and the standard library. Set `PYTHON` if `python3` selects a different
interpreter. Run from this directory.

```sh
bash replay.sh
```

Pass `--pin "$PUBLIC_PIN"` to check the SHA-256 of `SHA256SUMS` against
a separately retained value. Add `--score` to emit the complete frozen
score as JSON. Replay checks the local file set and checksums, pins the
reused code and frozen inputs, rebuilds the assignment order and applies
the earlier field checks and [scorer](../wdbench-path-reducers-02/controls/score.py).
It regenerates all seven tables in memory and runs positive and negative
[tests](tests.py). Any discrepancy stops replay. No engine runs or files
are written.

Each ledger is one gzip member with normalized metadata and canonical
JSON. Public case labels, relative durations, counters and categorical
grades remain. Query text, answer contents and fingerprints, absolute
timestamps, machine identities and private receipts are omitted. The
public replay can establish consistency of recorded grades and clocks.
Checking the original typed responses, execution environment, boot or
chronology requires the private materials. Public case labels and small
cells can still be linked to other records.
